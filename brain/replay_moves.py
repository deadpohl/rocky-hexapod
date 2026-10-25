# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
replay_moves.py -- Replays offline the decisions of a movement recorded by
rocky_voice.py (logs/moves/<date>_<behavior>/): each image is sent again to
the LLM with the CURRENT prompts of rocky_moves.py, and compared with what it
decided at the time. Used to tune a prompt (or compare two models) on real
robot images, without the robot.

Text and images only: no sound, no movement.

Usage:
    .venv-tts\\Scripts\\python replay_moves.py                    # latest recording
    .venv-tts\\Scripts\\python replay_moves.py logs\\moves\\20261007-1530_explore --model qwen3-vl:8b-instruct
    .venv-tts\\Scripts\\python replay_moves.py --truth            # with your corrections (truth.json)

truth.json (optional, in the recording folder): what the answer SHOULD have
been, e.g. {"003": "clear", "007": "left"} -> accuracy score.
"""
import argparse
import base64
import glob
import json
import os
import re

import requests

import rocky_moves as moves

# No voice_core import: it loads torch and XTTS (slow), not needed here.
OLLAMA_URL = "http://127.0.0.1:11434/api/chat"
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
_TAG = re.compile(r"[\[(]\s*([A-Za-z_]+)\s*:\s*([^\])]*?)\s*[\])]")
PROMPTS = {"explore": ("path", moves.EXPLORE_PROMPT), "come": ("friend", moves.COME_PROMPT),
           "follow": ("friend", moves.FOLLOW_PROMPT)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run", nargs="?", default=None, help="recording folder (default: the latest)")
    ap.add_argument("--model", default="gemma4-12b-nodraft")
    ap.add_argument("--repeats", type=int, default=1)
    ap.add_argument("--truth", action="store_true", help="also compare with truth.json")
    args = ap.parse_args()

    run = args.run or max(glob.glob(os.path.join(SCRIPT_DIR, "logs", "moves", "*")), key=os.path.getmtime)
    behavior = os.path.basename(run.rstrip("\\/")).rsplit("_", 1)[-1]
    tag, prompt = PROMPTS[behavior]
    # Same system prompt as in real use: neutral vision module for come/follow
    system = moves.VISION_SYSTEM if behavior in ("come", "follow") else "".join(
        open(os.path.join(SCRIPT_DIR, p), encoding="utf-8").read() + "\n\n"
        for p in ("system_prompt.txt", "system_prompt_body.txt")).strip()
    truth = {}
    if args.truth and os.path.exists(os.path.join(run, "truth.json")):
        truth = json.load(open(os.path.join(run, "truth.json"), encoding="utf-8"))
    think = {"think": False} if args.model.startswith(("qwen3", "gemma4")) else {}

    print(f"{run} ({behavior}) -- {args.model}")
    same = total = right = judged = 0
    for line in open(os.path.join(run, "steps.jsonl"), encoding="utf-8"):
        step = json.loads(line)
        img = base64.b64encode(open(os.path.join(run, step["image"]), "rb").read()).decode()
        before = step["tags"].get(tag, "-")
        for _ in range(args.repeats):
            tags = {}
            r = requests.post(OLLAMA_URL, json={
                "model": args.model, "stream": False, "keep_alive": "2m", **think,
                "messages": [{"role": "system", "content": system},
                             {"role": "user", "content": prompt, "images": [img]}],
                "options": {"num_ctx": 4096, "temperature": 0.3, "num_predict": 60}}, timeout=120).json()
            content = r["message"]["content"]
            for m in _TAG.finditer(content):
                tags[m.group(1).lower()] = m.group(2).strip().lower()
            text = _TAG.sub(" ", content)
            now = tags.get(tag, "-")
            total += 1
            same += now == before
            want = truth.get(step["image"][:3])
            mark = ""
            if want:
                judged += 1
                right += now == want
                mark = "  OK" if now == want else f"  WRONG (expected {want})"
            print(f"  {step['image']}  at the time: {before:7s} now: {now:7s}{mark}  {text.strip()[:60]}")
    print(f"same as at the time: {same}/{total}" + (f" | correct: {right}/{judged}" if judged else ""))


if __name__ == "__main__":
    main()
