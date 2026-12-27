# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
rocky_voice.py -- Voice conversation with Rocky (Project Hail Mary), with the
camera: you talk to him (in French by default), he replies in English, he
sees what the webcam films and can speak up on his own when the scene
changes while you stay silent.

A single multimodal model (vision + personality) acts as the brain: with
XTTS and whisper already in VRAM, two large Ollama models do not fit in the
RTX 3060's 12 GB (Ollama would spend its time reloading them).
Without a body: gemma3:4b (fast, ~1s with an image, 2.9 GB). With a body:
qwen3-vl:8b-instruct by default, but gemma4-12b-nodraft (Modelfile here,
without the draft model which does not fit in VRAM) picks the right side
much better (32/32 vs 18/32), with --whisper-compute int8_float16 so
everything fits. Avoid qwen3-vl:8b plain, a "thinking" variant that ignores
think=false.

The real-time voice pipeline lives in voice_core.py.

Voice and script style from https://github.com/Kuberwastaken/rocky-tts
(original voice, script and training pipeline by Pedram Amini, CC BY-NC 4.0:
personal, non-commercial use). Default voice: the XTTS studio voice "Adde
Michal" (ROCKY_VOICE), more intelligible than the voice cloned from
assets/rocky_training_audio_scrubbed.wav (--speaker-wav). That clip contains
lines from the film: it is never played here.

Wake word (see wake.py): by default Rocky is idle and only listens for his
name ("Rocky, what do you see?"). The session stays open for
--session-timeout seconds after each exchange. When he speaks up on his own,
you can answer him without saying his name again for --follow-up seconds.
--wake always: he answers everything, like before.

Body (--body, see rocky_body.py / hexapod_link.py): Rocky can point at what
he is talking about with his front leg (a curious gesture aimed with the
coxa) and turn to look elsewhere, via silent commands in his reply
([point: left], [look: right]...). Without --robot, it is all a no-op:
movements are shown but nothing is sent to the hexapod.

With --robot, Rocky stays idle until given control with the gamepad (hold
L1 + B, see autonomy.py on the robot side): he then wakes up with a greeting,
and goes silent as soon as control is taken back (any button except A =
STOP: he stops moving but keeps control).

Movement (see rocky_moves.py): "Rocky, explore" (he moves forward when the
way is clear, turns otherwise, and comments on what he sees), "Rocky, come
see me" (nose up, he turns until he finds you then walks toward you) and
"Rocky, follow me" (same, but he keeps following you). The LLM judges
obstacles from the image, the robot's ToF sensor takes priority; your
safety net is the STOP button (A). You can talk to him while this happens;
"Rocky, stop" stops him.

Robot eye (--robot): reflects Rocky's state (listening, thinking, talking in
sync with his voice), see rocky_face.py on the robot side.

Languages (--mode): mix (you speak French, he replies in English, default),
fr (all French), en (all English).

Emotes (--robot): he can play wave, foot_stomp, defensive_aggressive,
aggressive_stance on his own ([emote: ...], see rocky_body.py).

Memory (see memory.py): he remembers your name, the cat, objects seen...
across sessions. --forget: he forgets everything (for filming a first
meeting), the old memory is moved aside in memory/.


Gestures (--robot): thumbs up -> he nods his body, happy; pointing finger
when you say "look over there" or "look around" -> he turns that way (see
handle_gesture). Music: he dances without talking, then says a word when it
stops.

Behaviors (breathing, startle, mimicry, nodding to music...): each can be
disabled in features.txt, or for one session with --off (see features.py).

Tuning without the robot: chat_check.py replays a conversation over images.

Light: when the image gets too dark (--dark-threshold), he notices it in
his own way, then notices when the light comes back.

Before filming: --check (Ollama, VRAM, mic, output, camera, robot, ToF),
with no sound or movement.

Audio: --mic "DJI" --speaker "JBL" picks devices by name (--list-devices to
see them), otherwise Windows defaults.

Usage:
    .venv-tts\\Scripts\\python rocky_voice.py
    .venv-tts\\Scripts\\python rocky_voice.py --mic DJI --speaker JBL
    .venv-tts\\Scripts\\python rocky_voice.py --mode en                 # everything in English
    .venv-tts\\Scripts\\python rocky_voice.py --forget                  # he forgets everything (first meeting)
    .venv-tts\\Scripts\\python rocky_voice.py --check --robot           # check before filming
    .venv-tts\\Scripts\\python rocky_voice.py --no-cam
    .venv-tts\\Scripts\\python rocky_voice.py --wake always              # answers everything, no wake word
    .venv-tts\\Scripts\\python rocky_voice.py --vision always --idle 15
    .venv-tts\\Scripts\\python rocky_voice.py --body                     # body is a no-op, PC webcam
    .venv-tts\\Scripts\\python rocky_voice.py --robot      # robot camera by default

Ctrl+C to stop.
"""
import argparse
import base64
import collections
import json
import os
import random
import threading
import time

import numpy as np

import features as features_mod
import gaze as gaze_mod
import rocky_moves as moves
import understand
import voice_core as vc
import wake
from camera import Camera, SceneWatch
import brain_settings
from hexapod_link import HexapodLink
from memory import RockyMemory
from rocky_body import IMAGE_PX_PER_DEG, LEAN_ROLL_DEG, RockyBody, aim_neutral
from rocky_speak import (FRENCH_OVERRIDE, rhymes_with_bien, asks_what_held,drop_repeats, drop_stale, history_text, is_retake,
                         limit_emphasis, looks_like_wtf, one_question, parse_coin, rocky_line, wants_wtf)

SYSTEM_PROMPT_PATH = os.path.join(vc.SCRIPT_DIR, "system_prompt.txt")
BODY_PROMPT_PATH = os.path.join(vc.SCRIPT_DIR, "system_prompt_body.txt")
ROBOT_WS = brain_settings.ROBOT_WS
# ?fps=10 : the Pi sends Rocky only every other frame (camera_stream.py),
# enough for vision, brightness and the POV video, half the WiFi traffic.
ROBOT_CAMERA_FPS = 10
ROBOT_CAMERA = f"{brain_settings.ROBOT_CAMERA}?fps={ROBOT_CAMERA_FPS}"
CLONED_VOICE = os.path.join(vc.SCRIPT_DIR, "assets", "rocky_training_audio_scrubbed.wav")
# Rocky's voice, in both French and English: studio voice at speed 0.9, more
# intelligible than the cloned voice (CLONED_VOICE, too much breath noise),
# and the Rocky vibe is good.
ROCKY_VOICE = "builtin:Adde Michal"
ROCKY_SPEED = 0.9
HISTORY_MESSAGES = 40
# Beyond HISTORY_MESSAGES, trim all at once down to HISTORY_KEEP (not one
# exchange at a time): removing the oldest exchange changes the start of the
# conversation, and llama.cpp then rereads the whole history (193 tokens,
# +0.16s measured); so only one exchange in three gets trimmed.
HISTORY_KEEP = 24
# Rolling summary (context window 5120): beyond SUMMARY_AFTER messages, the
# oldest ones are summarized into a few lines (added to the system prompt)
# and only the last SUMMARY_KEEP remain word for word.
# HISTORY_MESSAGES / HISTORY_KEEP are now only a fallback (if summarizing fails).
SUMMARY_AFTER = 24
SUMMARY_KEEP = 12
SUMMARY_TOKENS = 110       # ~3s of generation: interrupted as soon as you talk
SUMMARY_SYSTEM = "You keep short notes for a robot about its ongoing conversation."
SUMMARY_PROMPT = ("Previous notes:\n{previous}\n\nNext part of the conversation (Rocky is the robot, Friend is the "
                  "human talking to him):\n{convo}\n\nUpdate the notes: at most 6 short lines in English, only what "
                  "Rocky should remember for the rest of this conversation (what his friend showed, asked, promised "
                  "or decided, games or tasks still in progress, names, his friend's mood). Only what was clearly "
                  "said: never guess what Rocky did (he is a small robot, he cannot hold or carry things). Drop "
                  "finished or abandoned tasks and things the friend corrected. No descriptions of how things look. "
                  "Reply with the notes only.")
SUMMARY_NOTE = ("\n\nEARLIER IN THIS CONVERSATION (your own notes: these older exchanges are no longer shown "
                "word for word):\n{summary}")
# First chunk sent to the voice is 30 characters (50 afterwards): the voice
# starts ~0.15s earlier; below ~30, XTTS derails more often.
FIRST_MIN_CHARS = 30
LATENCY_LOG = os.path.join(vc.SCRIPT_DIR, "logs", "latence.jsonl")
ERROR_LOG = os.path.join(vc.SCRIPT_DIR, "logs", "erreurs.log")
LOG_MAX_BYTES = 5_000_000   # beyond this, the log restarts from zero (old one kept as .1)
# Free VRAM watched during the session: below this, Windows spills over into
# PC memory and everything slows down with no error (seen with Photoshop open).
# Normal session with llama.cpp: ~600 MB free (nvidia-smi).
VRAM_LOW_MB = 400
RAM_LOW_MB = 3000   # PC RAM (48 GB): below this, Windows starts slowing everything down
VRAM_CHECK_S = 10.0
# Image prepared while you talk (llama.cpp, see prefill_start): refreshed
# every PREFILL_EVERY_S, used by the reply if younger than PREFILL_MAX_AGE_S
# (otherwise the current image).
# Robot camera (Waveshare IMX219-120, full field of view) and in-place turn,
# measured with rocky_calib and a full-turn log.
CAMERA_HFOV_DEG = 113.0
TURN_DEG_PER_S = 39.0
PREFILL_EVERY_S = 1.0
PREFILL_MAX_AGE_S = 3.0
# Whisper used to mis-transcribe his name as "Roquis", "Rokik", "Ron Kee"...
# (8 out of 18 calls): giving it as a hotword fixes this (see vc.transcribe).
HOTWORDS = "Rocky"
# "over there", "thumbs"...: the image is needed to see your gesture (see GESTURES)
LOOK_WORDS = ("regarde", "vois", "voir", "montre", "tiens", "look", "see", "this",
              "par là", "par la", "là-bas", "la-bas", "pouce", "bravo", "over there", "thumbs",
              # a greeting often comes with a hand wave (see [gesture: wave])
              "coucou", "salut", "bonjour", "hello")

# Describing your posture ("sitting on the floor") at the start of almost
# every reply looked bad on video: his replies no longer comment on it
# (also enforced in VIEW_NOTE and IDLE_PROMPT).
POSTURE_RULE = (" Never describe your friend's posture or where they are (sitting, crouching, on the floor): "
                "they know it.")
CALL_PROMPT = ("(Your friend just said your name and waits for you. The attached image is what your camera sees. "
               "Answer in one very short sentence, in character. Do not greet them again if you already did."
               + POSTURE_RULE + ")")
GREETING_PROMPT = ("(You just switched on. The attached image is what your camera sees. "
                   "Greet your friend in one or two short sentences, in character." + POSTURE_RULE + ")")
WAKE_PROMPT = ("(Your friend just gave you control of your robot body. The attached image is what your camera "
               "sees. Greet your friend in one or two short sentences, in character." + POSTURE_RULE + ")")
# Control given back soon after a first greeting: no new "Friend! I here."
# (he used to re-greet on every L1 + B).
REWAKE_PROMPT = ("(Your friend gave you control of your robot body again. You already greeted them a moment ago: "
                 "do NOT greet again. Say one very short sentence about what you see, in character."
                 + POSTURE_RULE + ")")
GREET_AGAIN_AFTER_S = 900
RECENT_REPLIES = 8   # recent replies that must not repeat any sentence (rocky_speak.drop_repeats)
# Replies without a question before allowing a new one: 2 = at most one
# reply in three (one in two was tried first and was still too many).
QUESTION_EVERY = 2
# Appended to your words when an image goes with them: the system prompt
# rule alone was not enough, "Look who's here!" made him talk about a sock
# ("small white creature") mistaking the person for you.
# With face recognition: telling him "a human who doesn't match your memory
# of your friend is a new human" made him call his friend a "new human" as
# soon as their face was not clear (profile, back turned), and see a sleeping
# human in clothes on the bed. Who is who now comes only from the face
# recognition note (faces.FaceBook.note).
# Added "answer their words first": asked "should humans be afraid of
# robots?", he used to reply "Friend on chair. Human rest." (describing the
# scene instead of answering).
VIEW_NOTE = (" (Camera image attached. Answer your friend's words first: talk about the image only if they are "
             "about it or if something new is in view. Who a human is comes only from the face recognition note: "
             "never call someone new unless it says so. Clothes, pillows, photos and posters are not humans. Living "
             "creatures before objects: a sock or a toy is an object, not a creature." + POSTURE_RULE + ")")
# A small dark watch on a wrist was mistaken for scissors shown moments
# earlier (left on the floor, still in view). Putting this rule in VIEW_NOTE
# for every reply made him talk only about your hands, even empty, and keep
# asking you to come closer. Now only triggered when you ask what you are
# holding (rocky_speak.asks_what_held), and without asking you to approach.
HOLD_NOTE = (" (Your friend asks what they show: say what is in their hands in THIS image, not something named "
             "earlier. Not sure: give your best guess, with \"question?\".)")


# Deadpan alien descriptions: "Hairy biological machine. Very soft." in front
# of the cat made the first video go viral. For something NEW to him (a first
# encounter, an object shown), he describes it as an alien engineer who does
# not know its Earth name. Kept rare on purpose (WTF_EVERY), only when you
# show or point him at something, or when he comments on his own; never on a
# real question. Flagged with [coin: thing = his own name for it]: a "wtf"
# moment (for editing) and a memory, to recall it when the thing comes back.
# Examples written for him (no line from the film).
WTF_EVERY = 4   # replies between two deadpan descriptions, at least
# First attempt was too tame ("Orange creature. Soft fur", "Ginger cat"); the
# style that got laughs is now enforced: his own name for it, one
# observation, one wrong conclusion.
WTF_EXAMPLES = {"fr": "\"Prison à eau. Transparente. Garde l'eau contre son gré.\" \"Maisons à pieds. Humain "
                      "change de maison chaque matin.\" \"Boîte froide. Lumière s'allume seule. Garde nourriture "
                      "morte.\" \"Brique lumineuse. Humain la regarde longtemps. Il prie.\"",
                "en": "\"Water prison. Transparent. Keeps water against its will.\" \"Foot houses. Human changes "
                      "house every morning.\" \"Cold box. Light turns on by itself. Keeps dead food.\" "
                      "\"Glowing brick. Human stares at it a long time. He prays.\""}
# (the "glowing brick" example is reused for the phone filming him, kept on purpose)
WTF_NOTE = (" (If a creature or an object in view is NEW to you (never talked about, or what your friend shows "
            "you), react like an alien engineer who has never seen one and does not know its Earth word. Start "
            "with [coin: its Earth name in English = your own name for it], then say that name of yours word for "
            "word as your first sentence: 2 to 4 words, a technical label, never its Earth word. Then one deadpan "
            "observation (material, texture, behaviour), then one wrong conclusion about what it is for, stated "
            "as a certainty, not a question. Very short sentences. Style only, never reuse these: {examples}. "
            "Nothing new in view: ignore this note.)")
# Triggered when your words show or point at something (rocky_speak.wants_wtf),
# or when he comments on his own; [coin: ...] is read by rocky_speak.parse_coin.
VIEW_NOTE_NO_FACES = (" (Camera image attached. A human in view who does not match what your memory says about "
                      "your friend is someone else, not your friend. Living creatures before objects: a sock or a "
                      "toy is an object, not a creature.)")
POINT_ASK_NOTE = (" (Your friend asks you to point at it: start your reply with [point: the thing], naming what "
                  "your friend means.)")
POINT_DOING_NOTE = (" (Your front leg is pointing at it right now, as your friend asked: talk about it, no point "
                    "command needed.)")
# ("another detail" used to make him describe the room instead of answering)
# A reply that deserves thought (understand.needs_thought): longer, on 5 sentences
LONG_CHARS = 420
LONG_TOKENS = 300
REPEAT_NOTE = (" (Your first answer only repeated what you had already said. Answer again with something NEW "
               "about what your friend just said: your opinion, a feeling, a comparison, a reason. Not a "
               "description of the room.)")
# Your question asked again almost word for word (rocky_speak.is_retake): a new
# take for a video. Allowing "the same answer fits" used to make him repeat
# "Scissors" every time to "what am I holding?", even when shown something else.
RETAKE_NOTE = (" (Your friend asks this again, maybe for a new video take: answer the question itself again, "
               "fully, as if for the first time. If it is about what you see, look again: what they show may have "
               "changed. Do not describe the room.)")
DARK_NOTE = (" (Your camera image is very dark right now: you can barely see anything. React to that in "
             "character, for example ask your friend for some light.)")
LIGHT_BACK_NOTE = " (The light is back: you can see again.)"
# Dance steps: sway, hula, nod, paw taps, picked at random, change every 6s
# (12s on the first attempt was too long). Taps: the body must be still, so
# we wait for the sway's exit ramp to finish (~1.6s) first.
DANCE_STEPS = ("sway", "hula", "nod", "tap")
# Fault lines spoken out loud, in character (so you know what's wrong without
# looking at the console). Pre-rendered at startup: during an actual fault,
# neither the LLM nor the voice synthesis is called (the LLM can be the fault).
FAULT_LINES = {
    # Heat: not a problem for him, but it is for the robot.
    "en": {"wifi_weak": "Signal weak. Body far, slow.", "pi_hot": "Robot body hot! Me, no problem. Robot, problem.",
           "camera_lost": "Eyes no work! I see nothing.", "camera_back": "Eyes work again. Good good good.",
           "robot_lost": "Body no answer! Connection lost.", "brain_restart": "Brain restart. Wait, friend.",
           "mic_lost": "Ears no work! I hear nothing.", "mic_back": "Ears work again.",
           "pad_lost": "Controller lost! I lie down. Safety.",
           "bt_lost": "Bluetooth broken! No controller, no speaker. I lie down. I repair.",
           "bt_back": "Bluetooth repaired. Good good good."},
    "fr": {"wifi_weak": "Signal faible. Corps loin, lent.",
           "pi_hot": "Corps robot chaud ! Moi, pas problème. Robot, problème.",
           "camera_lost": "Yeux marchent plus ! Je vois rien.", "camera_back": "Yeux marchent encore. Bon bon bon.",
           "robot_lost": "Corps répond plus ! Connexion perdue.", "brain_restart": "Cerveau redémarre. Attends, ami.",
           "mic_lost": "Oreilles marchent plus ! J'entends rien.", "mic_back": "Oreilles marchent encore.",
           # Controller lost: the robot takes back control and lies down
           "pad_lost": "Manette perdue ! Je me couche. Sécurité.",
           # Robot's Bluetooth chip crashed (see bt_watchdog.py): said by the PC
           "bt_lost": "Bluetooth cassé ! Plus de manette, plus d'enceinte. Je me couche. Je répare.",
           "bt_back": "Bluetooth réparé. Bon bon bon."},   # (not "bien bien bien": see rhymes_with_bien)
}
CAMERA_LOST_S = 5.0
SELF_ECHO_TAIL_S = 0.5   # after a fault line, the mic still picks up the room's echo
SEARCH_CENTER_DEG = 15.0   # thing found further from center: he turns to face it before pointing
FRESH_LAG_S = 0.6          # robot camera stream lag: frame received at least this long after the move stops
GOTO_WALK_S = 1.0          # "go to the bottle": one approach step (~2 walking steps), stops halfway there
CURIOUS_EVERY_S = 600.0    # curiosity (goes to check a new object on his own): at most once every 10 min
WINK_CHANCE = 1 / 6        # happy reply: a wink (rare, to keep it funny)
# Expression arbitration (see express): a stronger expression in progress is
# not replaced. Strong: startles (noise, his name, too close); events: things
# that happen to him (found something, thumbs up, laughter, wake up...);
# words: his own and yours.
EXPR_WORDS, EXPR_EVENT, EXPR_STRONG = 1, 2, 3
EXPR_MIN_S = 0.8           # an expression stays at least this long (at equal priority)
# The body follows the eyes' emotion (features "body_emotions"): axes from
# rocky_look, fractions (height 1 = 8 mm, nose 1 = 5 deg, back 1 = 2 cm back,
# roll 1 = 8 deg to his right). "Mood" layer, see rocky_body. Everything is
# scaled x1.5 for visibility; the robot accepts up to control_modes.LEAN_MAX_FRAC (1.6).
MOOD_POSES = {
    "sad": {"height": -1.5, "nose": -0.9},        # slumped, nose down
    "happy": {"height": 0.9, "nose": 0.45},       # stands up straighter
    "amazed": {"nose": 1.2, "back": 0.45},        # nose up, leaning back a bit
    "puzzled": {"roll": 0.9},                     # tilted to one side
    "curious": {"nose": 0.6, "back": -0.6},       # leans forward a bit
    "tender": {"height": -0.45, "roll": -0.6},
    "wary": {"back": 0.75, "height": -0.45},      # guarded
    "surprised": {"back": 0.6, "height": 0.75},
    "closed": {"nose": -1.4, "height": -0.6},     # hide and seek: counting, eyes closed, head down
}
MOOD_MIN_S = 2.0
# Blink on pauses in his voice (end of sentence, feature "sentence_blink"):
# voice level below BLINK_VOICE for BLINK_PAUSE_S, after at least
# BLINK_MIN_TALK_S of talking, and no more than one every BLINK_EVERY_S.
BLINK_VOICE = 0.05
BLINK_PAUSE_S = 0.25
BLINK_MIN_TALK_S = 1.0
BLINK_EVERY_S = 1.5
ECHO_S = 1.0               # the mic still hears his voice or his legs for this long after (startle, rhythm)
RHYTHM_LISTEN_S = 8.0      # rhythm is looked for in these last seconds of mic audio
RHYTHM_IGNORE_S = 4.0      # transcription of your claps ("Applause"): ignored for this long
# While you talk (see listen_loop): a partial transcription at most every
# PARTIAL_EVERY_S, after PARTIAL_MIN_S of speech, over the last PARTIAL_MAX_S
# seconds. His name, your emotions, your laugh: he reacts before you even
# finish your sentence. Measured with whisper small, int8: 0.10s for 1.5-2s
# of audio, 0.18s for 4s, but 0.4s for 1s (and garbage output): never use
# less than 1.5s of audio (PARTIAL_MIN_S + 0.3s margin).
PARTIAL_MIN_S = 1.2
PARTIAL_EVERY_S = 1.0
PARTIAL_MAX_S = 4.0
LAUGH_EVERY_S = 8.0        # he laughs with you at most once per this long
INSPECT_S = 5.0            # you show him something: leans in for this long
MOTION_HOLD_S = 0.8        # his eyes stay on what moved for this long (see motion.py)
MOTION_SETTLE_S = 0.8      # after one of his own moves, the image still shakes: wait this long
# You ask him to search: his reply only says he is searching (he used to
# describe the "red box" before he had actually found it).
SEARCH_NOTE = (" (You start turning around to look for it right now. Say only, in a few words, that you are looking "
               "for it: do not describe it, you have not found it yet.)")
GOTO_NOTE = (" (You start going to it right now: you look for it, then walk to it. Say only, in a few words, that you "
             "are going: do not describe it.)")
SEARCH_PHOTO_NOTE = " (When you find it, you take its picture: no photo command now.)"
# You ask him to point at a thing the vision module cannot find in the
# image: he says so, instead of describing it as if he could see it.
POINT_NOT_SEEN_NOTE = (" (You looked carefully at your camera image but you cannot see the thing your friend wants "
                       "you to point at. Say so in one short sentence, in character, and ask your friend to show it "
                       "again, closer or in better light. Do not describe it. No point command.)")
# Robot WiFi (heartbeat response time): weak beyond WIFI_WEAK_S for
# WIFI_WEAK_BEATS beats in a row (or no response), announced at most once
# every WIFI_WARN_EVERY_S; all of it is logged in the moments file.
WIFI_WEAK_S = 1.0
WIFI_WEAK_BEATS = 3
WIFI_WARN_EVERY_S = 120.0
# Pi 3B+: it starts slowing down from 60 C (70 C measured inside the shell,
# with WiFi drops), heavily around 80 C. Announced beyond PI_HOT_C.
PI_HOT_C = 75.0
PI_HOT_EVERY_S = 600.0
MUSIC_COMMENT_MIN_S = 15.0
# [gesture: ...] in his reply, see system_prompt_body.txt: thumbs up is
# reliably recognized (8/8 in testing). The pointing finger goes through the
# neutral vision module (rocky_moves.FINGER_PROMPT) and is never flagged in
# the reply itself (0/16).
GESTURES = ("thumbs_up", "wave")
# Aggressive emotes refused when the LLM picks them in front of a human
# (used to pick an aggressive posture when someone new arrived). Checked
# against HUMAN_RECENT_S.
AGGRESSIVE_EMOTES = ("tough", "alarmed")
HUMAN_RECENT_S = 5.0
# Sudden noise (see startle.py): he startles (emote "alarmed"), then looks.
STARTLE_PROMPT = ("(A sudden loud noise just startled you: you jumped and raised your front legs. React in one "
                  "short sentence, in character: what was that? Look at your camera image for what made it.)")
STARTLE_EVERY_S = 60.0
# X on the gamepad in autonomous mode (see robot/autonomy.describe): handy for
# videos and demos, without waiting for a spontaneous comment.
DESCRIBE_PROMPT = ("(Your friend pressed a button on the gamepad to hear what you see. Describe what your camera "
                   "sees right now in two or three short sentences, in character: the main things and where they "
                   "are." + POSTURE_RULE + ")")
MUSIC_END_PROMPT = ("(The music just stopped. You {what} for about {seconds} seconds. "
                    "Say one or two short sentences, in character: what you think of this music or of your dance, "
                    "or one question to your friend about it.)")
# Music without being asked (feature "music_nod"): he only nods his head
# to the beat (BOB_AMP, a fraction of the full dance nod amplitude); "Rocky,
# dance!" starts the real dance (see rocky_moves.wants_dance).
BOB_AMP = 0.4
BOB_MIN_PERIOD_S = 0.8     # control_modes.SWAY_PERIOD_MIN_S
DANCE_ASK_WAIT_S = 120.0   # "dance" with no music playing: he will dance if music starts within this time
DANCE_NOTE = " (You start dancing to the music right now, with your whole body. Say only a few words.)"
DANCE_WAIT_NOTE = (" (There is no music right now: you will dance as soon as music plays. Say so in a few words, "
                   "in character.)")
DANCE_STOP_NOTE = " (You stop dancing and only nod along to the music. Say only a few words.)"
DANCE_SWITCH_S = 6.0
TAP_FADE_S = 1.8
IDLE_PROMPT = ("(Your friend says nothing. The attached image is what your camera sees right now. "
               "You are a curious alien engineer: comment on something you notice (a creature first if there is "
               "one, else an object, a mechanism, something that changed), in one or two short sentences, in "
               "character. Who a human is comes only from the face recognition note; clothes, pillows and photos "
               "are not humans. Do not describe again a human, a creature or an object you already talked about: "
               "if everything in view is already familiar, reply with exactly one word: SILENT."
               + POSTURE_RULE + ")")
# (the same cat used to get described 6 times in a session; before, only
# already-described humans were excluded.)
# Subject chosen separately upstream (see rocky_moves.SUBJECT_PROMPT, feature
# "new_topic"): a tripod got commented on 5 times despite the rule above.
IDLE_SUBJECT_NOTE = " (Talk about this: {thing}.)"
# "Wait, I'll be back" ([move: wait], see start_wait): he stays silent until
# you are back, for at most WAIT_MAX_S; no face for WAIT_GONE_S means you
# left, and your face coming back makes him welcome you.
WAIT_MAX_S = 600.0
WAIT_GONE_S = 4.0
WAIT_NOTE_MIN_S = 5.0      # shorter wait: you did not really leave, nothing to tell him
WAIT_BACK_PROMPT = ("(Your friend asked you to wait and went away. {seconds} seconds later, your friend is back in "
                    "front of your camera. Welcome your friend back in one short sentence, in character; you may ask "
                    "about what they went to do or get. No commands in square brackets.)")
WAIT_OVER_NOTE = " (You were waiting for your friend, as asked, for {seconds} seconds: now they talk to you again.)"
# Lines spoken as-is (hide and seek, photo), pre-rendered once like
# FAULT_LINES: counting without waiting on the LLM or voice synthesis.
GAME_LINES = {
    "fr": {**{f"n{i}": w for i, w in enumerate(("Un.", "Deux.", "Trois.", "Quatre.", "Cinq.", "Six.", "Sept.",
                                                 "Huit.", "Neuf.", "Dix !"), 1)},
           "ready": "Prêt ou pas, j'arrive !", "click": "Photo rangée !",
           },
    "en": {**{f"n{i}": w for i, w in enumerate(("One.", "Two.", "Three.", "Four.", "Five.", "Six.", "Seven.",
                                                 "Eight.", "Nine.", "Ten!"), 1)},
           "ready": "Ready or not, here I come!", "click": "Picture saved!",
           },
}
# Lines rendered with the English accent regardless of Rocky's language:
GAME_LINES_EN = set()


def shutter_sound(rate):
    """Camera shutter sound: two dry clicks ~50 ms apart (curtain opening,
    then closing), with a bit of metallic resonance, synthesized (no sound
    file to ship)."""
    rng = np.random.default_rng(7)
    out = np.zeros(int(rate * 0.18), np.float32)
    for start, amp in ((0.0, 0.9), (0.055, 0.7)):
        n = int(rate * 0.04)
        t = np.arange(n) / rate
        click = rng.normal(0, 1, n) * np.exp(-t / 0.004)                            # click
        click += 0.5 * np.sin(2 * np.pi * 3200 * t) * np.exp(-t / 0.012)           # spring, metal
        click += 0.6 * np.sin(2 * np.pi * 180 * t) * np.exp(-t / 0.010)            # camera body
        i = int(rate * start)
        out[i:i + n] += (amp * click / np.max(np.abs(click))).astype(np.float32)
    return 0.6 * out / np.max(np.abs(out))


# CC0 (see sounds/camera_shutter.ogg.license): versioned, unlike assets/ (clips from the film)
SHUTTER_FILE = os.path.join(vc.SCRIPT_DIR, "sounds", "camera_shutter.ogg")


def load_shutter(rate):
    """The real camera shutter sound (SHUTTER_FILE), mono at `rate`; falls
    back to the synthetic one (shutter_sound) if the file is missing or
    cannot be read."""
    try:
        import librosa
        import soundfile as sf
        audio, sr = sf.read(SHUTTER_FILE, dtype="float32")
        audio = audio.mean(axis=1) if audio.ndim > 1 else audio
        audio = librosa.resample(audio, orig_sr=sr, target_sr=rate)
        audio, _ = librosa.effects.trim(audio, top_db=40)
        return (0.7 * audio / max(1e-6, float(np.max(np.abs(audio))))).astype(np.float32)
    except Exception as e:  # noqa: BLE001
        print(f"[photo] {SHUTTER_FILE} unreadable ({e}) -- using synthetic sound")
        return shutter_sound(rate)


SHUTTER = load_shutter(vc.TTS_RATE)

# ---- Gags ----
EXPR_GAG = 9                # priority of the gag eyes: nothing replaces them
DUMB_NOTE = (" (Your friend tells you people think you are stupid. It hurts you a little. In your Rocky way, first "
             "say that it makes you sad, in one short sentence without a question mark, then end with one short "
             "question: why. No commands in square brackets.)")


COUNT_STEP_S = 1.0         # cache-cache : un nombre par seconde
HIDE_SEEK_NOTE = (" (You start a game of hide and seek: right after this reply you count to ten with your eyes "
                  "closed, then you search for your friend. Say one very short sentence, for example that you count "
                  "now and they must hide. No commands in square brackets.)")
# Timer ([timer: 10 min, take the cake out]): it rings, then nags once more
# TIMER_NAG_S later if you said nothing.
TIMER_NAG_S = 45.0
TIMER_PROMPT = ("(Your timer rings: {ago} ago, your friend asked you to remind them: \"{what}\". Tell your friend "
                "now, in one or two short urgent sentences, in character.)")
TIMER_NAG_PROMPT = ("(Your friend did not react to your reminder: \"{what}\". Remind them again, impatient. Start "
                    "with [emote: impatient].)")
TIMERS_NOTE = " (Timers running: {timers}.)"
TIME_NOTE = " (Right now it is {now}.)"
# "Look at Alice" ([look_at: Alice]): he turns toward her (known faces)
LOOK_AT_FOUND_PROMPT = ("(Your friend asked you to look at {name}. You turned and {name} is right in front of you "
                        "now. Say one short sentence to {name}, in character. No commands in square brackets.)")
LOOK_AT_LOST_PROMPT = ("(Your friend asked you to look at {name}. You turned all around but did not see {name}'s "
                       "face. Say so in one short sentence, in character. No commands in square brackets.)")
# "Make your ... face" ([face: sad]): the eye expressions (rocky_face.EXPRESSIONS)
FACE_ASK_NAMES = ("happy", "surprised", "curious", "amazed", "focused", "searching", "puzzled", "sad", "impatient",
                  "wink", "wary", "tender", "closed")
FACE_ALIASES = {"bored": "impatient", "suspicious": "wary", "angry": "wary", "loving": "tender",
                "eyes_closed": "closed", "sleepy": "closed", "thinking": "focused", "confused": "puzzled",
                "joyful": "happy", "glad": "happy", "astonished": "amazed", "shocked": "surprised"}
FACE_ASK_DEFAULT_S = 4.0
FACE_ASK_S = {"wink": 0.4, "surprised": 2.5}
PHOTO_DIR = os.path.join(brain_settings.VIDEOS_DIR, "photos")
PHOTO_STEP_S = 0.9         # photo countdown: one number at least every ...
PHOTO_GAP_S = 0.15         # ... and this pause after a longer number
TALKED_MAX = 12            # topics remembered (most recent)
TALKED_FORGET_S = 900.0    # beyond this, he can bring a topic up again
# Ignored for a long time: he ends up stomping his foot to get your attention.
BORED_PROMPT = ("(Your friend has not talked to you for a long time. You are getting impatient and a little "
                "bored.{emote} Say one short impatient sentence to get their attention, in character; you may ask "
                "them something.)")


# --------------------------------------------------------------------- main

MOVE_LOG_DIR = os.path.join(vc.SCRIPT_DIR, "logs", "moves")


def log_step(log_dir, img_b64, prompt, tags, text, actions, seconds):
    """Image seen + the LLM's decision, to understand a bad choice after the
    fact and replay prompts offline (replay_moves.py)."""
    try:
        n = len([f for f in os.listdir(log_dir) if f.endswith(".jpg")]) + 1
        image = f"{n:03d}.jpg"
        with open(os.path.join(log_dir, image), "wb") as f:
            f.write(base64.b64decode(img_b64))
        with open(os.path.join(log_dir, "steps.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps({"step": n, "t": round(time.time(), 2), "image": image, "prompt": prompt,
                                "tags": tags, "text": text, "actions": actions, "llm_s": round(seconds, 2)},
                               ensure_ascii=False) + "\n")
    except OSError as e:
        print(f"[log] {e}")


def default_model(args):
    """With a body: qwen3-vl:8b-instruct, pending real-world validation of
    gemma4-12b-nodraft (measured: 32/32 right side when pointing vs 18/32;
    needs --whisper-compute int8_float16 to fit in 12 GB). On a Mac: see
    accel.MAC_LLM."""
    if vc.accel.IS_MAC and args.llm == "llamacpp":
        name = args.model or args.size or "light"
        return vc.accel.MAC_SIZES.get(name, name)
    return args.model or ("qwen3-vl:8b-instruct" if (args.body or args.robot) else "gemma3:4b")


def trim_history(messages):
    """Keep the system prompt plus the recent exchanges, and only leave an
    image on the last message: several images in the history crash some
    vision models (seen in rocky_chat.py) and bloat the context."""
    if len(messages) - 1 > HISTORY_MESSAGES:
        del messages[1:len(messages) - HISTORY_KEEP]
    for m in messages[:-1]:
        m.pop("images", None)
        if m["role"] == "user":
            m["content"] = history_text(m.get("content", ""))   # without the internal notes


def rotate_log(path, max_bytes=LOG_MAX_BYTES):
    """Log too big -> renamed to .1 (the old .1 is replaced): never more
    than 2 x max_bytes on disk."""
    try:
        if os.path.getsize(path) > max_bytes:
            os.replace(path, path + ".1")
    except OSError:
        pass


def main():
    ap = argparse.ArgumentParser()
    if vc.accel.IS_MAC:
        ap.add_argument("size", nargs="?", choices=list(vc.accel.MAC_SIZES), default=None,
                         help="the LLM on a Mac: light (Gemma 4 E4B, the default), standard (12B, fewer mistakes, slower) "
                              "or large (26B, 32 GB Mac)")
    ap.add_argument("--model", default=None,
                     help="default: gemma3:4b; with a body, qwen3-vl:8b-instruct. Measured: gemma4-12b-nodraft "
                          "picks the right side 32/32 (qwen3-vl 18/32), with --whisper-compute int8_float16")
    ap.add_argument("--speaker-wav", default=brain_settings.voice(ROCKY_VOICE),
                     help=f"voice: .wav clip to clone, or a studio voice 'builtin:<name>' (see voices.py). "
                          f"Default: ROCKY_VOICE in settings.conf, else {ROCKY_VOICE}; cloned voice: {CLONED_VOICE}")
    ap.add_argument("--mode", choices=["mix", "fr", "en"], default=None,
                     help="default: ROCKY_LANGUAGE in settings.conf, else mix. mix: you speak French, Rocky replies in English; fr: all French; "
                          "en: all English (for videos)")
    ap.add_argument("--default-mode", choices=["mix", "fr", "en"], default=None,
                     help="for launchers: the mode when neither --mode nor ROCKY_LANGUAGE is set")
    ap.add_argument("--language", default=None, help="language of Rocky's voice (default follows --mode)")
    ap.add_argument("--user-language", default=None, help="language you speak to him in (default follows --mode)")
    ap.add_argument("--no-cam", action="store_true")
    ap.add_argument("--camera", default=None,
                     help=f"webcam index, or a stream URL. Default: with --robot, the robot's camera "
                          f"({ROBOT_CAMERA}), otherwise webcam 0")
    ap.add_argument("--body", action="store_true",
                     help="Rocky has a body: he can point with his leg and turn to look around. "
                          "Without --robot, movements are only shown (a no-op)")
    ap.add_argument("--robot", nargs="?", const=ROBOT_WS, default=None,
                     help=f"REALLY sends movements to the hexapod (default {ROBOT_WS})")
    ap.add_argument("--voice-out", choices=["auto", "robot", "pc"], default="auto",
                     help="where his voice plays: robot = the Pi plays it on its JBL speaker "
                          "(rocky_audio_sink.py), pc = the PC's audio output; auto (default) = robot with --robot "
                          "if it answers, otherwise the PC")
    ap.add_argument("--point-amount", type=float, default=20.0,
                     help="coxa degrees to point left/right (max 40, clamped on the robot side)")
    ap.add_argument("--point-cooldown", type=float, default=60.0,
                     help="minimum seconds between two leg-pointing gestures")
    ap.add_argument("--point-every", type=int, default=4,
                     help="minimum replies between two leg-pointing gestures")
    ap.add_argument("--walk-seconds", type=float, default=2.0,
                     help="duration of one walking step (explore, come to you); clamped to 4s on the robot")
    ap.add_argument("--walk-speed", type=float, default=0.4,
                     help="walking speed (0..1 of the stick; clamped to 0.6 on the robot)")
    # Measured with rocky_calib on the robot's camera: 0.6s = 20.8 deg,
    # 1.3s = ~47 deg (~38 deg/s). 1.2s = ~44 deg: with the wide field of
    # view (113 deg measured), "look around" makes a real full turn in 8
    # steps (it used to overshoot to 166 deg) and searching for someone is
    # twice as fast.
    ap.add_argument("--turn-seconds", type=float, default=1.2,
                     help="duration of one turn step (look elsewhere, search): 1.2s = ~44 deg")
    ap.add_argument("--come-tilt", type=float, default=0.6,
                     help="nose raised while searching for you (fraction 0..1 of the max tilt, ~17 degrees)")
    ap.add_argument("--no-move-log", action="store_true",
                     help="do not record movement images and decisions (logs/moves, see replay_moves.py)")
    ap.add_argument("--scan-every", type=float, default=30.0,
                     help="with --body: seconds of silence before Rocky turns on his own to look elsewhere "
                          "(0 = never)")
    ap.add_argument("--self-look-after", type=float, default=50.0,
                     help="with --body: seconds without you talking before he does a full 'look around me' "
                          "on his own (0 = never)")
    ap.add_argument("--bored-after", type=float, default=100.0,
                     help="seconds without you talking before he gets impatient (stomps his foot, calls out "
                          "to you), then again after this same delay each time (0 = never)")
    ap.add_argument("--vision", choices=["auto", "asked", "always"], default="asked" if vc.accel.IS_MAC else "auto",
                     help="asked (default on a Mac): image sent only if your words need it (see understand.py) or "
                          "when he speaks up on his own; auto: image sent only if the scene changed or you say 'look'... "
                          "(each image adds ~0.8s to the reply); always: on every turn")
    ap.add_argument("--thought", choices=["none", "auto", "longer", "plan"], default="auto" if vc.accel.IS_MAC else "none",
                     help="replies to the sentences that deserve thought (see understand.py). auto (default on a Mac): "
                          "3 to 5 linked sentences, after a short silent plan for a calculation or a comparison; "
                          "longer: never a plan; plan: always one; none: 1 to 3 short sentences, always")
    ap.add_argument("--scene-threshold", type=float, default=6.0,
                     help="scene change level above which Rocky looks again (a still scene: ~1.3; "
                          "the value is shown when Rocky reacts, to help tune it)")
    ap.add_argument("--idle", type=float, default=12.0,
                     help="seconds of silence before Rocky can comment on a change on his own")
    ap.add_argument("--wake", choices=["word", "always"], default="word",
                     help="word: Rocky only listens if you say his name, then the session stays open; "
                          "always: he answers everything he hears")
    ap.add_argument("--session-timeout", type=float, default=30.0,
                     help="seconds of silence before going back to idle (each exchange resets the timer)")
    ap.add_argument("--follow-up", type=float, default=15.0,
                     help="after Rocky speaks up on his own, seconds during which you can answer him "
                          "without saying his name again")
    ap.add_argument("--standby-factor", type=float, default=1.5,
                     help="while idle, Rocky comments less: delay and scene-change threshold multiplied "
                          "by this factor")
    ap.add_argument("--check", action="store_true",
                     help="check before filming (Ollama, VRAM, mic, output, camera, robot, ToF) "
                          "with no sound or movement, then exits")
    ap.add_argument("--no-dance", action="store_true",
                     help="no music detection (otherwise he reacts, and dances if he has a body)")
    ap.add_argument("--startle-db", type=float, default=-25.0,
                    help="level (dBFS) above which a sudden noise startles him (see startle.py); "
                         "higher = less sensitive")
    ap.add_argument("--no-startle", action="store_true", help="no startle reaction to sudden noises")
    ap.add_argument("--off", default="",
                    help="behaviors disabled for this session, comma-separated (names from "
                         "features.txt, where they can also be disabled for good)")
    ap.add_argument("--music-debug", action="store_true",
                    help="show the music detector's top 5 scores on every analysis (for tuning)")
    ap.add_argument("--dark-threshold", type=float, default=40.0,
                     help="average image brightness (0..255) below which Rocky notices it is dark")
    ap.add_argument("--forget", action="store_true",
                     help="Rocky forgets everything he remembered (old memory moved aside, not erased)")
    ap.add_argument("--no-memory", action="store_true", help="session with no memory (reads and writes nothing)")
    ap.add_argument("--no-faces", action="store_true", help="no face recognition (see faces.py)")
    ap.add_argument("--hotwords", default=HOTWORDS,
                     help=f"word(s) Whisper should favor (default {HOTWORDS}; \"\" = none)")
    # llama.cpp has been the default since silent_check measured 1.1s from
    # your last syllable to the first sound, with ~600 MB of VRAM free
    # (no Photoshop open).
    ap.add_argument("--llm", choices=["ollama", "llamacpp"], default="llamacpp",
                     help="llamacpp (default): served by llama.cpp, which reuses the already-read prompt "
                          "(~0.5s less per exchange, see llm.py; binaries in tools/llama.cpp, falls back to "
                          "Ollama if it fails to start); ollama: the old setup")
    ap.add_argument("--no-prefill", action="store_true",
                    help="with --llm llamacpp: do not prepare the image while you talk (for comparison)")
    ap.add_argument("--no-initiative", action="store_true", help="Rocky only talks when you talk to him")
    ap.add_argument("--no-greeting", action="store_true")
    ap.add_argument("--no-transform", action="store_true", help="no rewriting into Rocky-speak")
    ap.add_argument("--num-ctx", type=int, default=5120,
                     help="LLM context size. System prompt is 3169 tokens; 4096 only left room for 4 to 6 "
                          "history messages. 6144 uses 360 MB less than 8192 at the same latency; "
                          "worst case measured ~5000 tokens (40 long messages, summary, notes, 2 images, reply), "
                          "before the rolling summary capped the history. 5120 since 2026-10-25 (a bit more "
                          "VRAM headroom): largest prompt of a crowded 10 min demo 4266 tokens; a longer "
                          "request only drops the oldest messages (see llm._post_fitting)")
    ap.add_argument("--no-launch-check", action="store_true",
                    help="no GPU memory check at launch (see preflight.launch_check)")
    vc.add_voice_args(ap, speed=ROCKY_SPEED)
    ap.set_defaults(max_sentences=8, max_chars=200)
    args = ap.parse_args()
    t_boot = [time.time(), time.time()]

    def tick(label):
        """Duration of each startup step (to help speed it up)."""
        now = time.time()
        print(f"[startup] {label}: {now - t_boot[1]:.1f} s (total {now - t_boot[0]:.1f} s)")
        t_boot[1] = now

    # Active behaviors (see features.py); the older options are part of this too.
    feat = features_mod.Features(off=args.off.split(","))
    if args.no_dance:
        feat.off.add("dance")
    if args.no_startle:
        feat.off.add("startle")
    args.no_dance, args.no_startle = not feat.on("dance"), not feat.on("startle")
    if not feat.on("impatience"):
        args.bored_after = 0
    if not feat.on("look_around"):
        args.self_look_after = 0
    if not feat.on("scan"):
        args.scan_every = 0
    print(f"[behaviors] disabled: {feat.summary()}"
          + (f" -- unknown (typo?): {', '.join(feat.unknown)}" if feat.unknown else ""))
    vc.apply_device_args(args)
    for path in (LATENCY_LOG, ERROR_LOG):
        rotate_log(path)
    if args.camera is None:
        args.camera = ROBOT_CAMERA if args.robot else "0"
    elif args.camera.endswith(":8080/stream"):
        args.camera += f"?fps={ROBOT_CAMERA_FPS}"   # old command with the full URL: same lightening

    if args.check:
        import preflight
        raise SystemExit(0 if preflight.run(args, default_model(args)) else 1)
    if not args.no_launch_check:
        import preflight
        preflight.launch_check(model=default_model(args))   # close everything before Rocky, and enough GPU memory

    if not vc.voice_exists(args.speaker_wav):
        raise FileNotFoundError(f"reference voice not found: {args.speaker_wav} "
                                "(see the setup of github.com/Kuberwastaken/rocky-tts)")

    args.mode = brain_settings.language_mode(args.mode, args.language, args.default_mode)
    rocky_lang, user_lang = {"mix": ("en", "fr"), "fr": ("fr", "fr"), "en": ("en", "en")}[args.mode]
    args.language = args.language or rocky_lang
    args.user_language = args.user_language or user_lang
    print(f"[voice] {args.speaker_wav}, speed {args.speed}")
    with open(SYSTEM_PROMPT_PATH, "r", encoding="utf-8") as f:
        system_prompt = f.read()
    if args.language == "fr":
        system_prompt += "\n\n" + FRENCH_OVERRIDE
    # The end-of-session log only needs his personality: with the body and
    # the memories (3271 tokens in all) it went over llama.cpp's 4096.
    persona_prompt = system_prompt
    mem = None
    if not args.no_memory:
        mem = RockyMemory()
        if args.forget:
            mem.forget()
            print("[memory] Rocky forgot everything (old memory moved aside in memory/)")
        print(f"[memory] {len(mem.facts)} memory(ies)")
    body = None
    args.model = default_model(args)
    if args.body or args.robot:
        with open(BODY_PROMPT_PATH, "r", encoding="utf-8") as f:
            system_prompt += "\n\n" + f.read()
        # With --robot (without it: dry-run body, link with no URL), WAIT for
        # the robot (program restarting, Pi booting...) instead of falling
        # back to dry run: otherwise Rocky woke up and talked on his own
        # without waiting for L1 + B.
        link = None
        while link is None:
            try:
                link = HexapodLink(args.robot)
            except Exception as e:  # noqa: BLE001 -- Pi off, program not started...
                print(f"[body] robot unreachable ({type(e).__name__}) -- start 'hexapod' on the Pi, "
                      "waiting (Ctrl+C to stop)")
                time.sleep(3.0)
        body = RockyBody(link, point_amount=args.point_amount, turn_seconds=args.turn_seconds,
                         walk_speed=args.walk_speed, point_cooldown=args.point_cooldown,
                         point_every=args.point_every, locate=lambda thing: locate(thing))
        print(f"[body] {'REAL -- ' + args.robot if args.robot else 'dry run (movements printed, nothing is sent)'}")
    base_prompt = system_prompt   # without the memories (see fresh_start)
    if mem:
        system_prompt += "\n\n" + mem.prompt_section()
    # On the real robot, Rocky is only awake in autonomous mode, handed over
    # and taken back with the gamepad (hold L1 + B, see robot/autonomy.py).
    gated = body is not None and not body.link.dry_run
    messages = [{"role": "system", "content": system_prompt}]
    options = {"num_ctx": args.num_ctx}
    # qwen3 and gemma4 "think" before answering unless told not to: seconds
    # lost, and sometimes an empty reply.
    extra = {"think": False} if vc.llm.thinks(args.model) else None

    camera = None
    if not args.no_cam:
        try:
            camera = Camera(args.camera)
            tick("camera")
        except RuntimeError as e:
            print(f"[cam] {e} -- Rocky will be blind.")
    scene = SceneWatch(camera)
    # Known faces (see faces.py): on the CPU, a few ms per image
    facebook = None
    if camera and not args.no_faces:
        import faces as faces_mod
        if faces_mod.available():
            facebook = faces_mod.FaceBook()
            tick("faces")
            first = camera.latest()
            if first is not None:
                facebook.scan(first)   # first pass is slower (initialization)
            print(f"[faces] {', '.join(f'{n} ({len(e)})' for n, e in facebook.people.items()) or 'none known'}")
        else:
            print("[faces] models missing (faces.py --fetch) -- no recognition")
    # Things you showed him, with their photo (see objects.py)
    objbook = None
    if camera and not args.no_memory and feat.on("object_photos"):
        import objects as objects_mod
        objbook = objects_mod.ObjectBook()
        if objbook.names():
            print(f"[objects] {', '.join(objbook.names())}")
    # Views of the room from one day to the next (see room.py), during look-arounds
    roommem = None
    if camera and body and not args.no_memory:
        import room as room_mod
        roommem = room_mod.RoomMemory()
    friend_name = None
    if mem:
        import re
        names = [m.group(1) for f in mem.facts for m in [re.search(r"Friend's name is (\w+)", f["fact"])] if m]
        friend_name = names[-1] if names else None
    own_hotwords = args.hotwords   # then with the names he remembers
    if own_hotwords:
        args.hotwords = understand.hotwords(own_hotwords, mem)
    # Your voice (see voice_id.py): on the CPU, ~30 ms per sentence, during transcription
    voicebook = None
    if not args.no_memory and feat.on("known_voice"):
        import voice_id
        if voice_id.available():
            voicebook = voice_id.VoiceBook()
            print(f"[voice] {', '.join(f'{n} ({len(e)})' for n, e in voicebook.people.items()) or 'none known'}")
            if friend_name and friend_name not in voicebook.people:
                print(f"[voice] your voice is not enrolled: voice_id.py enroll {friend_name} my_voice.wav")
        else:
            print("[voice] model missing (voice_id.py --fetch) -- no voice recognition")

    # LLM (llama.cpp server, loading, prompt, first image) in a thread, AT THE
    # SAME TIME as XTTS and whisper (~6s saved with Ollama, more with
    # llama.cpp which takes 15-25s to start).
    llm_boot = {"server": None, "error": None, "done": threading.Event()}

    def boot_llm():
        try:
            if args.llm == "llamacpp":
                import atexit
                import llm
                try:
                    llm.configure("llamacpp")
                    llm_boot["server"] = llm.LlamaServer(args.model, ctx=args.num_ctx)
                    atexit.register(llm_boot["server"].stop)
                except Exception as e:  # noqa: BLE001 -- missing binaries, full VRAM...: Rocky starts anyway
                    if llm.is_hf(args.model):
                        raise   # a model Ollama does not have: nothing to fall back to
                    print(f"[llm] llama.cpp unavailable ({e}) -- falling back to Ollama")
                    llm.configure("ollama")
                    args.llm = "ollama"
            vc.ollama_warmup(args.model, system_prompt, extra=extra, options=options)
            warm_img = camera.jpeg_b64() if camera else None
            if warm_img:
                # First image: the vision module takes several seconds to
                # initialize, better do it now.
                warm = [{"role": "system", "content": system_prompt},
                        {"role": "user", "content": "(test)", "images": [warm_img]}]
                for _ in vc.stream_sentences(args.model, warm, 1, 20, extra=extra, options=options):
                    break
        except Exception as e:  # noqa: BLE001 -- re-raised in the main thread
            llm_boot["error"] = e
        finally:
            llm_boot["done"].set()

    print(f"[init] loading the LLM ({args.model}, {args.llm}) in parallel...")
    threading.Thread(target=boot_llm, daemon=True).start()

    print("[init] loading XTTS-v2 (GPU)...")
    xtts = vc.load_xtts(half=not args.xtts_fp32, device=args.tts_device)
    gpt, spk, _ = vc.load_voice(xtts, args.speaker_wav)
    voice = (gpt, spk)
    settings = vc.tts_settings(xtts, args)
    base_speed = settings["speed"]   # [voice: normal] (see tune_voice)
    tick("XTTS")

    print("[init] loading whisper (GPU)...")
    whisper = vc.accel.load_whisper(args.whisper_model, args.whisper_compute)
    tail_whisper = vc.accel.tail_whisper(whisper, args.whisper_model)
    vad = vc.StreamingVAD()
    tick("whisper")

    llm_boot["done"].wait()
    if llm_boot["error"]:
        raise llm_boot["error"]
    llama_server = llm_boot["server"]
    if llama_server:
        import llm
    tick("LLM ready (in parallel)")
    print("[init] warming up (XTTS, whisper)...")
    for _ in xtts.inference_stream("Warm up the voice now.", args.language, gpt, spk, **settings):
        pass
    vc.transcribe(whisper, np.zeros(vc.MIC_RATE, dtype=np.float32), args.user_language)
    if tail_whisper is not whisper:
        vc.transcribe(tail_whisper, np.zeros(vc.MIC_RATE, dtype=np.float32), args.language)
    tick("warm-ups")

    player = None
    if args.robot and args.voice_out != "pc":
        # His voice on the robot's JBL speaker, through the Pi: the JBL follows
        # the robot, far from the PC. Pi unreachable: PC output.
        from urllib.parse import urlparse
        host = urlparse(args.robot).hostname
        try:
            player = vc.RobotPlayer(vc.TTS_RATE, host)
        except OSError as e:
            print(f"[audio] voice through the robot impossible ({e}) -- using PC sound output")
            if args.voice_out == "robot":
                raise SystemExit("--voice-out robot: start hexapod-rocky-audio on the Pi")
    player = player or vc.Player(vc.TTS_RATE)
    session = wake.Session(args.session_timeout, always=args.wake == "always")
    state = {"last_activity": time.time(), "since_question": QUESTION_EVERY,
             "pointing": False, "reason": None, "scan_dir": "left",
             "behavior": None, "halt_seq": 0, "move_request": None, "pending": None, "talking": False,
             "thinking": False, "sub_pending": None, "dark": False, "music": False,
             "recent": collections.deque(maxlen=RECENT_REPLIES), "greeted_at": 0.0,
             # Last time YOU talked to him, and his "long" initiatives (see wants_to_talk).
             "last_user": time.time(), "last_bored": 0.0, "last_self_look": 0.0,
             "gesture": None, "looked": False, "reply_image": None, "defer_look": False, "llm_look": None,
             "llm_busy": False, "mic_lost": False, "look": None,
             # What he already talked about (pointed at, commented on his own), see idle_subject
             "talked": collections.deque(maxlen=TALKED_MAX),
             "waiting": None,   # he is waiting for you (see start_wait): {"since", "gone"}
             "timers": [], "photo": False,   # timers ({"due", "what", "set", "fired"}), photo requested
             "fresh_seen": body.link.fresh_starts if body else 0,   # L1 + Y already handled (see fresh_start)
             "since_wtf": WTF_EVERY}   # replies since his last off-beat description (see WTF_NOTE)
    gaze = gaze_mod.Gaze()   # what he looks at (eye, nose), see gaze_loop
    subs = None
    hud = {"rocky": "", "rocky_t": 0.0, "user": "", "user_t": 0.0, "decision": "", "decision_t": 0.0}

    stt_lock = threading.Lock()

    def stt(audio):
        with stt_lock:
            return vc.transcribe(whisper, audio, args.user_language, hotwords=args.hotwords)

    def tail_check(audio, text):
        """His voice, cut after the last word of the text if XTTS made up more (vc.trim_tail)."""
        with stt_lock:
            return vc.trim_tail(tail_whisper, audio, text, args.language)

    def early_transcribe(audio):
        """Early transcription (see voice_core.endpoint): the text, and whether
        it is a finished sentence (then Rocky does not wait the full --silence)."""
        text = stt(audio)
        on_heard(text)
        return text, wake.sentence_finished(text)

    def on_heard(text):
        """What you say, mid-sentence (listen_loop, early_transcribe) or
        finished: his reactions BEFORE his reply. His name: he pricks up his
        ears; your laugh: he laughs; your emotions: his eyes. Each at most
        once per utterance."""
        if not text or not awake():
            return
        if state.get("heard_key") != vc.SPEECH["t_start"]:
            state["heard_key"], state["heard_done"] = vc.SPEECH["t_start"], set()
        done, now = state["heard_done"], time.time()
        if "perk" not in done and feat.on("ears_perk") and wake.split_wake(text)[0]:
            done.add("perk")
            print("[listen] his name -- he pricks up his ears")
            express("surprised", 1.2, EXPR_STRONG)
            gaze.perk(now)   # the body turns to you at once (see gaze_loop)
            if body and state["behavior"] is None and not state["music"]:
                body.perk()
        if state["music"]:
            return   # Whisper transcribes song lyrics: no laughing, no emotions
        if "laugh" not in done and feat.on("laugh") and moves.is_laugh(text) \
                and now - state.get("laugh_t", 0.0) > LAUGH_EVERY_S:
            done.add("laugh")
            state["laugh_t"] = now
            print("[listen] you laugh -- he laughs with you")
            moment("rire", "il rit avec toi")
            express("happy", 2.0)
            if body and state["behavior"] is None:
                body.laugh()
        elif feat.on("listening_reactions") and "laugh" not in done:
            e = moves.feeling_from_words(text)
            if e and e not in done:
                done.add(e)
                express(e, 3.0, EXPR_WORDS)

    def listen_loop():
        """Partial transcription while you talk (see PARTIAL_*), for on_heard.
        Only in the middle of speech (never during the final silence, when the
        real transcription starts: it would wait for the lock)."""
        last = 0.0
        while True:
            time.sleep(0.1)
            s, now = vc.SPEECH, time.time()
            if (not s["active"] or now - s["t_voice"] > 0.1 or now - s["t_start"] < PARTIAL_MIN_S
                    or now - last < PARTIAL_EVERY_S or state["music"] or not awake()):
                continue
            audio = vc.recent_audio(min(now - s["t_start"] + 0.3, PARTIAL_MAX_S))
            if audio is None or not stt_lock.acquire(blocking=False):
                continue
            try:
                text = vc.transcribe(whisper, audio, args.user_language, hotwords=args.hotwords)
            except Exception:  # noqa: BLE001 -- only a head start, the real transcription follows
                text = ""
            finally:
                stt_lock.release()
            last = time.time()
            if s["active"]:
                on_heard(text)

    def motion_loop():
        """What moves in the image (see motion.py), for his eyes when there
        is no face. Only while he stands still."""
        import motion as motion_mod
        watch_m, last_t, still = motion_mod.MotionWatch(), 0.0, 0.0
        while True:
            time.sleep(0.1)
            now = time.time()
            if (not awake() or state["music"] or state["behavior"] is not None
                    or (body and (body.busy() or now < body.nod_until))):
                watch_m.reset()
                still = now
                continue
            if now - still < MOTION_SETTLE_S or camera.t_frame == last_t:
                continue
            last_t = camera.t_frame
            frame = camera.latest()
            pos = watch_m.update(frame) if frame is not None else None
            if pos:
                state["motion"] = (pos, now)

    def whisper_keepwarm():
        """Whisper "cools down" after a few seconds unused: 0.39-0.47s per
        transcription instead of 0.19 (measured), so on almost every exchange
        (it is unused while Rocky talks). Keeping the GPU or the CPU busy does
        not help; a short Whisper pass on 0.5s of silence every 2s does: 0.19s
        all the time. Never at the same time as a real transcription (stt_lock)."""
        blip = np.zeros(vc.MIC_RATE // 2, dtype=np.float32)
        while True:
            time.sleep(2.0)
            if vc.SPEECH["active"]:
                continue   # you are talking: the real transcription is coming, do not delay it
            if tail_whisper is not whisper and state["talking"]:
                continue   # nor the check of his voice (a big Whisper's pass is long)
            if stt_lock.acquire(blocking=False):
                try:
                    vc.transcribe(whisper, blip, args.user_language, hotwords=args.hotwords)
                except Exception:  # noqa: BLE001
                    pass
                finally:
                    stt_lock.release()

    def start_voice_id(audio):
        """Who is talking (see voice_id.py), in a thread: ~30 ms of CPU while
        the GPU transcribes. Returns the function that waits for the result:
        (name or None, score or None, embedding, duration in s)."""
        box = {}

        def run():
            try:
                box["r"] = (*voicebook.identify(audio), len(audio) / vc.MIC_RATE)
            except Exception as e:  # noqa: BLE001 -- no verdict rather than a broken turn
                print(f"[voice] recognition failed ({e})")
        th = threading.Thread(target=run, daemon=True)
        th.start()

        def result():
            th.join(1.0)
            return box.get("r")
        return result

    def voice_check(job, text):
        """Note for the LLM if it is not you talking (otherwise ""). A sentence
        surely from you adds to your profile (on Rocky's mic). Each verdict
        goes to <session>_qui_parle.jsonl, to tune the thresholds."""
        r = job()
        if not r or r[1] is None:
            return ""
        name, score, emb, secs = r
        if moves.is_laugh(text) or wake.is_filler(text) or len(text.split()) < 2:
            # A laugh, an "ah": not enough voice. Your laugh (-0.01) was taken
            # for another voice -> "New human creature".
            print(f"[voice] laugh or hesitation ({score:.2f}) -- no verdict")
            return ""
        note = voice_id.note(name, score, friend_name)
        learned = not note and voicebook.learn(name, emb, secs, score)
        verdict = name or ("autre" if note else "incertain")
        print(f"[voice] {verdict} ({score:.2f}, {secs:.1f}s){' -- profile updated' if learned else ''}")
        if note:
            moment("voix", f"pas ta voix ({score:.2f}) : {text}")
        if subs:
            try:
                with open(f"{subs.stem}_qui_parle.jsonl", "a", encoding="utf-8") as f:
                    f.write(json.dumps({"t": round(time.time() - subs.t0, 1), "qui": verdict, "score": round(score, 3),
                                        "duree_s": round(secs, 1), "appris": bool(learned), "texte": text},
                                       ensure_ascii=False) + "\n")
            except OSError:
                pass
        return note

    def log_latency(stats, t_spoke, t_end, t_stt, image, heard):
        """One line per exchange in logs/latence.jsonl: what you feel (from
        your last syllable to the first sound, speaker excluded) and each step."""
        first = stats.get("t_first_audio")
        if first is None:
            return
        row = {"t": round(time.time(), 1), "ressenti_s": round(first - t_spoke, 2),
               "attente_silence_s": round(t_end - t_spoke, 2), "stt_s": round(t_stt - t_end, 2),
               "llm_1re_phrase_s": round(stats["t_first_sentence"] - t_stt, 2),
               "voix_1er_son_s": round(first - stats["t_first_sentence"], 2), "image": image,
               "transcription_anticipee_s": round(heard["early_stt_s"], 2) if "early_stt_s" in heard else None,
               "llm": args.llm, "image_preparee": bool(image and state.get("prefilled")),
               # sound card buffer, to add to the felt latency (WASAPI 0.025, MME 0.182; Bluetooth excluded)
               "tampon_sortie_s": round(player.stream.latency, 3) if hasattr(player, "stream") else None,
               "sortie": getattr(player, "api", None),
               # last measurement (vram_watch): is a slowdown caused by low memory?
               "vram_libre_mo": report.get("vram_now_mb"), "ram_libre_mo": report.get("ram_now_mb")}
        report["latences"].append(row["ressenti_s"])
        if row["transcription_anticipee_s"] is not None:
            report["stt"].append(row["transcription_anticipee_s"])
        print(f"[latency] {row['ressenti_s']:.2f}s from your last syllable to the first sound "
              f"(silence {row['attente_silence_s']:.2f} + stt {row['stt_s']:.2f} + LLM {row['llm_1re_phrase_s']:.2f}"
              f" + voice {row['voix_1er_son_s']:.2f})" + (" [image prepared]" if row["image_preparee"] else ""))
        try:
            os.makedirs(os.path.dirname(LATENCY_LOG), exist_ok=True)
            with open(LATENCY_LOG, "a", encoding="utf-8") as f:
                f.write(json.dumps(row) + "\n")
        except OSError:
            pass

    def moment(kind, text):
        """Highlight for video editing and debugging (<date>_moments.txt)."""
        if subs:
            subs.moment(kind, text)

    fault_audio = {}
    # For the end-of-session report (see print_report)
    report = {"latences": [], "stt": [], "pannes": collections.Counter(), "rtt": [], "wifi_faible": [],
              "erreurs": 0, "vram_min_mb": None, "ram_min_mb": None}

    pc_out = {"player": None}

    def pc_player():
        """PC sound output, to announce a fault when the robot's JBL is silent."""
        if not isinstance(player, vc.RobotPlayer):
            return player
        if pc_out["player"] is None:
            pc_out["player"] = vc.Player(vc.TTS_RATE)
        return pc_out["player"]

    def announce(key, even_asleep=False, through_mute=False, on_pc=False):
        """Fault said out loud (FAULT_LINES), always printed and logged.
        through_mute: said even if his speech was just cut (player.mute).
        on_pc: through the PC speakers (the robot's JBL is silent)."""
        text = FAULT_LINES["fr" if args.language == "fr" else "en"][key]
        print(f"[fault] {key} -- Rocky: \"{text}\"")
        moment("panne", key)
        report["pannes"][key] += 1
        audio = fault_audio.get(key)
        if audio is None or not (even_asleep or awake()):
            return
        if on_pc:
            try:
                pc_player().push(audio)
            except Exception as e:  # noqa: BLE001 -- no sound on the PC: printed only
                print(f"[fault] PC sound unavailable ({e})")
            return
        play_line(audio, text, through_mute)

    def say_line(key):
        """Canned line (GAME_LINES: counting, "click"), said right away.
        Returns its duration (s), 0 if it could not be rendered."""
        audio = fault_audio.get(key)
        if audio is None:
            return 0.0
        play_line(audio, GAME_LINES["fr" if args.language == "fr" else "en"][key])
        return len(audio) / vc.TTS_RATE

    def play_line(audio, text, through_mute=False):
        start = time.time() + player.remaining()
        if through_mute and player.muted:
            # Mute keeps the rest of his cut reply silent; only this line gets through
            player.muted = False
            player.push(audio)
            player.muted = True
        else:
            player.push(audio)
        # Played with the mic open: what the mic picks up until the end is his
        # own voice ("Weak signal. Body far, slow." was transcribed as if you
        # said it, and Rocky answered "Strange words").
        if start > state.get("self_audio_until", 0.0):
            state["self_audio_from"] = start
        state["self_audio_until"] = max(state.get("self_audio_until", 0.0),
                                        start + len(audio) / vc.TTS_RATE + SELF_ECHO_TAIL_S)
        if subs and text:
            subs.add("rocky", start, start + len(audio) / vc.TTS_RATE, text)

    def wifi_watch():
        """Robot response time (heartbeat every 0.5s): weak WiFi episodes
        logged with the time (to link a glitch to a WiFi drop) and announced
        in character, at most every 2 min. Also the Pi temperature (in the
        heartbeat): above PI_HOT_C, Rocky says he is hot, at most every
        PI_HOT_EVERY_S."""
        from hexapod_link import WifiMonitor
        mon = WifiMonitor(body.link, WIFI_WEAK_S, WIFI_WEAK_BEATS)
        report["rtt"] = mon.samples
        last_warn = last_hot = 0.0
        while True:
            time.sleep(0.5)
            now = time.time()
            temp = body.link.cpu_temp
            if temp is not None:
                report["pi_temp_max"] = max(report.get("pi_temp_max") or 0.0, temp)
                if temp >= PI_HOT_C and now - last_hot > PI_HOT_EVERY_S:
                    last_hot = now
                    print(f"[pi] {temp:.0f} degrees -- the Pi is overheating (it slows down, so does the WiFi)")
                    moment("pi", f"chaud ({temp:.0f} degres)")
                    announce("pi_hot", even_asleep=True)
            event = mon.sample(now)
            if event and event[0] == "weak":
                print(f"[wifi] weak: the robot answers in {event[1]:.1f} s")
                moment("wifi", f"faible ({event[1]:.1f} s)")
                if now - last_warn > WIFI_WARN_EVERY_S:
                    last_warn = now
                    announce("wifi_weak")
            elif event:
                _, dur, worst = event
                report["wifi_faible"].append((dur, worst))
                print(f"[wifi] back (weak for {dur:.0f} s, worst {worst:.1f} s)")
                moment("wifi", f"revenu (faible {dur:.0f} s, pire {worst:.1f} s)")

    def vram_watch():
        """Free VRAM (whole card, other software included) every VRAM_CHECK_S:
        below VRAM_LOW_MB, Windows spills over into PC memory and everything
        slows down with no error. Reported in the console (at most every
        5 min) and in the report, not out loud."""
        import preflight
        last_warn = {"vram": 0.0, "ram": 0.0}
        while True:
            mb = preflight.vram_mb()
            if mb is not None:
                free_mb = mb[1] - mb[0]
                report["vram_now_mb"] = free_mb
                low = report["vram_min_mb"]
                report["vram_min_mb"] = free_mb if low is None else min(low, free_mb)
                if free_mb < VRAM_LOW_MB and time.time() - last_warn["vram"] > 300:
                    last_warn["vram"] = time.time()
                    print(f"[vram] only {free_mb:.0f} MB free on the graphics card -- close Photoshop, "
                          f"Chrome, Premiere... or Rocky slows down")
                    moment("vram", f"{free_mb:.0f} Mo libres")
            # PC RAM too (the PC once froze with full RAM and no warning)
            ram = preflight.ram_mb()
            if ram is not None:
                report["ram_now_mb"] = ram[0]
                low = report["ram_min_mb"]
                report["ram_min_mb"] = ram[0] if low is None else min(low, ram[0])
                if preflight.ram_low(ram[0], RAM_LOW_MB) and time.time() - last_warn["ram"] > 300:
                    last_warn["ram"] = time.time()
                    print(f"[ram] only {ram[0] / 1024:.1f} GB of free RAM on the PC -- close what eats it "
                          f"(browser, video...), or everything freezes")
                    moment("ram", f"{ram[0] / 1024:.1f} Go libres")
            if mb is None and ram is None:
                return
            time.sleep(VRAM_CHECK_S)

    def print_report():
        """End-of-session report, in a few lines."""
        lines = [f"=== Session report ({(time.time() - t_boot[0]) / 60:.0f} min) ==="]
        lat = sorted(report["latences"])
        if lat:
            p90 = lat[min(len(lat) - 1, int(0.9 * len(lat)))]
            lines.append(f"  responsiveness: {len(lat)} exchanges, median {lat[len(lat) // 2]:.2f} s, "
                         f"9 out of 10 under {p90:.2f} s, worst {lat[-1]:.2f} s (from your last syllable to the first sound)")
        if report["stt"]:
            slow = sum(1 for s in report["stt"] if s > 0.3)
            lines.append(f"  transcription: {slow} slow (> 0.3 s) out of {len(report['stt'])}")
        if report["rtt"]:
            r = sorted(report["rtt"])
            ep = report["wifi_faible"]
            lines.append(f"  robot WiFi: median response {r[len(r) // 2] * 1000:.0f} ms, worst {r[-1]:.1f} s"
                         + (f", {len(ep)} drop(s) ({sum(d for d, _ in ep):.0f} s in all)" if ep else ", stable"))
        if report.get("pi_temp_max"):
            hot = report["pi_temp_max"]
            lines.append(f"  Pi: hottest {hot:.0f} degrees"
                         + (" -- it slows down (airflow?)" if hot >= PI_HOT_C else ""))
        if report["vram_min_mb"] is not None:
            low = report["vram_min_mb"]
            lines.append(f"  VRAM: lowest {low:.0f} MB free"
                         + (" -- too tight, other software was using it" if low < VRAM_LOW_MB else ""))
        if report["ram_min_mb"] is not None:
            low = report["ram_min_mb"]
            lines.append(f"  PC RAM: lowest {low / 1024:.1f} GB free"
                         + (" -- too tight" if low < RAM_LOW_MB and not vc.accel.IS_MAC else ""))
        pannes = ", ".join(f"{k} x{n}" for k, n in report["pannes"].items())
        lines.append(f"  faults: {pannes or 'none'}; unexpected errors: {report['erreurs']}"
                     + (" (details: logs/erreurs.log)" if report["erreurs"] else ""))
        print("\n" + "\n".join(lines))
        if subs:
            with open(subs.moments, "a", encoding="utf-8") as f:
                f.write("\n".join(lines) + "\n")

    def camera_watch():
        """Camera lost for more than CAMERA_LOST_S (Pi off, WiFi), then back."""
        lost = False
        while True:
            time.sleep(1.0)
            age = camera.age()
            if not lost and age > CAMERA_LOST_S:
                lost = True
                announce("camera_lost")
            elif lost and age < 1.0:
                lost = False
                announce("camera_back")

    def face_state():
        if player.busy():
            return "speaking"
        if state["thinking"]:
            return "thinking"
        return "listening" if awake() and session.is_open() else "standby"

    def hud_snapshot():
        b = state["behavior"]
        return {**hud, "state": face_state(), "behavior": b.name if b else ("dance" if state["music"] else None),
                "tof_mm": body.link.tof_mm if body else None, "obstacle": body.link.obstacle if body else False}

    def show_line(sentence):
        """Spoken line (after rewriting) -> video overlay, and his eye
        expression from his words (see rocky_moves.expression_from_line)."""
        if sentence:
            hud["rocky"], hud["rocky_t"] = sentence, time.time()
            e = moves.expression_from_line(sentence)
            if e == "happy" and feat.on("wink") and random.random() < WINK_CHANCE:
                express("wink", 0.15, EXPR_WORDS)   # now and then, a wink instead of the smile
            elif e:
                express(e, 3.5, EXPR_WORDS)
        return sentence

    def speech_filter(rewrite, allow_question=lambda: True, repeats=True, answering=False):
        """Chain applied to each sentence before the voice: Rocky rewrite,
        then removal of what he already said in his last replies (and earlier
        in this one), a single question that ends the reply (none if
        allow_question() is false), then the video overlay.
        repeats=False (you asked your question again, so the anti-repeat
        filter must not kick in): only within this reply. answering=True (a
        direct question): same, but emphasis stays rare."""
        said_now = []
        asked = [False]

        def f(sentence):
            recent = list(state["recent"]) if repeats else []
            out = limit_emphasis(rewrite(sentence), recent, said_now,   # "bien bien bien" is rare,
                                 rhyme=rhymes_with_bien(friend_name))   # and never with a name rhyming with it
            if answering:
                recent = []   # "I am Rocky" is the answer, even if he said it a minute ago
            out = drop_repeats(out, recent + said_now)
            out = drop_stale(out, recent, said_now)   # details already said (the cat x6)
            out, asked[0] = one_question(out, asked[0], allow_question(), bool(said_now))
            if out and not said_now and body and feat.on("inspiration") \
                    and state["behavior"] is None and not state["music"]:
                body.inhale()   # his first sentence goes to the voice: he takes a breath
            if out:
                said_now.append(out)
            return show_line(out)
        return f

    def remember_said(stats):
        if stats and stats["sentences"]:
            state["recent"].append(" ".join(stats["sentences"]))

    def light_note():
        """Tells Rocky when the image gets too dark, then when the light comes
        back (once per change, not every turn)."""
        b = camera.brightness() if camera else None
        if b is None or (b < args.dark_threshold) == state["dark"]:
            return ""
        state["dark"] = not state["dark"]
        print(f"[cam] {'it is dark' if state['dark'] else 'the light is back'} (brightness {b:.0f})")
        moment("lumiere", "il fait noir" if state["dark"] else "la lumiere revient")
        return DARK_NOTE if state["dark"] else LIGHT_BACK_NOTE

    def awake():
        return not gated or body.link.autonomous


    def watch_autonomy():
        """If control is taken back while Rocky talks, he stops at once. Gamepad
        lost on the robot side (no STOP possible anymore): the robot takes
        control back and lies down; Rocky goes quiet and says why."""
        was = awake()
        pad_lost, pad_lost_t = body.link.pad_lost, 0.0
        bt_ok = True
        describes = body.link.describes
        while True:
            if body.link.describes != describes:
                # X in autonomous mode: he describes what he sees (said by the main loop, see say_pending)
                describes = body.link.describes
                if awake() and not state["pending"]:
                    print("\n[describe] X: he describes what he sees")
                    moment("decrit", "bouton X : il decrit ce qu'il voit")
                    state["pending"] = ("react", None, DESCRIBE_PROMPT)
            if body.link.bt_ok != bt_ok:
                # Robot's Bluetooth chip (see robot/bt_watchdog.py): the JBL is silent, said through the PC
                bt_ok = body.link.bt_ok
                print(f"\n[rocky] {'robot Bluetooth back' if bt_ok else 'ROBOT BLUETOOTH CRASHED -- repairing'}")
                announce("bt_back" if bt_ok else "bt_lost", even_asleep=True, on_pc=True)
                if not bt_ok:
                    pad_lost_t = time.time()   # (the gamepad loss that follows: already said)
            if body.link.pad_lost != pad_lost and not bt_ok:
                pad_lost = body.link.pad_lost   # already announced by "bt_lost"
            if body.link.pad_lost != pad_lost:
                pad_lost, pad_lost_t = body.link.pad_lost, time.time()
                player.mute(True)
                print("\n[rocky] GAMEPAD LOST -- the robot takes control back and lies down; Rocky goes quiet.")
                announce("pad_lost", even_asleep=True, through_mute=True)
            now = awake()
            if was and not now and time.time() - pad_lost_t < 5.0:
                pass   # left autonomous mode because the gamepad was lost: already said (without cutting the announcement)
            elif was and not now and body.link.ws is None:
                # Connection to the robot lost (not the gamepad): he says so before going idle
                announce("robot_lost", even_asleep=True)
            elif was and not now:
                player.mute(True)
                print("\n[rocky] the gamepad took control back -- Rocky goes quiet.")
                moment("manette", "reprend la main, Rocky en veille")
            if was and not now:
                # Handed back right away: the main loop did not see the idle
                # spell and he stayed muted ("are you there?"). It still goes
                # through the wake-up (wait_until_awake), which unmutes him.
                state["slept"] = True
            was = now
            time.sleep(0.1)

    def express(name, seconds=3.0, prio=EXPR_EVENT):
        """Robot eye expression ("rocky" skin, see robot/rocky_face.py) for
        `seconds`, and the matching posture (MOOD_POSES). Arbitration, so
        reactions do not step on each other: a stronger expression in
        progress is not replaced (a startle by a heard word), and none
        changes before EXPR_MIN_S (no flicker from one expression to the
        next). False if refused."""
        if not feat.on("expressions"):
            return False
        now = time.time()
        cur = state.get("expr")
        if cur and now < cur[1] and cur[0] != name and (cur[2] > prio or (cur[2] == prio and now - cur[3] < EXPR_MIN_S)):
            return False
        state["expr"] = (name, now + seconds, prio, now)
        if body and feat.on("body_emotions") and state["behavior"] is None and not state["music"]:
            body.set_layer("mood", MOOD_POSES.get(name) or None, max(seconds, MOOD_MIN_S))
        return True

    def face_loop():
        """Rocky's state for the robot's eye (see robot/rocky_face.py): 15x/s
        while he talks (his voice level), otherwise on each change and every
        0.5s (with no news, the eye goes back to its own behavior)."""
        last, last_t = None, 0.0
        spoke = False   # he already started answering (a gap between two sentences is not thinking)
        blink, voiced_t, quiet_t, blink_t = 0, 0.0, None, 0.0
        while True:
            now = time.time()
            if state.pop("blink_now", False):
                blink += 1   # blink requested (end of a gag: he "wakes up")
            # Blink at the pauses of his voice (end of sentence), see BLINK_*
            lvl = getattr(player, "level", 0.0)
            if lvl > BLINK_VOICE:
                quiet_t = None
                voiced_t = voiced_t or now
            elif quiet_t is None:
                quiet_t = now   # (end of his reply included: a blink too)
            if (feat.on("sentence_blink") and quiet_t and now - quiet_t >= BLINK_PAUSE_S and voiced_t
                    and now - voiced_t >= BLINK_MIN_TALK_S and now - blink_t >= BLINK_EVERY_S):
                blink, blink_t, voiced_t = blink + 1, now, 0.0
            # see gaze_loop: what he looks at, for the eye
            look = state.get("look") if feat.on("eye_gaze") else None
            spoke = state["thinking"] and (spoke or player.busy())
            if feat.on("thinking_gaze"):
                # searching for words: eyes up, until his first word
                look = gaze.think(now, state["thinking"] and not spoke) or look
            m = state.get("motion")
            if feat.on("follow_motion") and look in ("ahead", None) and m and now - m[1] < MOTION_HOLD_S \
                    and awake():
                look = m[0]   # nobody in view: what moves (ball, cat, hand)
            # rounded to 1/20: a face jittering by a pixel sends nothing
            look = [round(v * 20) / 20 for v in look] if isinstance(look, tuple) else look
            expr = state["expr"][0] if state.get("expr") and now < state["expr"][1] else None
            b = state["behavior"]
            if expr is None and isinstance(b, moves.Search) and feat.on("expressions"):
                expr = "focused" if b.found else "searching"   # searching (sweeping gaze), then aiming
            beat = None
            if state["music"]:
                # dancing: equalizer eyes (DJ eyes), otherwise they smile...
                expr = expr or ("dj" if feat.on("dj_eyes") else "happy" if feat.on("expressions") else None)
                if state.get("beat") and (feat.on("eyes_dance") or feat.on("dj_eyes")):   # ... on the beat (phase at send time)
                    period, last_beat = state["beat"]
                    beat = [round(period, 3), round(((now - last_beat) / period) % 1.0, 3)]
            st = (face_state(), look, expr, bool(beat), blink)
            if st[0] == "speaking" or st != last or now - last_t > 0.5:
                try:
                    body.link.send("rocky_face", quiet=True, state=st[0],
                                   level=round(lvl, 2), look=look, expr=expr, beat=beat, blink=blink)
                    last, last_t = st, now
                except Exception:  # noqa: BLE001 -- WiFi down: the eye goes back to its own behavior
                    time.sleep(1.0)
            time.sleep(1 / 15)

    def gaze_loop():
        """What he looks at (see gaze.py): for the eye (state["look"], sent by
        face_loop), and his body: nose raised to see a standing human whole,
        body turned to you, torso leaning back if you get too close to the
        camera, body tilted like your head, turning around if you leave the
        frame, nods. Each can be disabled on its own (see features.py)."""
        while True:
            time.sleep(gaze_mod.EVERY_S)
            now, up = time.time(), awake()
            face = face_w = roll = turn = None
            frame = camera.latest() if (camera and facebook and up) else None
            if frame is not None:
                try:
                    found = facebook.detect(frame)
                except Exception:  # noqa: BLE001 -- no face rather than a dead thread
                    found = []
                if found:
                    state["face_t"] = now   # (see human_in_view)
                    box, eyes, nose = found[0]
                    face = gaze_mod.face_center(box, frame.shape[1], frame.shape[0])
                    face_w = box[2] / frame.shape[1]
                    roll = gaze_mod.eye_roll(*eyes)
                    turn = gaze_mod.head_turn(eyes, nose, box, frame.shape[1])
            if feat.on("shared_attention"):
                # Not during his own steps; small pose movements are fine
                side = gaze.attend(now, turn, up and state["behavior"] is None and not state["music"]
                                   and not (body and (body.stepping or body.pointing)))
                if side:
                    print(f"[gaze] you look to the {'right' if side > 0 else 'left'} -- he looks with you")
                    moment("regard", "attention partagee")
            state["look"] = gaze.look(now, up, face)
            if not (body and up) or body.link.dry_run:
                continue
            body.expire(now)   # posture layers whose time is up (emotion, inspection)
            free = state["behavior"] is None and not state["music"] and not body.busy()
            # Each reaction sets its own posture layer; the body combines them
            # by priority (see rocky_body.LAYER_ORDER): they do not overwrite each other.
            looked, moved = {}, False
            if feat.on("nose_up"):
                want = gaze.tilt(now, body.layer("gaze").get("tilt", 0.0), face, free)
                if want is not None:
                    print(f"[gaze] {'nose up: a standing human' if want else 'nose level'}")
                    moment("deplacement", "leve le nez (humain debout)" if want else "nez a plat")
                    looked["tilt"] = want
            if feat.on("body_follows"):
                want = gaze.yaw(now, body.yaw, face, free and "tilt" not in looked)
                if want is not None:
                    looked["yaw"] = want   # the body follows you, feet fixed
            if looked:
                body.set_layer("gaze", looked, merge=True)
                moved = True
            if feat.on("personal_space"):
                want = gaze.space(now, body.layer("space").get("back", 0.0), face_w, free)
                if want is not None:
                    print(f"[gaze] {'too close: he leans his torso back' if want else 'he straightens up'}")
                    if want:
                        moment("deplacement", "tu es trop pres : il recule le buste")
                        express("surprised", 2.0, EXPR_STRONG)
                    body.set_layer("space", {"back": want} if want else None)
                    moved = True
            if feat.on("imitation"):
                want = gaze.mirror(now, body.roll * LEAN_ROLL_DEG, roll, free)
                if want is not None:
                    if want:
                        print(f"[gaze] you tilt your head: he tilts too ({want:+.0f} deg)")
                    body.set_layer("mirror", {"roll": want / LEAN_ROLL_DEG} if want else None)
                    moved = True
            if moved:
                continue
            # Out of frame: during his own steps, he is the one moving, not you
            side = gaze.gone(now, face, state["behavior"] is None and not state["music"] and not body.stepping
                             and not state["pending"]) if feat.on("follow_offscreen") else None
            if side:
                print(f"[gaze] you left the frame to the {side} -- he turns to find you")
                moment("deplacement", f"te suit hors du champ ({side})")
                start_behavior("look_at_me", direction=side)
            elif free and feat.on("nods") and not player.busy() \
                    and gaze.nod(now, vc.SPEECH["active"], vc.SPEECH["t_start"], vc.SPEECH["t_voice"]):
                body.move("listen_nod", None)   # you pause: a small nod "yes"

    def startle_watch():
        """Sudden bang (door slamming, object falling, see startle.py): he
        jumps and says what he thinks of it. Not while he talks (his own
        voice), moves (the noise of his legs), dances, or while you talk; at
        most once per STARTLE_EVERY_S."""
        import rhythm as rhythm_mod
        import startle as startle_mod
        from rocky_body import EMOTES
        last = 0.0
        while True:
            time.sleep(0.1)
            now = time.time()
            if now - last < STARTLE_EVERY_S or not ears_free(now) or vc.SPEECH["active"]:
                continue
            audio = vc.recent_audio(2.5)
            if audio is None or not startle_mod.is_startle(audio, vc.MIC_RATE, args.startle_db):
                continue
            if feat.on("rhythm"):
                # A clap followed by others: you are tapping a rhythm, not a sudden noise
                time.sleep(rhythm_mod.CONFIRM_S)
                after = vc.recent_audio(1.5)
                if after is not None and rhythm_mod.more_taps(after, vc.MIC_RATE):
                    last = now   # (no startle for this rhythm)
                    continue
                if not ears_free(time.time()):
                    continue
            last = now
            print("[startle] sudden noise -- he jumps")
            moment("sursaut", "bruit soudain")
            express("surprised", 2.5, EXPR_STRONG)
            body.move("emote", EMOTES["alarmed"])
            state["pending"] = ("react", None, STARTLE_PROMPT)

    def ears_free(now):
        """What the mic hears comes from you or the room, not from him: he is
        not talking, not moving (noise of his legs, his taps), and none of
        that for ECHO_S. And he is not busy elsewhere."""
        return not (not awake() or state["music"] or state["pending"] or state["talking"] or state["thinking"]
                    or state["behavior"] is not None or body.busy() or now < body.idle_since + ECHO_S
                    or player.busy() or now < getattr(player, "t_last_audio", 0.0) + ECHO_S)

    def rhythm_watch():
        """You tap a rhythm (hands, table, see rhythm.py): he repeats it by
        stomping his foot, once it is over. Same ears as the startle."""
        import rhythm as rhythm_mod
        done_until = 0.0   # end of the last rhythm already repeated (it stays in the mic buffer a few seconds)
        while True:
            time.sleep(0.2)
            now = time.time()
            if now < done_until or not ears_free(now):
                continue
            audio = vc.recent_audio(RHYTHM_LISTEN_S)
            gaps = rhythm_mod.pattern(audio, vc.MIC_RATE) if audio is not None else None
            if not gaps:
                continue
            done_until = now + rhythm_mod.END_S + 0.5
            state["rhythm_t"] = now
            print(f"[rhythm] you tapped {len(gaps) + 1} beats -- he repeats it")
            moment("rythme", f"{len(gaps) + 1} coups, il le repete")
            body.move("rhythm", gaps)
            express("happy", 3.0)

    def wait_until_awake():
        print("[rocky] idle -- hold L1 + B on the gamepad to hand him control")
        while not awake():
            time.sleep(0.2)
        player.mute(False)
        if body:
            body.forget_pose()   # the robot reset everything when leaving autonomous mode
            body.link.send("rocky_breathe", quiet=True, on=feat.on("breathing"))
        state["last_user"] = time.time()   # time spent idle does not count as "ignored"
        express("tender", 3.0)   # happy to see you again
        print("[rocky] autonomous mode -- Rocky wakes up")
        moment("reveil", "mode autonome (L1 + B)")

    def wants_to_talk():
        if session.ended():
            print(f"[session] ended ({args.session_timeout:.0f}s without speech) -- say \"Rocky\" to reopen it")
        if not awake():
            state["reason"] = "sleep"
            return True
        if state["pending"]:
            state["reason"] = "pending"
            return True
        t = due_timer() if state["timers"] else None
        if t:
            # The timer rings (even if he is waiting for you), then insists once
            t["fired"] += 1
            prompt = (TIMER_PROMPT if t["fired"] == 1 else TIMER_NAG_PROMPT).format(
                ago=moves.say_duration(time.time() - t["set"]), what=t["what"])
            if t["fired"] >= 2:
                state["timers"].remove(t)
            else:
                t["due"] = time.time() + TIMER_NAG_S
            print(f"[timer] ringing: {t['what']}" + (" (reminder)" if t["fired"] >= 2 else ""))
            moment("minuteur", f"sonne : {t['what']}")
            express("surprised", 2.0, EXPR_STRONG)
            state["pending"] = ("react", None, prompt)
            state["reason"] = "pending"
            return True
        w = state["waiting"]
        if w and time.time() - w["since"] > WAIT_MAX_S:
            end_wait("trop long")
        elif w:
            # He is waiting (see start_wait): no comment, no impatience, no idle.
            # You leave the frame and come back: he welcomes you.
            session.touch()
            if time.time() - state.get("face_t", 0.0) > WAIT_GONE_S:
                w["gone"] = True
            elif w["gone"]:
                state["reason"] = "back"
                return True
            return False
        if state["behavior"] or state["music"]:
            return False   # moving or dancing: no spontaneous comment, no scan
        if args.no_initiative or camera is None:
            return False
        now = time.time()
        idle = now - state["last_activity"]
        ignored = now - state["last_user"]   # since the last time YOU talked to him
        # Escalation when ignored: impatience, then searching
        # (never right after he talked: idle > 8 s).
        if args.bored_after > 0 and idle > 8 and ignored > args.bored_after \
                and now - state["last_bored"] > args.bored_after:
            state["reason"] = "bored"
            return True
        if body and args.self_look_after > 0 and idle > 8 and ignored > args.self_look_after \
                and now - state["last_self_look"] > 2 * args.self_look_after:
            state["reason"] = "look"
            return True
        f = 1.0 if session.is_open() else args.standby_factor
        if feat.on("comments") and idle > args.idle * f and scene.change() > args.scene_threshold * f:
            state["reason"] = "scene"
            return True
        if body and args.scan_every > 0 and idle > args.scan_every:
            state["reason"] = "scan"
            return True
        return False

    def remember(value):
        if mem and mem.add(value):
            print(f"[memory] + {value.strip()}")
            moment("souvenir", value.strip())
        if facebook:
            # "[remember: The child is named Zoe]" with a single unknown face in the image
            learned = facebook.learn_from_memory(value, state.get("faces_seen") or [])
            if learned:
                print(f"[faces] he remembers the face of {learned}")
                moment("visage", f"retient le visage de {learned}")

    def on_tag(name, value):
        if name == "remember":
            if state.get("stored") and state.get("reply_to"):
                return None   # already written, in your words (his version can add invented details)
            return remember(value)
        if name == "coin":
            return coin(value)
        if name == "move":
            if value.strip().lower() == "wait":
                if not moves.wait_plausible(state.get("reply_to")):
                    print(f"[wait] [move: wait] ignored: \"{state.get('reply_to')}\" is not a request to wait")
                    return
                return start_wait()
            kind = {"hide_and_seek": "hide_seek"}.get(value.strip().lower(), value.strip().lower())
            if kind == "cancel" and state["timers"]:
                return set_timer("cancel")   # [move: cancel] for "forget the reminder" (bench: 1/3)
            if body and kind in ("explore", "come", "follow", "look_around", "look_at_me", "search", "go_to",
                                 "hide_seek", "stop", *moves.SMALL_MOVES):
                state["move_request"] = kind
            return
        if name == "timer":
            if value.strip().lower().startswith(("cancel", "stop")) or moves.timer_plausible(state.get("reply_to")):
                return set_timer(value)
            print(f"[timer] [timer: {value.strip()}] ignored: you did not mention a reminder")
            return
        if name == "photo":
            if getattr(state["behavior"], "then_photo", False):
                return   # "find the cat and take a photo of it": the photo waits until he found it
            if feat.on("photo") and camera is not None and moves.photo_plausible(state.get("reply_to")):
                state["photo"] = True   # taken after his reply (see take_photo)
            return
        if name == "face":
            # "Make your bored face": the requested expression, and the matching posture
            face = FACE_ALIASES.get(value.strip().lower(), value.strip().lower())
            if feat.on("face_on_request") and face in FACE_ASK_NAMES:
                print(f"[expression] requested: {face}")
                moment("expression", f"demandee : {face}")
                express(face, FACE_ASK_S.get(face, FACE_ASK_DEFAULT_S), EXPR_STRONG)
            return
        if name == "voice":
            if not moves.voice_plausible(state.get("reply_to")):
                print(f"[voice] [voice: {value.strip()}] ignored: you did not mention his voice")
                return
            return tune_voice(value.strip().lower())
        if name == "look_at":
            if not moves.name_in_words(value.strip(), state.get("reply_to")):
                print(f"[gaze] [look_at: {value.strip()}] ignored: you did not say that name")
                return
            return look_at_person(value.strip())
        if name == "gesture":
            if value.strip().lower() in GESTURES:
                state["gesture"] = value.strip().lower()
            return
        if name == "look" and state["defer_look"]:
            # You show him where to look: your finger decides (handle_gesture),
            # his [look] is only used if no finger is seen.
            state["llm_look"] = value.strip().lower()
            return
        if name == "emote" and value.strip().lower() in AGGRESSIVE_EMOTES and human_in_view():
            # Aggressive posture facing someone (he once did "tough" when a guest
            # walked in): refused. The startle at a noise (a reflex) is still allowed.
            print(f"[body] emote {value.strip()} refused: a human is in view")
            return
        if body and body.handle_tag(name, value):
            moment({"point": "designe", "emote": "emote", "look": "regarde"}.get(name, name), value.strip())
            if name == "point":
                state["pointing"] = True
                talked(value)
            elif name == "look":
                state["looked"] = True
            elif name == "emote":
                state["emoted"] = value.strip().lower()   # a gesture already done: no second one (see handle_gesture)

    def start_wait():
        """[move: wait]: you ask him to wait ("wait, I'll go get something",
        "don't move, I'll be back"): he stays quiet until you return (see
        wants_to_talk). The LLM understands the request, whatever your words;
        here is only what "waiting" means for the body."""
        if not feat.on("wait"):
            return
        if state["behavior"] and body:
            stop_behavior("il attend")
        state["waiting"] = {"since": time.time(), "gone": False}
        print("[wait] he is waiting for you")
        moment("attente", "il t'attend")

    def set_timer(value):
        """[timer: 10 min, take the cake out] / [timer: cancel] (see moves.parse_timer)."""
        if not feat.on("timer"):
            return
        parsed = moves.parse_timer(value)
        if parsed is None:
            print(f"[timer] unreadable: {value}")
            return
        if parsed[0] == "cancel":
            print(f"[timer] {len(state['timers'])} cancelled")
            moment("minuteur", "annule")
            state["timers"].clear()
            return
        seconds, what = parsed
        now = time.time()
        state["timers"].append({"due": now + seconds, "what": what, "set": now, "fired": 0})
        print(f"[timer] in {moves.say_duration(seconds)}: {what}")
        moment("minuteur", f"dans {moves.say_duration(seconds)} : {what}")

    def due_timer():
        """A timer ringing now (the first one), or None."""
        now = time.time()
        return next((t for t in state["timers"] if t["due"] <= now), None)

    def timers_note():
        waiting = [t for t in state["timers"] if not t["fired"]]
        if not waiting:
            return ""
        return TIMERS_NOTE.format(timers="; ".join(
            f"\"{t['what']}\" rings in {moves.say_duration(t['due'] - time.time())}" for t in waiting))

    def tune_voice(step):
        """[voice: louder|softer|faster|slower|normal]: volume (player.gain) and speed (XTTS speed)."""
        if not feat.on("adjustable_voice"):
            return
        if step == "normal":
            player.gain, settings["speed"] = 1.0, base_speed
        elif step in moves.VOICE_STEPS:
            what, factor = moves.VOICE_STEPS[step]
            lo, hi = moves.VOICE_BOUNDS[what]
            if what == "gain":
                player.gain = min(hi, max(lo, player.gain * factor))
            else:
                settings["speed"] = min(hi * base_speed, max(lo * base_speed, settings["speed"] * factor))
        else:
            return
        args.speed = settings["speed"]   # (splitting of synthesis pieces, see vc.max_piece_seconds)
        print(f"[voice] {step}: volume x{player.gain:.2f}, speed {settings['speed']:.2f}")
        moment("voix", f"{step} (volume x{player.gain:.2f}, debit {settings['speed']:.2f})")

    def look_at_person(name):
        """[look_at: Alice]: he turns to her (known face), then talks to her."""
        if not (feat.on("look_at_someone") and body and facebook and camera) or not name:
            return
        if friend_name and name.lower() == friend_name.lower():
            state["move_request"] = "look_at_me"
            return
        known = next((n for n in facebook.people if n.lower() == name.lower()), None)
        if known is None:
            # No "introduce her to me" on top of his reply: it is often the
            # introduction itself ("her name is Zoe", seen on the bench)
            print(f"[gaze] {name}: unknown face -- he does not turn")
            return
        cur = state["behavior"]
        if isinstance(cur, moves.LookAtMe) and getattr(cur, "target", None) == known:
            return   # already started by your words, then requested again by the LLM
        if cur:
            stop_behavior("regarde quelqu'un")
        b = moves.LookAtMe(direction="left")
        b.target = known
        state["behavior"] = b
        print(f"[look_at] debut : {known}")
        moment("deplacement", f"debut look_at ({known})")
        threading.Thread(target=look_at_me_loop, args=(b,), daemon=True).start()

    def take_photo():
        """[photo: now]: three, two, one, click, his camera image saved in
        PHOTO_DIR (after his reply, "Smile!")."""
        player.wait_until_idle()
        express("focused", 4.0, EXPR_STRONG)
        # One number every PHOTO_STEP_S, by the clock (waiting for the end of
        # each number + the mic guard made ~2.7s per number)
        t = time.time()
        for key in ("n3", "n2", "n1"):
            t += max(PHOTO_STEP_S, say_line(key) + PHOTO_GAP_S)
            time.sleep(max(0.0, t - time.time()))
        if capture_photo():
            player.wait_until_idle()
            say_line("click")

    def snap_photo(label):
        """Click with no countdown ("find the cat and take a photo of it");
        the photo path, or None."""
        express("focused", 1.5, EXPR_STRONG)
        time.sleep(0.6)   # the sharp image after stopping (see FRESH_LAG_S)
        return capture_photo(label)

    def capture_photo(label=None):
        """Shutter sound, eye flash, camera image saved in PHOTO_DIR (name
        with what is photographed). The path, or None."""
        frame = fresh_frame(time.time() - FRESH_LAG_S) if camera else None
        if frame is None:
            print("[photo] no image")
            return None
        play_line(SHUTTER, "")
        express("amazed", 1.5, EXPR_STRONG)   # the flash: big sparkling eyes
        import cv2
        import re
        os.makedirs(PHOTO_DIR, exist_ok=True)
        tail = ("_" + re.sub(r"[^a-z0-9]+", "-", label.lower()).strip("-")[:30]) if label else ""
        path = os.path.join(PHOTO_DIR, f"rocky_{time.strftime('%Y%m%d-%H%M%S')}{tail}.jpg")
        cv2.imwrite(path, frame, [cv2.IMWRITE_JPEG_QUALITY, 95])
        print(f"[photo] {path}")
        moment("photo", os.path.basename(path))
        return path

    def hide_seek_loop(b):
        """Hide and seek: he waits for the end of his reply ("I'm counting!"),
        counts to ten with eyes closed and head down, then looks for you
        (search_loop with moves.HideSeek)."""
        try:
            time.sleep(0.3)
            while state["thinking"] or state["talking"] or player.busy():
                if state["behavior"] is not b:
                    return
                time.sleep(0.1)
            counting_s = moves.HIDE_SEEK_COUNT * COUNT_STEP_S + 2.0
            express("closed", counting_s, EXPR_STRONG)
            if body:   # (express does not move the body during a behavior)
                body.set_layer("mood", MOOD_POSES["closed"], counting_s)
            for i in range(1, moves.HIDE_SEEK_COUNT + 1):
                if state["behavior"] is not b:
                    return
                t = time.time()
                say_line(f"n{i}")
                time.sleep(max(0.0, COUNT_STEP_S - (time.time() - t)))
            player.wait_until_idle()
            if state["behavior"] is not b:
                return
            state["expr"] = None   # he opens his eyes
            if body:
                body.set_layer("mood", None)
            say_line("ready")
            player.wait_until_idle()
            moment("cache-cache", "il a compte, il cherche")
        except Exception as e:  # noqa: BLE001
            print(f"[{b.name}] error: {e}")
            if state["behavior"] is b:
                stop_behavior("erreur")
            return
        search_loop(b)

    def hold_face(name, seconds):
        """Gag eyes, forced (nothing replaces them before `seconds`, see EXPR_GAG)."""
        now = time.time()
        state["expr"] = (name, now + seconds, EXPR_GAG, now) if name else None


    def end_wait(why):
        """End of the wait; returns its duration (s)."""
        w, state["waiting"] = state["waiting"], None
        if w is None:
            return None
        waited = time.time() - w["since"]
        state["last_activity"] = state["last_user"] = time.time()   # the wait does not count as "ignored"
        print(f"[wait] end ({why}, {waited:.0f} s)")
        moment("attente", f"fin ({why}, {waited:.0f} s)")
        return waited

    def wtf_allowed():
        """An off-beat description allowed now (see WTF_NOTE): rare on purpose."""
        return feat.on("alien_descriptions") and state["since_wtf"] >= WTF_EVERY

    def wtf_note():
        """The instruction, and the counter restarts at zero: gemma4 forgets
        the [coin: ...] tag half the time, so it cannot do the pacing alone."""
        state["wtf_sent"] = True
        return WTF_NOTE.format(examples=WTF_EXAMPLES["fr" if args.language == "fr" else "en"])

    def coin(value):
        """[coin: thing = his name for it]: his off-beat description, logged
        at the end of the reply (coin_done). Without "= name" (gemma4 forgets
        it half the time), the name is his first sentence, as the instruction
        asks."""
        state["coined"] = True   # even malformed, it counts: not two in a row
        got = parse_coin(value)
        state["coin_pending"] = got or (value.strip(" \"'"), None)

    def coin_done(sentences):
        """End of the reply: the off-beat description is marked for editing,
        and kept as a memory so he calls it the same when the thing comes
        back. Instruction sent but no tag in return: marked anyway (a missed
        gem costs more in editing than one marker too many)."""
        earth, alien = state.pop("coin_pending", None) or (None, None)
        if not sentences:
            return
        if not earth:
            if state.get("wtf_sent") and looks_like_wtf(sentences):
                moment("wtf", f"{' '.join(sentences)[:90]} (sans balise)")
            return
        alien = alien or sentences[0].strip(" .!")
        talked(earth)
        print(f"[wtf] {earth} = \"{alien}\"")
        moment("wtf", f"{alien} ({earth})")
        if mem and mem.add(f"Rocky calls {earth} \"{alien}\""):   # (not remember: nothing to do with a face)
            print(f"[memory] + Rocky calls {earth} \"{alien}\"")

    def talked(thing):
        """He talked about it (pointed, commented): no spontaneous comment on it before TALKED_FORGET_S."""
        thing = (thing or "").strip().lower()
        if thing and thing not in ("ce que tu montres",):
            state["talked"].append((time.time(), thing))

    def idle_subject():
        """What to comment on by himself (see rocky_moves.SUBJECT_PROMPT): the
        subject, None if nothing new (he stays quiet), "" if unknown (the
        comment goes ahead without one). The image is the reply's (prefill)."""
        frame = camera.latest()
        if frame is None:
            return ""
        img = camera.jpeg_b64(frame)
        prefill["snap"] = (time.time(), frame, img)
        done = [t for ts, t in state["talked"] if time.time() - ts < TALKED_FORGET_S]
        try:
            thing = moves.parse_subject(vision(moves.subject_prompt(done), [img], tokens=12))
        except Exception as e:  # noqa: BLE001 -- a comment with no forced subject rather than nothing
            print(f"[initiative] subject: question failed ({e})")
            return ""
        if thing and moves.already_talked(thing, done):
            print(f"[initiative] subject {thing}: already said")
            return None
        if thing:
            print(f"[initiative] subject: {thing} (already: {', '.join(done) or 'nothing'})")
            talked(thing)
        return thing

    def human_in_view():
        """A face in his reply's image, or seen by the gaze shortly before."""
        return bool(state.get("faces_seen")) or time.time() - state.get("face_t", 0.0) < HUMAN_RECENT_S

    def locate(thing, img=None):
        """Where is `thing` ([point: the red box]) in his reply's image, the
        one he talks about (or in `img`)? (x, y) between 0 and 1, or None.
        Separate question to the vision module (rocky_moves.LOCATE_PROMPT),
        ~0.3s while he is already talking."""
        box = locate_box(thing, img)
        return ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2) if box else None

    def vision(prompt, images, tokens=30):
        """Question to the neutral vision module (rocky_moves.VISION_SYSTEM)."""
        import llm
        msgs = [{"role": "system", "content": moves.VISION_SYSTEM},
                {"role": "user", "content": prompt, **({"images": images} if images else {})}]
        return llm.chat(args.model, msgs, {**options, "temperature": 0.0, "num_predict": tokens}, extra, timeout=20)

    def locate_box(thing, img=None):
        """Like locate(), but the box (x0, y0, x1, y1) between 0 and 1. A thing
        you showed him (objects.py): if not found alone, he searches with its
        photo; and every candidate is compared to the photo (another thing of
        the same color is not it)."""
        img = img or state.get("reply_image") or (camera.jpeg_b64() if camera else None)
        if not img:
            return None
        ref = objbook.reference(thing) if objbook else None
        try:
            out = vision(moves.locate_prompt(thing), [img])
            box = moves.parse_box_full(out)
            if ref and box is None:
                out = vision(moves.LOCATE_REF_PROMPT.format(thing=thing), [img, ref])
                box = moves.parse_box_full(out)
            if ref and box:
                cand = objects_mod.crop(objects_mod.decode(img), box)
                if "YES" not in vision(moves.SAME_PROMPT.format(thing=thing), [cand, ref], tokens=5).upper():
                    print(f"[objects] '{thing}': not the one in the photo -- ignored")
                    box = None
        except Exception as e:  # noqa: BLE001 -- no gesture rather than a broken reply
            print(f"[body] locating '{thing}' failed ({e})")
            return None
        pos = ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2) if box else None
        print(f"[body] '{thing}'{' (photo)' if ref else ''} -> {out.strip()[:40]!r}"
              + (f" (x {pos[0]:.2f}, y {pos[1]:.2f})" if pos else ""))
        if pos:
            gaze.show(*pos, time.time())   # the eye looks at it
        return box

    def teach(text, frame):
        """"This is my water bottle" (see objects.py): which object you show,
        where it is in the image of that moment, and he keeps its photo.
        After his reply (one LLM call at a time), ~0.5s."""
        import re
        plain = re.sub(r"\s*\([^)]*\)", "", text).strip()
        try:
            name = moves.parse_object(vision(moves.OBJECT_NAME_PROMPT.format(text=plain), None, tokens=20))
            if not name:
                return
            # (held in hand, it counts: no exclusion of worn items here)
            box = moves.parse_box_full(vision(moves.LOCATE_PROMPT.format(thing=name, not_worn=""),
                                              [camera.jpeg_b64(frame)]))
        except Exception as e:  # noqa: BLE001
            print(f"[objects] could not remember the object ({e})")
            return
        if not box:
            print(f"[objects] '{name}' not found in the image -- no photo")
            return
        objbook.add(name, objects_mod.crop(frame, box))
        print(f"[objects] he keeps the photo of '{name}'")
        moment("objet", f"retient la photo de {name}")

    def locate_asked(text):
        """You ask him to point: where is the thing, from your words, in the
        current image? (x, y) between 0 and 1; False if the vision module
        does not see it (NONE); None with no image or on error. ~0.3-0.5s,
        BEFORE his reply (see rocky_moves.LOCATE_ASK_PROMPT)."""
        frame = camera.latest() if camera else None
        img = camera.jpeg_b64(frame) if frame is not None else None
        if not img:
            return None
        import llm
        msgs = [{"role": "system", "content": moves.VISION_SYSTEM},
                {"role": "user", "content": moves.LOCATE_ASK_PROMPT.format(
                    text=text, friend=f" (named {friend_name})" if friend_name else ""), "images": [img]}]
        try:
            out = llm.chat(args.model, msgs, {**options, "temperature": 0.0, "num_predict": 30}, extra, timeout=20)
        except Exception as e:  # noqa: BLE001
            print(f"[body] locating failed ({e})")
            return None
        pos = moves.parse_box(out)
        print(f"[body] what you show -> {out.strip()[:40]!r}" + (f" (x {pos[0]:.2f}, y {pos[1]:.2f})" if pos else ""))
        if pos:
            moment("designe", "ce que tu montres")
            gaze.show(*pos, time.time())
        elif "NONE" in out.upper():
            return False
        return pos

    def look_at_me_loop(b):
        """"Look at me": searches for a face in small steps (in the b.dir
        direction), then centers on it; stops after a full turn.
        b.target ("look at Alice", see look_at_person): only that (recognized)
        face, and he talks to that person afterwards."""
        target = getattr(b, "target", None)
        centered = False
        try:
            for _ in range(b.MAX_STEPS):
                # Robot stopped and image taken after the stop: with "look at me"
                # said during a look-around, the blurry face was not detected and
                # he did a full turn while you were in the frame.
                body.wait_idle()
                if state["behavior"] is not b:
                    return
                frame = fresh_frame(time.time())
                if frame is None:
                    found = []
                elif target:
                    found = [s[2] for s in facebook.scan(frame) if s[0] and s[0].lower() == target.lower()]
                else:
                    found = [box for box, _ in facebook.faces(frame)]
                if found:
                    fx, _, fw, _ = found[0]
                    off = ((fx + fw / 2) / frame.shape[1] - 0.5) * CAMERA_HFOV_DEG
                    if abs(off) < 8:
                        print(f"[{b.name}] {target or 'face'} centered")
                        centered = True
                        break
                    turn_by(off)
                    time.sleep(0.5)
                    continue
                body.move("turn", (b.dir, b.SEARCH_TURN_S))
                body.wait_idle()
            else:
                print(f"[{b.name}] {target or 'nobody'} not found")
        finally:
            if state["behavior"] is b:
                state["behavior"] = None
                moment("deplacement", f"fin {b.name}" + (f" ({target}, {'trouve' if centered else 'pas vu'})"
                                                         if target else ""))
                if target:
                    state["pending"] = ("end", None, (LOOK_AT_FOUND_PROMPT if centered else LOOK_AT_LOST_PROMPT)
                                        .format(name=target))

    def search_target(text):
        """What you ask him to search for, in a few English words ("the red
        box"), from your words and the last exchanges ("look for it").
        Separate text question to the vision module, ~0.3s; None if unknown."""
        import re
        import llm
        recent = [m for m in messages[1:] if m["role"] in ("user", "assistant")][-4:]
        # Without the internal notes in parentheses (image notes, faces...)
        plain = [re.sub(r"\s*\([^)]*\)", "", m.get("content", "")).strip() for m in recent]
        convo = "\n".join(f"{'Person' if m['role'] == 'user' else 'Robot'}: {p}"
                          for m, p in zip(recent, plain) if p)
        msgs = [{"role": "system", "content": moves.VISION_SYSTEM},
                {"role": "user", "content": moves.SEARCH_TARGET_PROMPT.format(
                    convo=convo or "(none)", text=text, known=", ".join(objbook.names()) if objbook and objbook.names()
                    else "none")}]
        try:
            out = llm.chat(args.model, msgs, {**options, "temperature": 0.0, "num_predict": 20}, extra, timeout=20)
        except Exception as e:  # noqa: BLE001
            print(f"[search] could not tell what to search for ({e})")
            return None
        return moves.parse_find(out)

    def fresh_frame(after_t, timeout=4.0):
        """Image received at least FRESH_LAG_S after after_t (end of a move):
        the robot's stream lags, and the image from before (or during) the
        turn made him judge the wrong, blurry view. None if nothing fresh."""
        until = time.time() + timeout
        while camera.t_frame < after_t + FRESH_LAG_S and time.time() < until:
            time.sleep(0.05)
        return camera.latest()

    def fresh_view(after_t, timeout=4.0):
        """JPEG of fresh_frame(), or None."""
        frame = fresh_frame(after_t, timeout)
        return camera.jpeg_b64(frame) if frame is not None else None

    def search_loop(b):
        """"Look for the red box" (see rocky_moves.Search): at each step, is
        the thing in the image? Yes: he turns to it, points at it, and says he
        found it (state["pending"] "end")."""
        log_dir = None
        if not args.no_move_log:
            log_dir = os.path.join(MOVE_LOG_DIR, f"{time.strftime('%Y%m%d-%H%M%S')}_{b.name}")
            os.makedirs(log_dir, exist_ok=True)
        try:
            for action in b.start():
                body.move(*action)
            while state["behavior"] is b:
                body.wait_idle()
                # Like behavior_loop: one LLM call at a time, no question during his reply
                if state["llm_busy"] or state["thinking"] or vc.SPEECH["active"] or state["pending"]:
                    time.sleep(0.1)
                    continue
                if body.link.halted_since(state["halt_seq"]):
                    return stop_behavior("STOP manette")
                img = fresh_view(time.time())
                if img is None:
                    return stop_behavior("pas d'image fraiche (flux camera coupe ?)")
                t0 = time.time()
                pos = locate(b.thing, img)
                if state["behavior"] is not b:
                    return
                actions = b.decide(pos)
                print(f"[{b.name}] {b.thing}: {'seen' if pos else 'not seen'} -> {actions or 'end'}")
                hud["decision"], hud["decision_t"] = (f"searching {b.thing}: {'FOUND' if pos else 'not seen'}",
                                                      time.time())
                if log_dir:
                    log_step(log_dir, img, moves.locate_prompt(b.thing), {"found": bool(pos)},
                             str(pos), actions, time.time() - t0)
                for action in actions:
                    body.move(*action)
                if not b.done:
                    continue
                if b.found:
                    # Turns to it (aiming is most accurate at the center), then
                    # locates it again on a fresh image: not seen again, it was
                    # not the thing (it was his own leg once), the search goes on.
                    x, y = b.found
                    off = (x - 0.5) * CAMERA_HFOV_DEG
                    turned = abs(off) > SEARCH_CENTER_DEG
                    if turned:
                        turn_by(off)
                        body.wait_idle()
                    img = fresh_view(time.time())
                    again = locate(b.thing, img) if img else None
                    if state["behavior"] is not b:
                        return
                    # Seen again at the same spot in the image although he turned:
                    # it turns with him, so it is his own leg, not the thing.
                    stuck = bool(again and turned and abs(again[0] - x) < moves.SELF_SPOT)
                    if not again or stuck:
                        print(f"[{b.name}] {b.thing} " + ("still at the same spot after turning: it is "
                                                          "himself" if stuck else "not seen in the next image")
                              + " -- the search goes on")
                        for action in b.unconfirmed(stuck=stuck):
                            body.move(*action)
                        if not b.done:
                            continue
                    else:
                        x, y = again
                    if b.found and isinstance(b, moves.GoTo):
                        # "Go to the water bottle": found, he walks to it
                        if not approach_loop(b, log_dir):
                            return
                        box = b.last_box if b.arrived else None
                        x, y = ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2) if box else (None, None)
                    if b.found and x is not None and getattr(b, "then_photo", False):
                        # "Find the cat and take a photo of it": facing it, click
                        # (no raised leg: it would be in the photo)
                        body.wait_idle()
                        snap_photo(b.thing)
                        b.end_prompt = moves.SEARCH_PHOTO_PROMPT.format(thing=b.thing)
                        express("happy", 4.0)
                    elif b.found and x is not None:   # (not seen again at the last step: turn over, not found)
                        if feat.on("pride"):
                            body.move("wiggle", None)   # small victory wiggle, then he points at it
                        body.ask_point()
                        body.point_at(x, y, b.thing)
                        moment("designe", f"{b.thing} (trouve)")
                        express("happy", 5.0)
                state["behavior"] = None
                success = b.arrived if isinstance(b, moves.GoTo) else bool(b.found)
                if not success and feat.on("pride"):
                    express("sad", 4.0)   # disappointed: sad eyes, and the body slumps (body_emotions)
                result = ("arrive" if b.arrived else "perdue en route") if isinstance(b, moves.GoTo) else \
                    ("trouve" if b.found else "pas trouve")
                print(f"[{b.name}] fin ({result})")
                moment("deplacement", f"fin {b.name} ({result})")
                state["pending"] = ("end", b, b.end_prompt)
        except Exception as e:  # noqa: BLE001 -- a behavior problem must not kill Rocky
            print(f"[{b.name}] error: {e}")
            if state["behavior"] is b:
                stop_behavior("erreur")

    def approach_loop(b, log_dir):
        """"Go to the water bottle", once found (see rocky_moves.GoTo.approach):
        at each step, where is it on a fresh image? Re-centers, moves forward,
        until very close. False if the behavior was stopped."""
        b.done, b.end_prompt = False, None
        while not b.done:
            if state["behavior"] is not b:
                return False
            if body.link.halted_since(state["halt_seq"]):
                stop_behavior("STOP manette")
                return False
            body.wait_idle()
            img = fresh_view(time.time())
            t0 = time.time()
            box = locate_box(b.thing, img) if img else None
            if state["behavior"] is not b:
                return False
            actions = b.approach(box, body.link.obstacle)
            print(f"[{b.name}] {b.thing}: " + (f"box x {box[0]:.2f}-{box[2]:.2f}, bottom {box[3]:.2f}" if box
                                                else "not seen") + f" -> {actions or ('arrived' if b.arrived else 'end')}")
            hud["decision"], hud["decision_t"] = f"going to {b.thing}: {actions or 'end'}", time.time()
            if log_dir and img:
                log_step(log_dir, img, moves.locate_prompt(b.thing), {"box": box},
                         str(box), actions, time.time() - t0)
            for action, value in actions:
                if action == "turn_by":
                    turn_by(value)
                else:
                    body.move(action, value)
        return True

    def finger_side():
        """Is your finger pointing to one side? Separate question to the neutral
        vision module (rocky_moves.FINGER_PROMPT), on the current image. Asked
        BEFORE his reply when you ask him to look somewhere: he turns the
        right way while answering (he often went the wrong way). left/right,
        or None."""
        frame = camera.latest() if camera else None
        img = camera.jpeg_b64(frame) if frame is not None else None
        if not img:
            return None
        tags = {}

        def collect(name, value):
            tags[name] = value.strip().lower()

        msgs = [{"role": "system", "content": moves.VISION_SYSTEM},
                {"role": "user", "content": moves.FINGER_PROMPT, "images": [img]}]
        for _ in vc.stream_sentences(args.model, msgs, 1, 40, min_chars=0, extra=extra,
                                     options={**options, "temperature": 0.3, "num_predict": 20}, on_tag=collect):
            pass
        side = moves.finger_side(tags)
        if side:
            print(f"[gesture] finger points {side}")
            moment("geste", f"doigt pointe a {side}")
        return side

    def handle_gesture(move_kind=None, side=None):
        """After his reply: thumbs up seen in his reply ([gesture: thumbs_up])
        -> he nods his body, happy; hand wave ([gesture: wave]) -> he waves
        back with his leg, unless he already did it on his own in his reply
        ([emote: hello]). And if you asked him to look with no finger seen
        (side None), his own [look]."""
        g, state["gesture"] = state["gesture"], None
        emoted, state["emoted"] = state.get("emoted"), None
        llm_look, state["llm_look"], deferred = state["llm_look"], None, state["defer_look"]
        state["defer_look"] = False
        if g == "wave" and body and feat.on("wave_back") and not emoted:
            from rocky_body import EMOTES
            print("[gesture] wave -- he waves back with his leg")
            moment("geste", "coucou, il salue")
            express("happy")
            body.move("emote", EMOTES["hello"])
        elif g == "thumbs_up" and body:
            print(f"[gesture] {g}")
            moment("geste", "pouce leve")
            express("happy")
            body.move("nod", None)
        if body and deferred and not side and not move_kind and llm_look in ("left", "right"):
            body.move("look", llm_look)   # no finger seen: his own idea

    def llm_tracked(sentences):
        """state["llm_busy"] while his reply is generated (not during the whole
        audio playback): a movement in progress can resume its decisions
        while he finishes his sentence."""
        try:
            yield from sentences
        finally:
            state["llm_busy"] = False

    # ---- image prepared while you talk (llama.cpp) ----
    # As soon as you start talking, llama.cpp already reads the history and
    # the camera image (one-token reply, thrown away): at the end of your
    # sentence only your words are left to read (0.93 -> 0.71s measured for a
    # reply with an image). The image is retaken every PREFILL_EVERY_S while
    # you talk, and THAT image is used by the reply (otherwise nothing is reused).
    prefill = {"snap": None, "gen": 0}   # snap: (time, image, jpeg) of the last preparation

    def prefill_start():
        prefill["gen"] += 1
        prefill["snap"] = None
        if llama_server is None or camera is None or args.no_prefill or state["music"] or not awake():
            return
        if args.vision == "asked":
            return   # most replies have no image: the history is already read
        threading.Thread(target=prefill_loop, args=(prefill["gen"],), daemon=True).start()

    def prefill_loop(gen):
        while vc.SPEECH["active"] and prefill["gen"] == gen:
            t = time.time()
            frame = camera.latest()
            if frame is None:
                return
            img = camera.jpeg_b64(frame)
            msgs = [dict(m) for m in messages] + [{"role": "user", "content": "", "images": [img]}]
            trim_history(msgs)   # as reply() will do: same start of conversation
            prefill["snap"] = (t, frame, img)
            try:
                llm.chat(args.model, msgs, {**options, "num_predict": 1}, extra, timeout=30)
            except Exception:  # noqa: BLE001 -- only a head start: the reply will do without
                return
            while time.time() - t < PREFILL_EVERY_S and vc.SPEECH["active"] and prefill["gen"] == gen:
                time.sleep(0.05)

    def reply_frame():
        """Image for the reply: the prepared one if recent, otherwise the
        latest camera image (None if the stream is down or frozen)."""
        snap, prefill["snap"] = prefill["snap"], None
        state["prefilled"] = bool(snap and time.time() - snap[0] < PREFILL_MAX_AGE_S)
        if state["prefilled"]:
            return snap[1], snap[2]
        frame = camera.latest()
        return frame, (camera.jpeg_b64(frame) if frame is not None else None)

    summary = {"text": "", "job": None}   # rolling summary (see SUMMARY_*)
    history_lock = threading.RLock()   # held during a reply: nobody else touches the messages

    def summarize_start():
        """End of reply, long history: summary of the oldest messages in the
        background (applied as soon as it is ready, see summarize_ready, or
        at the start of the next reply). Nothing if one is already running."""
        if len(messages) - 1 < SUMMARY_AFTER or summary["job"] is not None:
            return
        old = messages[1:len(messages) - SUMMARY_KEEP]
        job = summary["job"] = {"msgs": old, "text": None, "done": False}
        threading.Thread(target=summarize_run, args=(job,), daemon=True).start()

    def summarize_run(job):
        import llm
        convo = "\n".join(("Friend: " if m["role"] == "user" else "Rocky: ") + history_text(m.get("content", ""))
                          for m in job["msgs"])
        msgs = [{"role": "system", "content": SUMMARY_SYSTEM},
                {"role": "user", "content": SUMMARY_PROMPT.format(previous=summary["text"] or "(none)", convo=convo)}]
        try:
            for _ in range(5):   # retry after an interruption (you talked)
                # Not while he talks or thinks: the LLM has a single queue
                while player.busy() or state["thinking"] or state["talking"] or vc.SPEECH["active"]:
                    time.sleep(0.2)
                parts, cut = [], False
                gen = llm.stream_chat(args.model, msgs, {**options, "temperature": 0.2,
                                                         "num_predict": SUMMARY_TOKENS}, extra, timeout=60)
                for piece in gen:
                    parts.append(piece)
                    if vc.SPEECH["active"] or state["thinking"]:
                        cut = True   # you talk: cut it (the server stops when the stream closes)
                        gen.close()
                        break
                if not cut:
                    job["text"] = "".join(parts).strip()
                    return
                time.sleep(1.0)
        except Exception as e:  # noqa: BLE001 -- with no summary, the fallback cut (trim_history) remains
            print(f"[memory] conversation summary failed ({e})")
        finally:
            job["done"] = True
            summarize_ready(job)

    def summarize_ready(job):
        """Summary finished: applied at once if nobody talks, and llama.cpp
        reads the new history now. A summary changes the start of the prompt,
        so everything is read again: at the start of a reply, that made you
        wait 5 to 10 s (measured on an M1 Pro)."""
        if not job["text"] or not history_lock.acquire(blocking=False):
            return   # a reply is being made: the next one applies it
        try:
            if summary["job"] is not job or state["thinking"] or vc.SPEECH["active"]:
                return
            summarize_apply()
            msgs = [dict(m) for m in messages] + [{"role": "user", "content": ""}]
        finally:
            history_lock.release()
        if llama_server is not None and not args.no_prefill:
            try:
                llm.chat(args.model, msgs, {**options, "num_predict": 1}, extra, timeout=60)
            except Exception:  # noqa: BLE001 -- only a head start
                pass

    def summarize_apply():
        """A ready summary replaces the old messages."""
        job = summary["job"]
        if job is None or not job["done"]:
            return
        summary["job"] = None
        if not job["text"]:
            return
        ids = {id(m) for m in job["msgs"]}
        messages[1:] = [m for m in messages[1:] if id(m) not in ids]
        if len(messages) > 1 and messages[1]["role"] != "user":
            del messages[1]   # the history always starts with you (the model expects alternation)
        summary["text"] = job["text"]
        # Everything is read again anyway: with today's memories (your name...),
        # that the summary may have lost
        start = base_prompt + "\n\n" + mem.prompt_section() if mem else system_prompt
        messages[0]["content"] = start + SUMMARY_NOTE.format(summary=summary["text"])
        print(f"[memory] {len(job['msgs'])} old messages summarized: {summary['text'][:120]}")
        moment("memoire", f"conversation resumee ({len(job['msgs'])} messages)")

    def fresh_start():
        """L1 + Y (new video take): Rocky starts from scratch. Conversation,
        summary, memories and shown objects are forgotten (the files are kept
        aside, dated); he keeps your name, face and voice to recognize you.
        Same editing files: the restart is logged in the moments."""
        nonlocal system_prompt
        summary["job"], summary["text"] = None, ""   # a summary in progress is dropped
        del messages[1:]
        if mem:
            mem.forget(keep=lambda fact: "Friend's name is" in fact)
            system_prompt = base_prompt + "\n\n" + mem.prompt_section()
        if objbook:
            objbook.forget()
        messages[0]["content"] = system_prompt
        state["recent"].clear()
        state["talked"].clear()
        state["timers"] = []
        state["since_question"] = QUESTION_EVERY
        state["since_wtf"] = WTF_EVERY
        state["greeted_at"] = 0.0   # he greets again, as at startup
        state["friend_seen_t"] = None
        print("\n[rocky] L1 + Y: fresh start -- conversation and memories forgotten (kept aside in memory/)")
        moment("relance", "a neuf (L1 + Y) : conversation et souvenirs oublies")

    def reply(content, with_image, may_ask=False):
        with history_lock:
            return reply_now(content, with_image, may_ask)

    def reply_now(content, with_image, may_ask):
        state["gesture"], state["looked"], state["reply_image"], state["emoted"] = None, False, None, None
        state["faces_seen"] = []
        state["reply_to"] = None if content.startswith("(") else content   # your words (see moves.wait_plausible)
        state["photo"] = False   # [photo: now] of THIS reply only
        state.pop("coin_pending", None)   # [coin: ...] of THIS reply only (see coin)
        state.pop("coined", None)   # (wtf_sent: set before, by the initiative; cleared at end of reply)
        summarize_apply()
        msg = {"role": "user", "content": content}
        alter_ego = False
        game_screen = False
        careful = state.pop("careful_voice", False)
        max_chars = state.pop("long_reply", None) or args.max_chars   # a reply allowed to be longer
        num_predict, plan = 240, {}
        if args.thought != "none" and not content.startswith("("):
            thought = understand.thought_note(history_text(content), args.thought)
            if thought:
                msg["content"] += thought
                max_chars, num_predict = max(max_chars, LONG_CHARS), LONG_TOKENS
                plan = {"temperature": understand.PLAN_TEMPERATURE} if thought == understand.PLAN_NOTE else {}
                print("[rocky] deserves thought" + (" (silent plan)" if thought == understand.PLAN_NOTE else ""))
        if with_image and camera and not game_screen:
            frame, img = reply_frame()   # None: he answers without seeing
            state["reply_image"] = img
            if img:
                msg["images"] = [img]
                if not content.startswith("(") and not alter_ego:   # your words (internal instructions already have their own)
                    msg["content"] += VIEW_NOTE if facebook else VIEW_NOTE_NO_FACES
                    if asks_what_held(content):
                        msg["content"] += HOLD_NOTE
                    if wtf_allowed() and wants_wtf(content):
                        msg["content"] += wtf_note()
                if facebook:
                    state["faces_seen"] = facebook.scan(frame)
                    if friend_name and any(s[0] and s[0].lower() == friend_name.lower()
                                           for s in state["faces_seen"]):
                        state["friend_seen_t"] = time.time()
                    elif any(s[0] is None and s[1] < faces_mod.UNSURE for s in state["faces_seen"]) and not (
                            len(state["faces_seen"]) == 1 and state.get("friend_seen_t")
                            and time.time() - state["friend_seen_t"] < faces_mod.LONE_FACE_RECENT_S):
                        express("wary", 3.0)   # a human he has never seen: he looks sideways at them
                    ago = time.time() - state["friend_seen_t"] if state.get("friend_seen_t") else None
                    msg["content"] += facebook.note(state["faces_seen"], friend_name, ago)
                    # To review a session: what face recognition told him
                    seen_txt = ", ".join((s[0] or "unknown") + f" {s[1]:.2f}" for s in state["faces_seen"])
                    print(f"[faces] {seen_txt or 'no clear face'}"
                          + (f" ({friend_name} seen {ago:.0f} s ago)" if ago is not None and not seen_txt else ""))
                msg["content"] += light_note()
                scene.mark_seen()
        messages.append(msg)
        trim_history(messages)
        # At most one question every QUESTION_EVERY + 1 replies. The model
        # imitates its history: with this filter, it writes fewer by itself.
        # Exceptions: when he points at something, the question ("That thing,
        # food, question?") IS the moment; when he gets impatient (may_ask),
        # he calls out to you.
        allow_question = may_ask or state["since_question"] >= QUESTION_EVERY
        # Even when pointing, never two replies in a row with a question.
        pointing_may_ask = state["since_question"] >= 1
        state["pointing"] = False
        for attempt in range(2):
            if not alter_ego:
                transform = speech_filter((lambda s: s) if args.no_transform else (
                    lambda s: rocky_line(s, True, args.language)),
                    lambda: allow_question or (state["pointing"] and pointing_may_ask), repeats=not state.get("retake"),
                    answering=not content.startswith("(") and state.get("question", False))
                sentences = vc.stream_sentences(args.model, messages, args.max_sentences, max_chars,
                                                min_chars=50, first_min_chars=FIRST_MIN_CHARS, extra=extra,
                                                options=options if max_chars <= args.max_chars
                                                else {**options, "num_predict": num_predict, **plan}, on_tag=on_tag)
                talk = (voice, settings, (lambda a: a) if careful else None)
            state["talking"] = state["llm_busy"] = True
            try:
                stats, error = vc.run_reply(xtts, talk[0], player, args, talk[1], llm_tracked(sentences), "rocky",
                                            transform, whole=talk[2],
                                            check=tail_check if careful or not alter_ego else None,
                                            # (real Rocky: without, it lagged on the real robot); checked_voice
                                            # off: the end of the reply only (see vc.FinalPiece)
                                            check_final_only=not careful and not feat.on("checked_voice"))
            finally:
                state["talking"] = state["llm_busy"] = False
            # You talked to him and everything was removed as already said (he
            # had repeated his previous reply word for word): he does not stay
            # mute, he tries once more saying something else.
            if error or stats["sentences"] or content.startswith("(") or attempt:
                break
            print("[rocky] reply identical to a previous one -- he rephrases")
            moment("debug", "reponse deja dite, il reformule")
            msg["content"] += REPEAT_NOTE
        subtitle_reply(stats)
        if error or not stats["sentences"]:
            state.pop("wtf_sent", None)
            messages.pop()
            if error:
                print(f"[erreur] {error}")
                moment("erreur", error)
            return None
        messages.append({"role": "assistant", "content": " ".join(stats["sentences"])})
        summarize_start()
        asked = any("?" in s for s in stats["sentences"])
        state["since_question"] = 0 if asked else state["since_question"] + 1
        coin_done(stats["sentences"])
        state["since_wtf"] = 0 if state.pop("coined", False) or state.pop("wtf_sent", False) \
            else state["since_wtf"] + 1
        remember_said(stats)
        return stats

    def subtitle_reply(stats):
        """Reply being played: its subtitle is written at the end of the audio
        (finish_turn), when its real duration is known."""
        if subs and stats["sentences"]:
            state["sub_pending"] = (stats.get("t_first_audio", time.time()), " ".join(stats["sentences"]))

    def finish_turn(initiative=False, spoke=True):
        """End of a turn. After an exchange you started, the session restarts
        for its full timeout; after Rocky spoke up on his own, you only get
        the reply window (--follow-up)."""
        player.wait_until_idle()
        if state["sub_pending"]:
            start, text = state["sub_pending"]
            state["sub_pending"] = None
            subs.add("rocky", start, max(getattr(player, "t_last_audio", time.time()), start + 0.5), text)
        if body:
            body.end_reply()
        state["last_activity"] = time.time()
        if spoke:
            session.extend(args.follow_up) if initiative else session.touch()

    # ---- movements (see rocky_moves.py) ----
    # The behavior runs in its own thread (LLM decision on the image, then
    # movements): the mic stays open meanwhile, you can talk to him. What he
    # wants to say goes through state["pending"] and the main loop says it
    # (mic closed while he talks).

    def start_behavior(kind, direction=None, text=None):
        """direction: side to start looking around (your finger points).
        text: your words (search: what to find)."""
        if state["behavior"]:
            stop_behavior("demande" if kind == "stop" else "remplace")
        if kind == "stop":
            return
        if body.posed() or body.layers:
            # body straight before walking or turning (aiming angles assume the axis):
            # posture reactions give way to the movement (the raised nose stays)
            body.clear_layers()
        if kind == "hide_seek":
            if not (feat.on("hide_and_seek") and camera):
                return
            b = moves.HideSeek(args.turn_seconds, direction=direction or "left")
            state["behavior"], state["halt_seq"] = b, body.link.halt_seq
            print("[cache-cache] debut : il compte")
            moment("deplacement", "debut cache-cache")
            threading.Thread(target=hide_seek_loop, args=(b,), daemon=True).start()
            return
        if kind == "go_to" and not feat.on("go_to"):
            kind = "search"   # he searches and points at it, without walking to it
        if kind in ("search", "go_to"):
            thing = search_target(text or "") if camera else None
            if not thing:
                print(f"[{kind}] unknown thing to search for -- nothing")
                return
            else:
                side0 = direction or moves.side_in_words(text) or "left"
                b = (moves.GoTo(thing, args.turn_seconds, walk_seconds=GOTO_WALK_S, direction=side0,
                                hfov_deg=CAMERA_HFOV_DEG) if kind == "go_to"
                     else moves.Search(thing, args.turn_seconds, direction=side0))
                # "Find the cat and take a photo of it": click when he finds it (see search_loop)
                b.then_photo = feat.on("photo") and moves.photo_plausible(text)
                state["behavior"], state["halt_seq"] = b, body.link.halt_seq
                if state["music"]:
                    body.link.send("rocky_dance")
                print(f"[search] debut : {thing}")
                moment("deplacement", f"debut search ({thing})")
                threading.Thread(target=search_loop, args=(b,), daemon=True).start()
                return
        if kind in moves.SMALL_MOVES:   # "turn right", "back up a bit"...: a single movement
            action, value = moves.SMALL_MOVES[kind]
            print(f"[body] {kind}")
            moment("deplacement", kind)
            body.move(action, value)
            return
        if kind == "look_at_me":
            if not (facebook and camera):
                print("[look_at_me] no face detection -- ignored")
                return
            b = moves.LookAtMe(direction=direction or "left")
            state["behavior"] = b
            print(f"[{b.name}] debut")
            moment("deplacement", "debut look_at_me")
            threading.Thread(target=look_at_me_loop, args=(b,), daemon=True).start()
            return
        if kind == "explore":
            b = moves.Explore(args.walk_seconds, args.turn_seconds)
        elif kind == "follow":
            b = moves.Follow(args.walk_seconds, args.turn_seconds, args.come_tilt)
        elif kind == "look_around":
            b = moves.LookAround(args.turn_seconds, direction=direction or "left")
        else:
            b = moves.ComeToMe(args.walk_seconds, args.turn_seconds, args.come_tilt)
        moment("deplacement", f"debut {b.name}" + (f" (vers {direction})" if direction else ""))
        state["halt_seq"] = body.link.halt_seq
        if state["music"]:
            body.link.send("rocky_dance")   # no dancing while walking
        state["behavior"] = b
        print(f"[{b.name}] debut")
        threading.Thread(target=behavior_loop, args=(b,), daemon=True).start()

    def stop_behavior(why):
        b, state["behavior"] = state["behavior"], None
        if b is None:
            return
        print(f"[{b.name}] fin ({why})")
        moment("deplacement", f"fin {b.name} ({why})")
        if body:
            body.cancel_moves()
            for action in b.finish():
                body.move(*action)

    def behavior_loop(b):
        log_dir = None
        if not args.no_move_log:
            log_dir = os.path.join(MOVE_LOG_DIR, f"{time.strftime('%Y%m%d-%H%M%S')}_{b.name}")
            os.makedirs(log_dir, exist_ok=True)
            print(f"[{b.name}] log: {log_dir}")
        try:
            for action in b.start():
                body.move(*action)
            while state["behavior"] is b:
                body.wait_idle()
                # No decision while his reply is generated (one LLM call at a time)
                # or while a reply is waiting; but while he finishes saying it,
                # yes: the movement goes on while he talks.
                # Nor while you talk and he prepares his reply: llama.cpp handles
                # one request at a time, and a decision started then delayed his
                # reply (1.0 -> 1.6s seen in silent_check).
                if state["llm_busy"] or state["thinking"] or vc.SPEECH["active"] or state["pending"]:
                    time.sleep(0.1)
                    continue
                if body.link.halted_since(state["halt_seq"]):
                    return stop_behavior("STOP manette")
                # Fresh image or nothing (camera.STALE_S): never a step on a frozen image
                frame = camera.latest() if camera else None
                img = camera.jpeg_b64(frame) if frame is not None else None
                if img is None:
                    return stop_behavior("pas d'image fraiche (flux camera coupe ?)")
                tags = {}
                face_px = friend_side = None
                if b.name in ("come", "follow") and facebook:
                    # Your face first (see faces.FaceBook.friend_face): with someone
                    # else in the image, the vision module sometimes picked the other
                    # person. Otherwise the biggest face.
                    seen = facebook.scan(frame)
                    mine = facebook.friend_face(seen, friend_name)
                    box = mine or (seen[0][2] if seen else None)
                    face_px = box[2] if box else None   # see ComeToMe.face_says
                    if mine:
                        x = (mine[0] + mine[2] / 2) / frame.shape[1]
                        friend_side = "left" if x < 1 / 3 else "right" if x > 2 / 3 else "center"
                face_note = ""
                if b.name == "look_around" and facebook:
                    # Where he saw a face (to turn back to it at the end, see face_human),
                    # and who it is: he comments on what he sees (otherwise "new human").
                    seen = facebook.scan(frame)
                    if seen:
                        fx, _, fw, _ = seen[0][2]
                        b.face_seen = (b.step, (fx + fw / 2) / frame.shape[1])
                    if friend_name and any(s[0] and s[0].lower() == friend_name.lower() for s in seen):
                        state["friend_seen_t"] = time.time()
                    ago = time.time() - state["friend_seen_t"] if state.get("friend_seen_t") else None
                    face_note = facebook.note(seen, friend_name, ago)

                def collect(name, value):
                    if name == "remember":
                        return remember(value)   # first meeting during an exploration
                    tags[name] = value.strip().lower()

                # Come/follow me: neutral "vision module" (see rocky_moves.VISION_SYSTEM);
                # explore/look around: Rocky himself, who comments on what he sees.
                step_system = getattr(b, "system", None)
                step = {"role": "user", "content": b.step_prompt() + face_note, "images": [img]}
                if b.name == "look_around" and roommem:
                    # Same view on another day (see room.py): did something change?
                    change = roommem.find_change(frame)
                    roommem.add(frame)
                    if change:
                        print(f"[room] this view changed ({change['changed']:.0%} of the image)")
                        moment("piece", f"vue changee depuis {moves.when_text(time.time() - change['t'])} "
                                        f"({change['changed']:.0%})")
                        step = {"role": "user", "images": [room_mod.jpeg_b64(change["before"]), img],
                                "content": moves.ROOM_CHANGE_PROMPT.format(
                                    when=moves.when_text(time.time() - change["t"]), where=change["where"])}
                        if getattr(b, "spontaneous", False) and not getattr(b, "curious_about", None) \
                                and feat.on("curiosity"):
                            # Curiosity: which new object? He will go see it at the end of the turn.
                            try:
                                name = moves.parse_object(vision(moves.NEW_THING_PROMPT,
                                                                 [room_mod.jpeg_b64(change["before"]), img], 20))
                            except Exception:  # noqa: BLE001
                                name = None
                            if name:
                                b.curious_about = name
                                express("curious", 4.0)
                                print(f"[curiosity] new: {name}")
                msgs = [{"role": "system", "content": step_system} if step_system else messages[0], step]
                t0 = time.time()
                text = " ".join(vc.stream_sentences(
                    args.model, msgs, 2, 160, min_chars=0, extra=extra,
                    options={**options, "temperature": 0.3, "num_predict": 60}, on_tag=collect)).strip()
                if state["behavior"] is not b:
                    return
                obstacle = body.link.obstacle
                if friend_side and tags.get("friend") not in ("stop", "close"):
                    if tags.get("friend") != friend_side:
                        print(f"[{b.name}] your face is {friend_side} (the vision module said "
                              f"{tags.get('friend')}): you are the one he follows")
                    tags["friend"] = friend_side
                actions = b.decide(tags, obstacle, face_px=face_px) if b.name in ("come", "follow") \
                    else b.decide(tags, obstacle)
                if face_px:
                    print(f"[{b.name}] face {face_px} px")
                print(f"[{b.name}] {tags or '(no command)'}{' + ToF obstacle' if obstacle else ''}"
                      f" -> {actions or 'end'}")
                hud["decision"], hud["decision_t"] = moves.describe(tags, actions, obstacle), time.time()
                if log_dir:
                    log_step(log_dir, img, step["content"], {**tags, "tof_mm": body.link.tof_mm}, text,
                             actions, time.time() - t0)
                said = text if text and not text.upper().startswith("SILENT") else ""
                if b.speaks and said and not state["pending"]:
                    state["pending"] = ("say", b, said)
                    if hasattr(b, "note_said"):
                        b.note_said(said)
                for action in actions:
                    body.move(*action)
                body.wait_idle()
                if body.link.halted_since(state["halt_seq"]):
                    return stop_behavior("STOP manette")
                if b.done and state["behavior"] is b:
                    curious = getattr(b, "curious_about", None) if b.end_prompt != moves.STOP_SIGN_PROMPT else None
                    if curious and awake() and not state["music"] \
                            and time.time() - state.get("curious_t", 0.0) > CURIOUS_EVERY_S:
                        # Curiosity: he goes back (the object is behind him in the
                        # direction of the turn) and goes to see it. He talks about it on arrival.
                        state["curious_t"] = time.time()
                        g = moves.GoTo(curious, args.turn_seconds, walk_seconds=GOTO_WALK_S,
                                       direction="right" if b.dir == "left" else "left", hfov_deg=CAMERA_HFOV_DEG,
                                       max_walks=moves.CURIOUS_MAX_WALKS, curious=True)
                        state["behavior"], state["halt_seq"] = g, body.link.halt_seq
                        print(f"[curiosity] he goes to see {curious}")
                        moment("deplacement", f"curiosite : va voir {curious}")
                        threading.Thread(target=search_loop, args=(g,), daemon=True).start()
                        return
                    if b.name == "look_around" and b.end_prompt != moves.STOP_SIGN_PROMPT:
                        face_human(b)
                    state["behavior"] = None
                    print(f"[{b.name}] fin (termine)")
                    moment("deplacement", f"fin {b.name}" + (" (paume STOP)" if b.end_prompt == moves.STOP_SIGN_PROMPT
                                                              else ""))
                    state["pending"] = ("end", b, b.end_prompt)
        except Exception as e:  # noqa: BLE001 -- a behavior problem must not kill Rocky
            print(f"[{b.name}] error: {e}")
            if state["behavior"] is b:
                stop_behavior("erreur")

    def turn_by(angle):
        """Turns by `angle` degrees (+ = right), in chunks of 2s at most."""
        secs = (abs(angle) + 1.5) / TURN_DEG_PER_S
        side = "right" if angle > 0 else "left"
        while secs > 0.15 and state["behavior"] is not None:
            body.move("turn", (side, min(secs, 2.0)))
            body.wait_idle()
            secs -= 2.0

    def face_human(b):
        """End of the look-around (he used to end a bit past a full turn, no
        longer facing you): he turns back to the last face seen during the
        turn, by the shortest way (measured angle per step, TURN_DEG_PER_S),
        then centers on it with the camera."""
        seen = getattr(b, "face_seen", None)
        if not seen or not (facebook and camera):
            return
        turns_since = (b.step - 1) - seen[0]
        rotated = turns_since * (TURN_DEG_PER_S * b.turn_seconds - 1.5)
        angle = (seen[1] - 0.5) * CAMERA_HFOV_DEG + (rotated if b.dir == "left" else -rotated)
        angle = (angle + 180) % 360 - 180
        print(f"[{b.name}] face seen {turns_since} steps ago: he turns back by {angle:+.0f} deg")
        moment("deplacement", f"se remet face a un humain ({angle:+.0f} deg)")
        turn_by(angle)
        for _ in range(2):   # re-center on the face, if he sees it
            time.sleep(0.5)
            frame = camera.latest()
            found = facebook.faces(frame) if frame is not None else []
            if not found:
                return
            (fx, _, fw, _), _ = found[0]
            off = ((fx + fw / 2) / frame.shape[1] - 0.5) * CAMERA_HFOV_DEG
            if abs(off) < 8:
                return
            turn_by(off)

    def say_pending():
        kind, b, payload = state["pending"]
        if kind == "say":
            transform = speech_filter((lambda s: s) if args.no_transform else (
                lambda s: rocky_line(s, False, args.language)))
            state["talking"] = True
            stats, error = vc.run_reply(xtts, voice, player, args, settings, iter([payload]), "rocky", transform)
            state["talking"] = False
            subtitle_reply(stats)
            remember_said(stats)
            if error:
                print(f"[erreur] {error}")
            if stats["sentences"]:
                # Keep a trace of what he said, so you can talk to him about it.
                with history_lock:
                    messages.append({"role": "user", "content": "(You are exploring the room on your own.)"})
                    messages.append({"role": "assistant", "content": " ".join(stats["sentences"])})
                trim_history(messages)
            finish_turn(initiative=True, spoke=bool(stats["sentences"]))
        elif kind in ("music", "react"):   # the music just stopped, or a noise startled him
            if kind == "music":
                print("[musique] finie -- Rocky commente")
            spoke = reply(payload, True, may_ask=kind == "music") is not None
            finish_turn(initiative=True, spoke=spoke)
        else:   # "end": end of a behavior
            spoke = reply(payload, True) is not None
            finish_turn(initiative=True, spoke=spoke)
            if b:
                for action in b.finish():
                    body.move(*action)
                scene.mark_seen()   # the movement is not a "scene change"
        state["pending"] = None

    # ---- music (see music.py) ----

    def while_music(seconds):
        """Waits `seconds` while the music plays; False if it stops."""
        until = time.time() + seconds
        while state["music"] and time.time() < until:
            time.sleep(0.2)
        return state["music"]

    def dance_loop():
        """While the music plays, chains DANCE_STEPS synced to the tempo: sway
        and nod (one back-and-forth = 2 beats), hula, leg taps (one per beat).
        Not during a movement. Random order, never the same step twice in a row."""
        step = None
        while state["music"]:
            try:   # music beats, re-synced at each step: the eyes pulse on them
                state["beat"] = watch.beat_grid() or state.get("beat")
            except Exception:  # noqa: BLE001 -- no pulse rather than a stopped dance
                pass
            if bobbing():
                # Not asked to dance: he only nods his head to the rhythm, one nod
                # per beat (per two beats above 75 bpm: the robot clamps the period)
                if body and not state["behavior"]:
                    beat = 60.0 / max(watch.tempo, 1.0)
                    body.link.send("rocky_dance", style="nod", amp=BOB_AMP,
                                   period=round(beat if beat >= BOB_MIN_PERIOD_S else 2 * beat, 3))
                until = time.time() + DANCE_SWITCH_S
                while state["music"] and bobbing() and time.time() < until:
                    time.sleep(0.2)
                continue
            state["danced"] = True
            step = random.choice([s for s in DANCE_STEPS if s != step])
            wait = DANCE_SWITCH_S
            if body and not state["behavior"]:
                beat = 60.0 / max(watch.tempo, 1.0)
                if step == "tap":
                    body.link.send("rocky_dance")   # body still for the tap emote
                    if not while_music(TAP_FADE_S):
                        break
                    count = max(4, round(DANCE_SWITCH_S / beat))
                    body.link.send("rocky_tap", period=round(beat, 3), count=count)
                    wait = count * beat + 0.8
                else:
                    body.link.send("rocky_dance", style=step, period=round(2 * beat, 2))
            while_music(wait)
        if body:
            body.link.send("rocky_dance")   # no style = stop

    def bobbing():
        """Music: he only nods his head (feature "music_nod"), until he is
        told to dance."""
        return feat.on("music_nod") and not state.get("dance_asked")

    def on_music_start(tempo):
        # He dances without talking: the dance is the reaction, and during the
        # music he only answers if called. "Dance" said without music counts if
        # the music starts within DANCE_ASK_WAIT_S.
        state["beat"] = None
        state["danced"] = False
        if body and (body.posed() or body.layers):
            body.clear_layers()   # he dances or nods with a straight body, without the earlier postures
        if time.time() - state.get("dance_asked_t", 0.0) > DANCE_ASK_WAIT_S:
            state["dance_asked"] = False
        state["music"] = True
        state["music_since"] = time.time()
        moment("musique", f"debut, il {'hoche la tete' if bobbing() else 'danse'} ({tempo:.0f} bpm)")
        threading.Thread(target=dance_loop, daemon=True).start()

    def on_music_stop():
        state["music"] = False
        state["dance_asked"] = False
        lasted = time.time() - state.get("music_since", time.time())
        danced = state.get("danced", True)
        print(f"[musique] he {'danced' if danced else 'nodded'} for {lasted:.0f} s")
        moment("musique", f"fin ({lasted:.0f} s)")
        # A word after the dance, if he really danced and did not comment
        # shortly before (detection that hesitates).
        if lasted >= MUSIC_COMMENT_MIN_S and awake() and not state["pending"] \
                and time.time() - state.get("music_comment_t", 0.0) > 60:
            state["music_comment_t"] = time.time()
            what = "danced to it with your robot body" if danced else "nodded along to it with your robot body"
            state["pending"] = ("music", None, MUSIC_END_PROMPT.format(what=what, seconds=round(lasted)))

    # Fault lines rendered once and for all (see announce), cached on disk:
    # 6.7s on the first launch, nothing afterwards (same voice, speed, text).
    import hashlib
    lang_key = "fr" if args.language == "fr" else "en"
    # The numbers (photo, hide and seek): rendered in one go then cut at the
    # silences, since a single word made XTTS invent syllables (see audio_split).
    # In series of five (ten at once glued "Neuf. Dix !" together), 3 tries each.
    for first in (1, 6):
        keys = [f"n{i}" for i in range(first, first + 5)]
        words_txt = " ".join(GAME_LINES[lang_key][k] for k in keys)
        tag = hashlib.md5(f"{args.speaker_wav}|{args.language}|{args.speed}|{words_txt}|split"
                          .encode("utf-8")).hexdigest()
        paths = [os.path.join(vc.VOICE_CACHE_DIR, f"panne_{tag}_{k}.npy") for k in keys]
        try:
            words = [np.load(p) for p in paths] if all(os.path.exists(p) for p in paths) else None
            if words is None:
                import audio_split
                for _ in range(3):
                    words = audio_split.split_on_pauses(
                        vc.render_full(xtts, voice, words_txt, args.language, settings, args.max_pause), len(keys),
                        vc.TTS_RATE)
                    if words:
                        break
                if words:
                    os.makedirs(vc.VOICE_CACHE_DIR, exist_ok=True)
                    for p, w in zip(paths, words):
                        np.save(p, w)
                else:
                    print(f"[fault] \"{words_txt}\": split failed, rendering them one by one")
            for k, w in zip(keys, words or []):
                fault_audio[k] = w
        except Exception as e:  # noqa: BLE001 -- rendered one by one below
            print(f"[fault] numbers in one go: {e}")
    for key, text in {**FAULT_LINES[lang_key], **GAME_LINES[lang_key]}.items():
        if key in fault_audio:
            continue   # (the split numbers)
        lang = "en" if key in GAME_LINES_EN else args.language
        tag = hashlib.md5(f"{args.speaker_wav}|{lang}|{args.speed}|{text}".encode("utf-8")).hexdigest()
        path = os.path.join(vc.VOICE_CACHE_DIR, f"panne_{tag}.npy")
        try:
            if os.path.exists(path):
                fault_audio[key] = np.load(path)
            else:
                fault_audio[key] = vc.render_full(xtts, voice, text, lang, settings, args.max_pause)
                os.makedirs(vc.VOICE_CACHE_DIR, exist_ok=True)
                np.save(path, fault_audio[key])
        except Exception as e:  # noqa: BLE001 -- without it, the fault is only printed
            print(f"[fault] line '{key}' not rendered: {e}")
    tick("fault lines")
    mode = ("always listening" if args.wake == "always"
            else f"idle: say \"Rocky\" (session {args.session_timeout:.0f}s)")
    print(f"\n=== Rocky ready -- {args.model} -- camera {'ON' if camera else 'OFF'} -- {mode} -- Ctrl+C to stop ===")
    watch = None
    if not args.no_dance:
        from music import MusicWatch
        watch = MusicWatch(on_music_start, on_music_stop, busy=lambda: player.busy() or state["talking"],
                           recent_audio=vc.recent_audio, rate=vc.MIC_RATE, debug=args.music_debug)
        tick("music listening")
    if body:
        body.link.start_heartbeat()
        body.link.send("rocky_breathe", quiet=True, on=feat.on("breathing"))   # sent again at each wake-up
        threading.Thread(target=face_loop, daemon=True).start()   # dry run: sends nothing
        threading.Thread(target=gaze_loop, daemon=True).start()
        if not args.no_startle:
            threading.Thread(target=startle_watch, daemon=True).start()
        if feat.on("rhythm") and not body.link.dry_run:
            threading.Thread(target=rhythm_watch, daemon=True).start()
    if gated:
        threading.Thread(target=watch_autonomy, daemon=True).start()
    threading.Thread(target=whisper_keepwarm, daemon=True).start()
    if any(feat.on(n) for n in ("ears_perk", "laugh", "listening_reactions")):
        threading.Thread(target=listen_loop, daemon=True).start()
    if camera and body and feat.on("follow_motion"):
        threading.Thread(target=motion_loop, daemon=True).start()
    threading.Thread(target=vram_watch, daemon=True).start()
    if camera:
        threading.Thread(target=camera_watch, daemon=True).start()
    if body and not body.link.dry_run:
        threading.Thread(target=wifi_watch, daemon=True).start()
    if llama_server:
        llm.ON_RESTART = lambda: announce("brain_restart")
    try:
        if not args.no_greeting and not gated:
            reply(GREETING_PROMPT if camera else "(You just switched on. Greet your friend.)", True)
            state["greeted_at"] = time.time()
            finish_turn(initiative=True)
        while True:
            try:
                if not awake() or state.pop("slept", False):
                    stop_behavior("la manette a repris la main")
                    state["pending"] = None
                    wait_until_awake()
                    if body and body.link.fresh_starts != state["fresh_seen"]:   # L1 + Y instead of L1 + B
                        state["fresh_seen"] = body.link.fresh_starts
                        fresh_start()
                    # His wake-up confirms by ear that the combo worked; he does not
                    # greet again if he did less than a quarter of an hour ago.
                    if time.time() - state["greeted_at"] < GREET_AGAIN_AFTER_S:
                        reply(REWAKE_PROMPT, True)
                    else:
                        reply(WAKE_PROMPT if camera else "(Your friend gave you your body. Greet your friend.)", True)
                        state["greeted_at"] = time.time()
                    finish_turn(initiative=True)
                    continue
                heard = {}
                try:
                    audio, t_end = vc.record_utterance(vad, args.silence, args.max_seconds, interrupt=wants_to_talk,
                                                       early=early_transcribe if args.early_silence > 0 else None,
                                                       early_seconds=args.early_silence, info=heard,
                                                       on_start=prefill_start)
                except Exception as e:  # noqa: BLE001 -- mic receiver unplugged...: wait for it to come back
                    print(f"[mic] error ({type(e).__name__}: {e}) -- mic unplugged? retrying in 2 s")
                    moment("erreur", f"micro : {e}")
                    if not state["mic_lost"]:
                        state["mic_lost"] = True
                        announce("mic_lost")
                    time.sleep(2.0)
                    vc.refresh_devices()
                    continue
                if state["mic_lost"]:
                    state["mic_lost"] = False
                    announce("mic_back")
                if audio is None:
                    if state["reason"] == "sleep":
                        continue
                    if state["reason"] == "pending":
                        say_pending()
                        continue
                    if state["reason"] == "back":
                        waited = end_wait("tu es revenu")
                        spoke = reply(WAIT_BACK_PROMPT.format(seconds=round(waited or 0)), True) is not None
                        finish_turn(spoke=spoke)
                        continue
                    if state["reason"] == "look":
                        state["last_self_look"] = time.time()
                        print("[initiative] nobody talks to him -- he looks around")
                        moment("initiative", "il regarde autour de lui de lui-meme")
                        start_behavior("look_around")
                        if state["behavior"] is not None:
                            state["behavior"].spontaneous = True   # a new object can catch his eye (curiosity)
                        continue
                    if state["reason"] == "bored":
                        state["last_bored"] = time.time()
                        express("impatient", 6.0)
                        print("[initiative] nobody talks to him -- he gets impatient")
                        moment("initiative", "il s'impatiente")
                        spoke = reply(BORED_PROMPT.format(emote=" Start with [emote: impatient] (you tap your foot)."
                                                          if body else ""), True, may_ask=True) is not None
                        finish_turn(initiative=True, spoke=spoke)
                        continue
                    if state["reason"] == "scan":
                        print(f"[body] Rocky turns to look {state['scan_dir']}...")
                        body.look_and_wait(state["scan_dir"])
                        state["scan_dir"] = "right" if state["scan_dir"] == "left" else "left"
                    else:
                        print(f"[cam] the scene changed ({scene.change():.0f}) -- Rocky looks...")
                    prompt = IDLE_PROMPT
                    if feat.on("new_topic") and camera:
                        thing = idle_subject()
                        if thing is None:
                            print("[initiative] nothing new to comment on")
                            state["last_activity"] = time.time()
                            scene.mark_seen()   # this view does not trigger another initiative
                            continue
                        if thing:
                            prompt += IDLE_SUBJECT_NOTE.format(thing=thing)
                    if wtf_allowed():
                        prompt += wtf_note()
                    spoke = reply(prompt, True) is not None
                    if not spoke:
                        print("[rocky] (nothing to say)")
                    finish_turn(initiative=True, spoke=spoke)
                    handle_gesture()   # thumbs up without a word
                    continue

                # Transcription already done during the silence (see early_transcribe), otherwise now
                said_from = t_end - len(audio) / vc.MIC_RATE + 0.3   # start of your sentence (0.3s pre-roll)
                if said_from < state.get("self_audio_until", 0.0) and t_end > state.get("self_audio_from", 0.0):
                    print("[mic] ignored: recorded during his own fault line")
                    continue
                t_spoke = heard.get("t_speech_end", t_end - args.silence)   # your last syllable
                # Your voice? During transcription, on your sentence without the final silence
                voice_job = start_voice_id(audio[:max(0, len(audio) - int(max(0.0, t_end - t_spoke) * vc.MIC_RATE))]) \
                    if voicebook else None
                user_text = heard["text"] if "text" in heard else stt(audio)
                t_stt = time.time()
                standby = not session.is_open()
                print(f"[stt] ({t_stt - t_end:.2f}s{', early' if 'text' in heard else ''}) "
                      f"{'(idle) ' if standby else ''}you: \"{user_text}\"")
                if subs and user_text:
                    # audio = 0.3s pre-roll + your sentence + the final silence
                    start = t_end - len(audio) / vc.MIC_RATE + 0.3
                    subs.add("toi", start, max(t_spoke, start + 0.5), user_text)
                if user_text:
                    hud["user"], hud["user_t"] = user_text, time.time()
                if not user_text or not awake():
                    continue
                if time.time() - state.get("rhythm_t", 0.0) < RHYTHM_IGNORE_S and len(user_text.split()) <= 3:
                    print("[rhythm] your claps, not words -- no reply")
                    continue
                on_heard(user_text)   # his name, your laugh, your emotions (if he did not react mid-sentence already)
                if wake.is_filler(user_text):
                    print("[mic] hesitation only -- no reply")
                    continue
                if wake.for_other_assistant(user_text):
                    print("[mic] said to another assistant (OK Google...) -- no reply")
                    continue
                called, rest = wake.split_wake(user_text)
                if standby and not called:
                    print("[veille] pas appele -- ignore (dis \"Rocky\")")
                    continue
                if state["music"] and not called:
                    # During music, Whisper transcribes song lyrics.
                    print("[musique] not called -- ignored (during music, say \"Rocky\")")
                    continue
                if standby:
                    session.start()
                    print("[session] ouverte")
                if called:
                    user_text = rest or CALL_PROMPT
                voice_note = voice_check(voice_job, user_text) if voice_job else ""
                retake = is_retake(user_text, [history_text(m["content"]) for m in messages[-12:]
                                               if m["role"] == "user" and not m["content"].startswith("(")])
                if args.vision == "asked":
                    look = user_text == CALL_PROMPT or understand.wants_view(user_text, state.get("looked", False))
                    state["looked"] = look and user_text != CALL_PROMPT
                else:
                    look = (args.vision == "always" or user_text == CALL_PROMPT
                            or scene.change() > args.scene_threshold / 2
                            or any(w in user_text.lower() for w in LOOK_WORDS))
                state["question"] = user_text != CALL_PROMPT and understand.is_question(user_text)
                state["stored"] = []
                if mem and user_text != CALL_PROMPT:
                    # Your name, "remember that...": written by code, the LLM says it does it and forgets
                    state["stored"] = understand.store(mem, user_text)
                    for fact in state["stored"]:
                        print(f"[memory] + {fact}")
                        moment("souvenir", fact)
                        if fact.startswith(understand.FRIEND_FACT):
                            friend_name = fact[len(understand.FRIEND_FACT):]
                    if own_hotwords and state["stored"]:
                        args.hotwords = understand.hotwords(own_hotwords, mem)
                state["move_request"] = None
                state["last_user"] = time.time()   # no longer ignored: impatience restarts from zero
                waited = end_wait("tu lui parles") if state["waiting"] else None
                state["timers"] = [t for t in state["timers"] if not t["fired"]]   # reminder heard
                if state["timers"] and moves.wants_timer_cancel(user_text):
                    set_timer("cancel")
                # Movements asked with words: BEFORE his reply. "stop" halts the
                # current movement at once instead of waiting for the end of his
                # sentence (2-3s of extra walking); "come to me"... starts while
                # he answers you.
                fly_note = ""
                early_kind = moves.move_from_words(user_text, state["behavior"] is not None) if body else None
                masked = False
                if masked and early_kind != "stop":
                    early_kind = None
                side = None
                if early_kind == "stop":
                    stop_behavior("STOP dit")
                elif body and look and camera and not masked and moves.wants_finger(user_text, early_kind):
                    side = finger_side()   # ~0.3s: to start on the right side
                    state["defer_look"] = True
                if early_kind and early_kind != "stop":
                    # with no pointing finger, the side you said ("turn left... look around":
                    # his turn used to start on the other side): he starts there
                    said_side = moves.side_in_words(user_text) if early_kind in ("look_around", "look_at_me") \
                        else None
                    start_behavior(early_kind, direction=side or said_side, text=user_text)
                    if isinstance(state["behavior"], moves.HideSeek):
                        user_text += HIDE_SEEK_NOTE
                    elif isinstance(state["behavior"], moves.GoTo):
                        user_text += GOTO_NOTE
                    elif isinstance(state["behavior"], moves.Search):
                        user_text += SEARCH_NOTE
                    if getattr(state["behavior"], "then_photo", False):
                        user_text += SEARCH_PHOTO_NOTE
                elif side:
                    body.move("look", side)   # "look over there": he turns while answering you
                if not early_kind and body and facebook and not masked and feat.on("look_at_someone"):
                    # "Look at Alice": a face he knows, your words are enough (see moves.look_at_from_words)
                    who = moves.look_at_from_words(user_text, [n for n in facebook.people
                                                               if not friend_name or n.lower() != friend_name.lower()])
                    if who:
                        look_at_person(who)
                        early_kind = "look_at"
                if body and not masked and moves.wants_point(user_text) and early_kind not in ("search", "go_to"):
                    # You ask him to point: the thing is located from your words
                    # BEFORE his reply, the leg moves before the voice. Not seen:
                    # he says so. Otherwise (no image, error), a gesture is allowed
                    # even if he just made one, and the LLM is asked.
                    body.ask_point()
                    pos = locate_asked(user_text)
                    if pos and body.point_at(*pos):
                        user_text += POINT_DOING_NOTE
                    elif pos is False:
                        user_text += POINT_NOT_SEEN_NOTE
                    else:
                        user_text += POINT_ASK_NOTE
                    look = look or camera is not None
                if body and camera and not early_kind and not masked and feat.on("nose_up") \
                        and moves.wants_whole_view(user_text):
                    # "What am I doing?": he raises his nose to see you whole
                    # BEFORE looking (with his nose level, he said you were
                    # sitting while you stood on one foot), and answers on that image.
                    look = True
                    if body.tilt < gaze_mod.PERSON_TILT - 0.05:
                        print("[gaze] raises his nose to see you whole")
                        moment("deplacement", "leve le nez pour te voir en entier")
                        body.move("tilt", gaze_mod.PERSON_TILT)
                        body.wait_idle()
                        time.sleep(0.6)   # the nose finishes rising (the body no longer waits, see POSE_SETTLE_S)
                        frame = fresh_frame(time.time())
                        if frame is not None:
                            prefill["snap"] = (time.time(), frame, camera.jpeg_b64(frame))
                if body and feat.on("examine") and not early_kind and state["behavior"] is None \
                        and not state["music"] and moves.wants_inspect(user_text):
                    # "Look at this": he leans his torso forward to inspect, INSPECT_S ("inspect" layer)
                    print("[gaze] you show him something -- he leans in to inspect")
                    body.set_layer("inspect", {"back": -1.0}, INSPECT_S)
                    express("curious", INSPECT_S)
                dance = moves.wants_dance(user_text) if feat.on("music_nod") and watch and not masked else None
                if dance is not None and not early_kind:
                    # "Rocky, dance!": the real dance instead of the head nod
                    state["dance_asked"], state["dance_asked_t"] = dance, time.time()
                    print(f"[musique] {'dance requested' if dance else 'stop dancing'}")
                    moment("musique", "danse demandee" if dance else "arrete de danser")
                    if state["music"]:
                        user_text += DANCE_NOTE if dance else DANCE_STOP_NOTE
                    elif dance:
                        user_text += DANCE_WAIT_NOTE
                # "This is my water bottle": the image of this moment, to keep its photo after his reply
                teach_frame = camera.latest() if objbook and not masked and moves.wants_teach(user_text) else None
                if teach_frame is not None:
                    look = True
                if waited and waited > WAIT_NOTE_MIN_S:
                    user_text += WAIT_OVER_NOTE.format(seconds=round(waited))
                user_text += fly_note
                if feat.on("time") and moves.wants_time(user_text):
                    user_text += TIME_NOTE.format(now=moves.now_words())
                user_text += timers_note()
                user_text += voice_note
                if retake:
                    print("[retake] your question asked again: he answers it again, with no repeat filter")
                    user_text += RETAKE_NOTE
                state["thinking"], state["retake"] = True, retake
                try:
                    stats = reply(user_text, look, may_ask=fly_note == DUMB_NOTE)   # ("why?": his question is the moment)
                finally:
                    state["thinking"], state["retake"] = False, False
                if teach_frame is not None:
                    threading.Thread(target=teach, args=(user_text, teach_frame), daemon=True).start()
                if stats:
                    print(vc.timing_line(stats, t_end, t_stt) + (" [image]" if look and camera else ""))
                    log_latency(stats, t_spoke, t_end, t_stt, look and camera is not None, heard)
                if body and feat.on("wave_back") and state.get("reply_image") and not state["gesture"] \
                        and not state.get("emoted") and moves.wants_wave_check(user_text):
                    # You greet him: are you waving? Separate question (see
                    # rocky_moves.WAVE_PROMPT, 8/8, ~0.4s) while he finishes talking.
                    try:
                        if moves.parse_wave(vision(moves.WAVE_PROMPT, [state["reply_image"]], tokens=8)):
                            state["gesture"] = "wave"
                    except Exception as e:  # noqa: BLE001 -- no wave rather than a broken turn
                        print(f"[gesture] wave: question failed ({e})")
                finish_turn(spoke=bool(stats))
                handle_gesture(early_kind, side)
                if not state["photo"] and stats and early_kind != "search" and feat.on("photo") \
                        and camera is not None and moves.wants_photo(user_text):
                    print("[photo] asked in plain words, without [photo: now]: taken anyway")
                    state["photo"] = True
                if state["photo"]:
                    state["photo"] = False
                    take_photo()
                # Movement asked by the LLM alone ([move: ...]) with no recognized words
                kind = state["move_request"] if body else None
                # Your words already started a movement: his does not replace it
                # ("turn right and look for the red box": his [move: turn_right]
                # used to stop the search).
                if kind and not early_kind:
                    start_behavior(kind, direction=side, text=user_text)
            except Exception as e:  # noqa: BLE001 -- an unexpected error must not stop the filming
                # The details go to logs/erreurs.log; Rocky resumes on the next turn.
                import traceback
                print(f"[erreur] {type(e).__name__}: {e} -- Rocky carries on (details: logs/erreurs.log)")
                moment("erreur", f"{type(e).__name__}: {e}")
                report["erreurs"] += 1
                try:
                    os.makedirs(os.path.dirname(ERROR_LOG), exist_ok=True)
                    with open(ERROR_LOG, "a", encoding="utf-8") as f:
                        f.write(f"--- {time.strftime('%Y-%m-%d %H:%M:%S')}\n{traceback.format_exc()}\n")
                except OSError:
                    pass
                state["thinking"] = state["talking"] = state["llm_busy"] = False
                time.sleep(1.0)
    except KeyboardInterrupt:
        print("\n[quit] stop requested.")
        print_report()
    finally:
        player.close()
        if body:
            body.close()
        if camera:
            camera.close()
        vc.ollama_unload(args.model)
        if llama_server:
            llama_server.stop()


if __name__ == "__main__":
    main()
