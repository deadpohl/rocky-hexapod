# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
rocky_chat.py -- Text-mode test of the "Rocky" personality (Project Hail
Mary) with visual input from the webcam, on a local Ollama model
(qwen2.5vl:7b by default). The first building block of the hexapod's
off-board PC "brain": no audio (STT/TTS), just text + vision to validate the
personality.

Usage:
    python rocky_chat.py
    python rocky_chat.py --model llama3.2-vision:11b
    python rocky_chat.py --no-cam          # disables the webcam (text only)

Commands during the session:
    /cam       toggles sending the webcam image with each message
    /snap      forces an immediate capture (sent with the next message)
    /reset     clears the conversation history (keeps the system prompt)
    /quit      quits
"""
import argparse
import base64
import json
import os

import requests

try:
    import cv2
except ImportError:
    cv2 = None

# 127.0.0.1 and not localhost: on Windows, localhost tries IPv6 (::1) first
# while Ollama only listens on IPv4 -- ~2s lost on every request.
OLLAMA_URL = "http://127.0.0.1:11434/api/chat"
SYSTEM_PROMPT_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "system_prompt.txt")


def load_system_prompt():
    with open(SYSTEM_PROMPT_PATH, "r", encoding="utf-8") as f:
        return f.read()


class Webcam:
    def __init__(self, index=0):
        self.cap = None
        self.index = index

    def open(self):
        if cv2 is None:
            print("[cam] opencv-python not installed -- webcam disabled.")
            return False
        self.cap = cv2.VideoCapture(self.index, cv2.CAP_DSHOW)
        if not self.cap.isOpened():
            print(f"[cam] cannot open the webcam (index {self.index}).")
            self.cap = None
            return False
        return True

    def capture_b64(self):
        if self.cap is None:
            return None
        # Empty the driver's internal buffer (a few frames behind live,
        # common on Windows/DirectShow) -- otherwise the capture can return
        # an image from 1-2s ago (seen in a real test: the frame still showed
        # the person just before they raised an object). BUFFERSIZE=1 is not
        # reliable on all backends, so drain explicitly instead.
        ok, frame = False, None
        for _ in range(5):
            ok, frame = self.cap.read()
        if not ok:
            print("[cam] capture failed.")
            return None
        ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
        if not ok:
            return None
        return base64.b64encode(buf.tobytes()).decode("ascii")

    def close(self):
        if self.cap is not None:
            self.cap.release()


def chat(model, messages):
    """Calls the Ollama API in streaming mode (/api/chat), prints as it
    goes, returns the full text of the reply.

    IMPORTANT: `messages` must contain ONE image at most (on the last user
    message) -- sending several images accumulated in the history crashes
    some vision models served by Ollama (400 Bad Request from the server,
    seen in a real test). The caller must purge the `images` of earlier
    messages before calling chat().

    repeat_penalty slightly raised (1.15, Ollama default 1.1): the model
    repeated its own previous lines almost word for word from one turn to
    the next. 1.3 fixes the repetition but sends the model into long
    out-of-character rants (emojis, hashtags, several paragraphs) to avoid
    any repeated word; 1.15 + a bounded num_predict meets both constraints
    (Rocky = short sentences)."""
    options = {"repeat_penalty": 1.15, "repeat_last_n": 64, "temperature": 0.8, "num_predict": 80}
    resp = requests.post(OLLAMA_URL, json={"model": model, "messages": messages, "stream": True,
                                            "options": options}, stream=True)
    if not resp.ok:
        detail = ""
        try:
            detail = resp.json().get("error", "")
        except ValueError:
            detail = resp.text[:300]
        raise RuntimeError(f"Ollama refused the request ({resp.status_code}): {detail}")
    full = ""
    for line in resp.iter_lines():
        if not line:
            continue
        chunk = json.loads(line)
        piece = chunk.get("message", {}).get("content", "")
        full += piece
        print(piece, end="", flush=True)
        if chunk.get("done"):
            break
    print()
    return full


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="qwen2.5vl:7b")
    ap.add_argument("--no-cam", action="store_true")
    ap.add_argument("--cam-index", type=int, default=0)
    args = ap.parse_args()

    system_prompt = load_system_prompt()
    messages = [{"role": "system", "content": system_prompt}]

    cam = None
    cam_on = not args.no_cam
    if cam_on:
        cam = Webcam(args.cam_index)
        cam_on = cam.open()

    print(f"=== Rocky ({args.model}) === camera {'ON' if cam_on else 'OFF'} "
          f"-- commands: /cam /snap /reset /quit\n")

    pending_image = None  # image captured with /snap, sent with the NEXT message

    while True:
        try:
            user_input = input("You: ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not user_input:
            continue
        if user_input == "/quit":
            break
        if user_input == "/cam":
            cam_on = not cam_on
            print(f"[cam] {'ON' if cam_on else 'OFF'}")
            continue
        if user_input == "/snap":
            if cam is not None:
                pending_image = cam.capture_b64()
                print("[cam] image captured, it will be sent with the next message.")
            continue
        if user_input == "/reset":
            messages = [{"role": "system", "content": system_prompt}]
            print("[reset] history cleared.")
            continue

        user_msg = {"role": "user", "content": user_input}
        image_b64 = pending_image
        pending_image = None
        if image_b64 is None and cam_on and cam is not None:
            image_b64 = cam.capture_b64()
        if image_b64:
            user_msg["images"] = [image_b64]

        messages.append(user_msg)
        print("Rocky: ", end="", flush=True)
        try:
            reply = chat(args.model, messages)
        except requests.exceptions.ConnectionError:
            print("\n[erreur] Ollama is not responding -- check that it is running "
                  "(icon in the taskbar, or `ollama serve`).")
            messages.pop()
            continue
        except RuntimeError as e:
            print(f"\n[erreur] {e}")
            messages.pop()
            continue
        messages.append({"role": "assistant", "content": reply})
        # Purge the image from the history once the reply is received --
        # NEVER send it again on the following turns (see chat()'s docstring).
        user_msg.pop("images", None)

    if cam is not None:
        cam.close()


if __name__ == "__main__":
    main()
