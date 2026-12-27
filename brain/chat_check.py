# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
chat_check.py -- Test bench for Rocky's conversation, text only: show it
images and feed it lines (a scenario), and read what it would have said.
Used to tune the prompt and the filters without the robot, and to compare
before/after a change.

Same chain as rocky_voice.reply(): system prompt (+ French, + body, +
memory), model, instructions (wake, initiative, boredom), Rocky rewrite,
filters (repeats, questions), retry if everything was already said. The
body is blank (RockyBody without a robot, simulated clock: ~15s per turn)
so that gesture time limits apply as they would in real use.

NO sound, NO movement, nothing is written to Rocky's memory.

Usage:
    .venv-tts\\Scripts\\python chat_check.py --fetch                       # downloads the images
    .venv-tts\\Scripts\\python chat_check.py chat_scenarios\\creatures.json  # French and English
    .venv-tts\\Scripts\\python chat_check.py chat_scenarios\\gestes.json --mode fr --repeat 3

Scenario: list of turns {"who": "toi"|"eveil"|"initiative"|"ennui"|"musique",
"text": your line (who = toi), "image": name in chat_scenarios/images.json,
"voix": "autre" or a name if it's not you speaking (see voice_id.note)}.
Transcripts: logs/chat_check/.
"""
import argparse
import base64
import collections
import json
import os
import queue
import re
import sys
import time

import cv2
import requests

import faces
import llm
import rocky_moves as moves
import rocky_voice as rv
import understand
import voice_core as vc
import voice_id
from hexapod_link import HexapodLink
from memory import RockyMemory
from rocky_body import RockyBody
from rocky_speak import (FRENCH_OVERRIDE, drop_repeats, drop_stale, history_text, is_retake, limit_emphasis,
                         one_question, rhymes_with_bien, rocky_line)

SCENARIO_DIR = os.path.join(vc.SCRIPT_DIR, "chat_scenarios")
IMAGES_DIR = os.path.join(SCENARIO_DIR, "images")
OUT_DIR = os.path.join(vc.SCRIPT_DIR, "logs", "chat_check")
SECONDS_PER_TURN = 15.0
REASON_TOKENS = 200   # --thought reason: about 7 s at 30 tokens/s
PROMPTS = {"eveil": rv.WAKE_PROMPT, "initiative": rv.IDLE_PROMPT,
           "ennui": rv.BORED_PROMPT.format(emote=" Start with [emote: impatient] (you tap your foot)."),
           "musique": rv.MUSIC_END_PROMPT.format(what="danced to it with your robot body", seconds=40)}


def load_images():
    with open(os.path.join(SCENARIO_DIR, "images.json"), encoding="utf-8") as f:
        return json.load(f)


def image_path(spec, name):
    """Scenario image: a downloaded Wikimedia photo (--fetch), or a local
    robot image (path relative to rocky/, e.g. logs/moves/...)."""
    if "path" in spec:
        return os.path.join(vc.SCRIPT_DIR, spec["path"])
    return os.path.join(IMAGES_DIR, name + ".jpg")


def fetch(images):
    os.makedirs(IMAGES_DIR, exist_ok=True)
    for name, spec in images.items():
        dest = image_path(spec, name)
        if "commons" not in spec or os.path.exists(dest):
            continue
        url = ("https://commons.wikimedia.org/wiki/Special:FilePath/"
               + requests.utils.quote(spec["commons"]) + "?width=640")
        r = requests.get(url, headers={"User-Agent": "RockyChatCheck/1.0 (personal robot project)"}, timeout=60)
        if r.status_code != 200:
            print(f"  {name}: failed {r.status_code} ({spec['commons']})")
            continue
        with open(dest, "wb") as f:
            f.write(r.content)
        if spec.get("flip"):   # left/right mirror (e.g. a finger pointing the other way)
            cv2.imwrite(dest, cv2.flip(cv2.imread(dest), 1))
        print(f"  {name}: ok")


def jpeg_b64(path, max_side=640):
    """Same as camera.Camera.jpeg_b64: 640px max, JPEG quality 85."""
    f = cv2.imread(path)
    h, w = f.shape[:2]
    s = max_side / max(h, w)
    if s < 1:
        f = cv2.resize(f, (int(w * s), int(h * s)), interpolation=cv2.INTER_AREA)
    return base64.b64encode(cv2.imencode(".jpg", f, [cv2.IMWRITE_JPEG_QUALITY, 85])[1].tobytes()).decode()


def run(scenario, images, lang, model, out, asked_only=False, thought="none"):
    system = open(rv.SYSTEM_PROMPT_PATH, encoding="utf-8").read()
    if lang == "fr":
        system += "\n\n" + FRENCH_OVERRIDE
    system += "\n\n" + open(rv.BODY_PROMPT_PATH, encoding="utf-8").read()
    system += "\n\n" + RockyMemory().prompt_section()
    messages = [{"role": "system", "content": system}]
    # Faces: same as rocky_voice (read only, nothing is learned here)
    book = faces.FaceBook() if faces.available() else None
    names = [m.group(1) for f in RockyMemory().facts for m in [re.search(r"Friend's name is (\w+)", f["fact"])] if m]
    friend = names[-1] if names else None
    extra = {"think": False} if llm.thinks(model) else None
    if thought == "reason":
        extra = {"think_tokens": REASON_TOKENS}
    options = {"num_ctx": 4096}
    recent = collections.deque(maxlen=rv.RECENT_REPLIES)
    since_q = rv.QUESTION_EVERY
    since_wtf = rv.WTF_EVERY
    t = [1000.0]
    body = RockyBody(HexapodLink(None, log=lambda *_: None), log=lambda *_: None, clock=lambda: t[0])
    body.queue = queue.Queue()   # the body thread stays on the old queue: nothing is executed

    alter_ego = False   # "real Rocky" (as in rocky_voice: your words turn it on and off)
    for turn in scenario:
        who, image = turn["who"], turn.get("image")
        if asked_only and who == "toi" and not understand.wants_view(turn["text"]):
            image = None   # same as rocky_voice --vision asked
        content = turn["text"] if who == "toi" else PROMPTS[who]
        out(f"\n[{who}]" + (f" (image: {image})" if image else "") + (f" {content}" if who == "toi" else ""))
        msg = {"role": "user", "content": content}
        if who == "toi" and turn.get("voix"):
            # Same as rocky_voice.voice_check: "autre" (unknown voice) or a known voice's name
            v = turn["voix"]
            msg["content"] += voice_id.note(None if v == "autre" else v, 0.0 if v == "autre" else 0.9, friend)
            out(f"  voice: {v}")
        retake = who == "toi" and is_retake(content, [history_text(m["content"]) for m in messages[-12:]
                                                      if m["role"] == "user" and not m["content"].startswith("(")])
        if retake:
            msg["content"] += rv.RETAKE_NOTE   # same as rocky_voice: the same question asked again, no repeat filter
            out("  (same question asked again: new take)")
        wtf_sent = False
        if image:
            msg["images"] = [jpeg_b64(image_path(images[image], image))]
            if who == "toi" and not alter_ego:
                msg["content"] += rv.VIEW_NOTE
                if rv.asks_what_held(content):
                    msg["content"] += rv.HOLD_NOTE
            # Same as rocky_voice: offbeat description allowed (you point, or it comments on its own)
            wtf_sent = since_wtf >= rv.WTF_EVERY and (who == "initiative" or (who == "toi" and rv.wants_wtf(content)))
            if wtf_sent:
                msg["content"] += rv.WTF_NOTE.format(examples=rv.WTF_EXAMPLES["fr" if lang == "fr" else "en"])
                out("  (offbeat description allowed)")
            if book:
                note = book.note(book.scan(cv2.imread(image_path(images[image], image))), friend)
                msg["content"] += note
                if note:
                    out(f"  faces:{note}")
        deep = understand.thought_note(content, "longer" if thought == "reason" else thought) \
            if thought != "none" and who == "toi" else ""
        if deep:
            msg["content"] += deep
            out("  (deserves thought: " + ("plan" if deep == understand.PLAN_NOTE else "longer") + ")")
        max_chars, opts = (rv.LONG_CHARS, {**options, "num_predict": rv.LONG_TOKENS}) if deep else (200, options)
        if deep == understand.PLAN_NOTE:
            opts["temperature"] = understand.PLAN_TEMPERATURE
        messages.append(msg)
        rv.trim_history(messages)
        tags, accepted = [], []
        # Same as rocky_voice: when you show it where to look, its [look] waits for your finger
        defer_look = who == "toi" and image and moves.wants_finger(content, moves.move_from_words(content, False))

        def on_tag(name, value):
            tags.append(f"[{name}: {value.strip()}]")
            if name == "look" and defer_look:
                return
            if name in ("point", "emote", "look") and body.handle_tag(name, value):
                accepted.append(name)

        allow_q = since_q >= rv.QUESTION_EVERY or who in ("ennui", "musique") or content.endswith(rv.DUMB_NOTE)
        t0, first_s = time.time(), None
        for attempt in range(2):
            said, raw, asked = [], [], False
            for s in vc.stream_sentences(model, messages, 8, max_chars, min_chars=50, first_min_chars=rv.FIRST_MIN_CHARS,
                                         extra=extra, options=opts,
                                         on_tag=on_tag):
                raw.append(s)
                first_s = first_s or time.time() - t0
                past = [] if retake else list(recent)   # same as rocky_voice.speech_filter(repeats=...)
                o = limit_emphasis(rocky_line(s, True, lang), past, said, rhyme=rhymes_with_bien(friend))
                if who == "toi" and understand.is_question(content):
                    past = []   # same as rocky_voice.speech_filter(answering=...)
                o = drop_repeats(o, past + said)
                o = drop_stale(o, past, said)
                o, asked = one_question(o, asked, allow_q or ("point" in accepted and since_q >= 1), bool(said))
                if o:
                    said.append(o)
            out(f"  raw LLM: {' '.join(raw)}")
            if said or who != "toi" or attempt:
                break
            out("  (everything was already said: it rephrases)")
            msg["content"] += rv.REPEAT_NOTE
        for tag in tags:   # same as rocky_voice.on_tag
            if tag.startswith("[voice: "):
                accepted.append("voice set" if who == "toi" and moves.voice_plausible(content)
                                else "voice ignored (guard)")
            elif tag.startswith("[timer: "):
                accepted.append("timer" if who == "toi" and (tag[8:].startswith(("cancel", "stop"))
                                                                 or moves.timer_plausible(content))
                                else "timer ignored (guard)")
            elif tag.startswith("[photo: "):
                accepted.append("photo" if who == "toi" and moves.photo_plausible(content)
                                else "photo ignored (guard)")
            elif tag.startswith("[look_at: "):
                accepted.append("turns toward " + tag[10:-1] if who == "toi" and moves.name_in_words(tag[10:-1], content)
                                else "look ignored (guard)")
        if "[move: wait]" in tags:   # same as rocky_voice.on_tag
            accepted.append("it waits" if who == "toi" and moves.wait_plausible(content)
                            else "wait ignored (guard)")
        if "[gesture: thumbs_up]" in tags:
            accepted.append("thumbs up: body nods")
        if who == "toi" and image and "emote" not in accepted and moves.wants_wave_check(content):
            # Same as rocky_voice: a separate question to the vision module (rocky_moves.WAVE_PROMPT)
            wmsgs = [{"role": "system", "content": moves.VISION_SYSTEM},
                     {"role": "user", "content": moves.WAVE_PROMPT, "images": msg["images"]}]
            wave = moves.parse_wave(llm.chat(model, wmsgs, {**options, "temperature": 0.0, "num_predict": 8}, extra,
                                             timeout=30))
            accepted.append("wave seen: waves back" if wave else "no wave seen")
        move = next((t[7:-1] for t in tags if t.startswith("[move: ")), None) \
            or (moves.move_from_words(content, False) if who == "toi" else None)
        if who == "toi" and image and moves.wants_finger(content, move):
            # Same as rocky_voice.handle_gesture: a separate question to the neutral vision module
            ftags = {}
            msgs = [{"role": "system", "content": moves.VISION_SYSTEM},
                    {"role": "user", "content": moves.FINGER_PROMPT, "images": msg["images"]}]
            for _ in vc.stream_sentences(model, msgs, 1, 40, min_chars=0, extra=extra,
                                         options={**options, "temperature": 0.3, "num_predict": 20},
                                         on_tag=lambda n, v: ftags.__setitem__(n, v.strip().lower())):
                pass
            side = moves.finger_side(ftags)
            if side:
                accepted.append(f"finger pointing {side}: " + ("looks around starting that way"
                                                             if move == "look_around" else "turns that way"))
            else:
                accepted.append("no finger pointing seen")
        if first_s:
            out(f"  first sentence after {first_s:.1f}s, reply complete after {time.time() - t0:.1f}s")
        if tags or accepted:
            out(f"  commands: {' '.join(tags) or '-'}" + (f"  -> {', '.join(accepted)}" if accepted else ""))
        text = " ".join(said)
        out(f"  ROCKY    : {text or '(silence)'}")
        if said:
            messages.append({"role": "assistant", "content": text})
            since_q = 0 if any("?" in s for s in said) else since_q + 1
            # Same as rocky_voice: the instruction sent resets the counter, tag or not
            since_wtf = 0 if wtf_sent or any(tag.startswith("[coin: ") for tag in tags) else since_wtf + 1
            recent.append(text)
        else:
            messages.pop()
        body.end_reply()
        t[0] += SECONDS_PER_TURN


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("scenario", nargs="?", default=None)
    ap.add_argument("--mode", choices=["fr", "en", "both"], default="both", help="Rocky's language")
    ap.add_argument("--model", default=vc.accel.MAC_LLM if vc.accel.IS_MAC else "gemma4-12b-nodraft",
                    type=lambda name: vc.accel.MAC_SIZES.get(name, name))
    ap.add_argument("--repeat", type=int, default=1, help="replay N times (the LLM varies from one run to the next)")
    ap.add_argument("--vision", choices=["asked", "always"], default="asked" if vc.accel.IS_MAC else "always",
                    help="asked: a line gets its image only if its words need it (like rocky_voice)")
    ap.add_argument("--thought", choices=["none", "auto", "longer", "plan", "reason"],
                    default="auto" if vc.accel.IS_MAC else "none",
                    help="for the lines that deserve it (understand.needs_thought): a longer reply, a short silent plan "
                         "before it, auto (like rocky_voice: a plan for calculations only), or the model's own "
                         "reasoning mode (on for every line)")
    ap.add_argument("--no-images", action="store_true", help="same lines, without the images (does the image mislead it?)")
    ap.add_argument("--fetch", action="store_true", help="download the scenarios' Wikimedia images")
    ap.add_argument("--llm", choices=["ollama", "llamacpp"], default="llamacpp", help="see llm.py (llamacpp: like Rocky)")
    args = ap.parse_args()
    images = load_images()
    if args.fetch:
        fetch(images)
        if not args.scenario:
            return
    with open(args.scenario, encoding="utf-8-sig") as f:
        scenario = json.load(f)
    if args.no_images:
        for turn in scenario:
            turn.pop("image", None)
    missing = sorted({t["image"] for t in scenario if t.get("image")
                      and not os.path.exists(image_path(images[t["image"]], t["image"]))})
    if missing:
        sys.exit(f"missing images: {', '.join(missing)} (--fetch, or robot images absent from this PC)")
    os.makedirs(OUT_DIR, exist_ok=True)
    name = os.path.splitext(os.path.basename(args.scenario))[0]
    server = None
    if args.llm == "llamacpp":
        llm.configure("llamacpp")
        server = llm.LlamaServer(args.model)
    try:
        run_all(args, scenario, images, name)
    finally:
        if server:
            server.stop()


def run_all(args, scenario, images, name):
    for lang in (("fr", "en") if args.mode == "both" else (args.mode,)):
        for k in range(args.repeat):
            path = os.path.join(OUT_DIR, f"{time.strftime('%Y%m%d-%H%M%S')}_{name}_{lang}_{k + 1}.txt")
            with open(path, "w", encoding="utf-8") as f:
                def out(line):
                    print(line)
                    f.write(line + "\n")
                    f.flush()
                out(f"=== {name} -- Rocky in {lang} -- {args.model} ({args.llm}) "
                    f"-- thought: {args.thought} -- run {k + 1}/{args.repeat}")
                run(scenario, images, lang, args.model, out, args.vision == "asked", args.thought)
            print(f"-> {path}")


if __name__ == "__main__":
    main()
