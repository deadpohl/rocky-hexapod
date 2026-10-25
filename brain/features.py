# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
features.py -- Rocky's behaviors, each one can be turned on or off
independently.

Set in features.txt (one line "name = on" or "name = off", restart Rocky),
or for a single session: rocky_voice.py --off startle,imitation.
A name missing from the file is active; an unknown name is reported at startup.
"""
import os

FEATURES_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "features.txt")

# name -> what it does (same text as features.txt)
FEATURES = {
    # Body
    "breathing": "the body breathes at rest (subtle)",
    "inspiration": "it takes a breath just before speaking",
    "nose_up": "it raises its nose to see a standing human in full",
    "body_follows": "the body turns toward your face, feet fixed",
    "nods": "a small nod when you pause while talking",
    "personal_space": "it leans the torso back when you get the camera too close",
    "imitation": "you tilt your head, it tilts its body the same way",
    "follow_offscreen": "you leave the frame through an edge, it turns to find you again",
    "startle": "it startles at sudden noises",
    "ears_perk": "you call it: a startled, attentive reaction, eyes wide open, body turned toward you",
    "shared_attention": "you turn your head toward something: its eyes, then its body, look the same way",
    "examine": "you show it something: it leans the torso forward to examine it",
    "laugh": "you laugh: it laughs with you (small bounces, laughing eyes)",
    "body_emotions": "its body follows the mood of its eyes (sad: slumped; amazed: nose raised...)",
    "wave_back": "you wave at it: it waves back with its leg",
    "rhythm": "you tap a rhythm (hands, table): it repeats it by tapping its foot",
    "pride": "it finds what it was looking for: a victory wiggle; otherwise it looks disappointed",
    # Eyes
    "eye_gaze": "its eyes look at what it is looking at (your face, the thing pointed out)",
    "thinking_gaze": "its eyes look up when it is thinking",
    "follow_motion": "with no face in view, its eyes follow what moves (ball, cat, hand)",
    "listening_reactions": "while you talk, its eyes react to your words (sad, amazed...)",
    "expressions": "eye expressions (happy, sad, curious...)",
    "wink": "a wink now and then instead of a smile",
    "sentence_blink": "it blinks at pauses in its voice, like at the end of a sentence",
    "eyes_dance": "its eyes pulse on the beat of the music",
    "dj_eyes": "music: its eyes become an equalizer that jumps on the beat (otherwise they just smile)",
    # Music
    "dance": "it reacts to music",
    "music_nod": "music: it nods its head in rhythm, and only really dances if you tell it to \"danse\"",
    # Initiative
    "comments": "it comments on its own when the scene changes",
    "alien_descriptions": "a new thing: it describes it like an alien engineer (\"hairy biological "
                             "machine\"), at most one line in five, and keeps the name it gave it",
    "new_topic": "its spontaneous comments avoid what it already talked about (otherwise it loops on the tripod)",
    "scan": "it turns on its own to look elsewhere when no one is talking",
    "look_around": "it looks around on its own when no one is talking to it",
    "impatience": "it gets impatient when ignored for a long time",
    "wait": "\"wait, I'll be back\": it stays quiet until you return, then greets you",
    "curiosity": "it goes to look at a new object in the room on its own",
    # Requests
    "timer": "\"remind me in 10 minutes to...\": it warns you at the time, and insists once",
    "photo": "\"take my photo\": three, two, one, click (RockyVideos\\photos)",
    "adjustable_voice": "\"speak louder / slower\": the volume and pace of its voice",
    "checked_voice": "the end of each sentence is checked by Whisper: invented syllables are cut",
    "time": "it knows the time and date when you bring it up",
    "look_at_someone": "\"look at Alice\": it turns to her (a known face) and talks to her",
    "hide_and_seek": "hide and seek: it counts to ten with its eyes closed, then looks for you",
    "face_on_request": "\"make your bored face\": the expression and posture asked for",
    # Listening
    "known_voice": "it recognizes your voice: when it's not you speaking, it knows",
    # Objects
    "object_photos": "it keeps a photo of objects you show it, to find them again",
    "go_to": "\"go to the water bottle\": it walks to it (otherwise it only looks for it)",
}


def parse(text):
    """Texte de features.txt -> (noms coupes, noms inconnus)."""
    off, unknown = set(), []
    for line in text.splitlines():
        line = line.split("#", 1)[0].strip()
        if "=" not in line:
            continue
        name, value = (s.strip().lower() for s in line.split("=", 1))
        if name not in FEATURES:
            unknown.append(name)
        elif value in ("off", "non", "0", "false"):
            off.add(name)
    return off, unknown


class Features:
    def __init__(self, path=FEATURES_PATH, off=()):
        self.off, self.unknown = set(), []
        try:
            with open(path, encoding="utf-8") as f:
                self.off, self.unknown = parse(f.read())
        except OSError:
            pass
        for name in off:
            name = name.strip().lower()
            if name in FEATURES:
                self.off.add(name)
            elif name:
                self.unknown.append(name)

    def on(self, name):
        if name not in FEATURES:
            raise KeyError(name)   # typo in the code
        return name not in self.off

    def summary(self):
        return ", ".join(sorted(self.off)) or "none"
