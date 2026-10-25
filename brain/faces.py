# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
faces.py -- Rocky recognizes the faces it knows: you, then whoever is shown
to it. Without this, it guessed from its written memory ("short hair") and
often mistook the person in view for you.

Two small OpenCV models (opencv_zoo), on the CPU, a few ms per image: YuNet
(finds faces) and SFace (a face embedding, compared to the saved ones).
Everything stays on the PC: models in models/, embeddings in
memory/faces.json (personal, never versioned).

Usage:
    .venv-tts\\Scripts\\python faces.py --fetch                      # download the 2 models (~40 MB)
    .venv-tts\\Scripts\\python faces.py enroll Alice photo1.jpg video.mp4 ...
    .venv-tts\\Scripts\\python faces.py who photo.jpg                # who is in this image?
    .venv-tts\\Scripts\\python faces.py list
    .venv-tts\\Scripts\\python faces.py forget Alice

A video is sampled (one frame every 0.5 s); only the largest face in each
frame is used: only use this with images where the enrolled person is the
only one (or the closest).
"""
import argparse
import json
import os
import re
import sys
import threading

import cv2
import numpy as np

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
MODELS_DIR = os.path.join(SCRIPT_DIR, "models")
FACES_PATH = os.path.join(SCRIPT_DIR, "memory", "faces.json")
ZOO = "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/"
DETECTOR = ("face_detection_yunet_2023mar.onnx", ZOO + "face_detection_yunet/face_detection_yunet_2023mar.onnx")
RECOGNIZER = ("face_recognition_sface_2021dec.onnx",
              ZOO + "face_recognition_sface/face_recognition_sface_2021dec.onnx")
# SFace cosine similarity. 0.363 (OpenCV's recommended threshold) let the
# user's neighbor pass for the user (0.39); measured on 76 faces from the
# robot's videos: the user 0.42-0.81, the neighbor 0.30 at most except one
# profile shot at 0.39.
SAME_PERSON = 0.42
# Below this, the embedding is not reliable. Was 40 with the old camera;
# with the wide angle lens, a face at ~1.5 m is only ~36 px: the user,
# detected at 0.91, was ignored and so never recognized.
MIN_FACE_PX = 24
# 0.8 missed the user face-on at ~2 m (detected at 0.64-0.78, causing a
# looping "new human" comment). At 0.6, over 122 images from movement logs:
# 5 more faces of the user caught, no false detections (only 2 faces cut
# off by the edge, unknown).
DETECT_SCORE = 0.6
# Between UNSURE and SAME_PERSON: blurry or angled face, unsure (the user
# blurred in motion: 0.33-0.41; their neighbor: 0.30-0.39). Below this:
# unknown.
UNSURE = 0.30
FRIEND_MARGIN = 0.12   # uncertain face kept as you if it beats the others by at least this (see friend_face)
FRIEND_RECENT_S = 180.0  # recognized less than this ago: the human in view is probably still them
LONE_FACE_RECENT_S = 60.0  # ... even a single "never seen" face (blurry image, seen from below), see note
MAX_PER_PERSON = 40      # embeddings kept per person (the most recent ones)
# A name in a memory: "is named Zoe", "s'appelle Zoe", but also what the LLM
# actually writes ("The user's neighbor is Zoe", "... is Zoe, the neighbor").
_NAMED = re.compile(r"\b(?:named|called|name is|s'appelle|nommée?|prénom est|is|est)\s+([A-ZÀ-Ý][\w-]+)")
# ... and only if the memory is about a human (not "a cat named Pixel" while
# an unknown person is in view).
_HUMAN_WORDS = ("human", "humain", "child", "enfant", "daughter", "fille", "son ", "fils", "girl", "boy",
                "garçon", "woman", "femme", "man ", "homme", "wife", "husband", "mari", "person", "personne",
                "visitor", "visiteur", "neighbor", "voisin", "kid", "baby", "bébé", "mother", "mère", "father",
                "père", "brother", "frère", "sister", "sœur", "soeur")
_ANIMAL_WORDS = ("cat", "chat", "dog", "chien", "fish", "poisson", "bird", "oiseau", "hamster", "rabbit",
                 "lapin", "pet ", "animal", "plant", "plante")


def fetch():
    import requests
    os.makedirs(MODELS_DIR, exist_ok=True)
    for name, url in (DETECTOR, RECOGNIZER):
        path = os.path.join(MODELS_DIR, name)
        if os.path.exists(path):
            continue
        r = requests.get(url, timeout=120)
        r.raise_for_status()
        with open(path, "wb") as f:
            f.write(r.content)
        print(f"  {name}: {len(r.content) // 1024} KB")


def available():
    return all(os.path.exists(os.path.join(MODELS_DIR, n)) for n, _ in (DETECTOR, RECOGNIZER))


class FaceBook:
    def __init__(self, path=FACES_PATH):
        self.path = path
        self.detector = cv2.FaceDetectorYN.create(os.path.join(MODELS_DIR, DETECTOR[0]), "", (320, 320),
                                                  DETECT_SCORE)
        self.recognizer = cv2.FaceRecognizerSF.create(os.path.join(MODELS_DIR, RECOGNIZER[0]), "")
        # Response, behaviors and "look at me" use this from different
        # threads: without a lock, cv2.error (buf.shape() == m.shape()) and
        # "look at me" died without moving.
        self._lock = threading.Lock()
        self.people = {}
        try:
            with open(path, encoding="utf-8") as f:
                self.people = {n: [np.array(e, np.float32) for e in es] for n, es in json.load(f).items()}
        except (OSError, ValueError):
            pass

    def boxes(self, frame):
        """Faces found, without embeddings (fast, for gaze tracking): list of
        x,y,w,h boxes, largest first."""
        return [d[0] for d in self.detect(frame)]

    def detect(self, frame):
        """Like boxes(), with eyes and nose: list of (box, (eye, eye), nose),
        each point in (x, y) pixels (head tilt and turn, see gaze.eye_roll
        and gaze.head_turn)."""
        h, w = frame.shape[:2]
        with self._lock:
            self.detector.setInputSize((w, h))
            _, found = self.detector.detect(frame)
        out = [(tuple(int(v) for v in f[:4]), ((float(f[4]), float(f[5])), (float(f[6]), float(f[7]))),
                (float(f[8]), float(f[9])))
               for f in (found if found is not None else []) if min(f[2], f[3]) >= MIN_FACE_PX]
        return sorted(out, key=lambda x: -x[0][2] * x[0][3])

    def faces(self, frame):
        """Faces found: list of (x,y,w,h box, embedding), largest first."""
        h, w = frame.shape[:2]
        out = []
        with self._lock:
            self.detector.setInputSize((w, h))
            _, found = self.detector.detect(frame)
            for f in (found if found is not None else []):
                if min(f[2], f[3]) < MIN_FACE_PX:
                    continue
                aligned = self.recognizer.alignCrop(frame, f)
                out.append((tuple(int(v) for v in f[:4]), self.recognizer.feature(aligned).flatten()))
        return sorted(out, key=lambda x: -x[0][2] * x[0][3])

    def identify(self, emb):
        """(name, score) of the closest person, name None if nobody matches."""
        best, best_score = None, 0.0
        with self._lock:
            for name, embs in list(self.people.items()):
                score = max(self.recognizer.match(emb.reshape(1, -1), e.reshape(1, -1),
                                                  cv2.FaceRecognizerSF_FR_COSINE) for e in embs)
                if score > best_score:
                    best, best_score = name, score
        return (best, best_score) if best_score >= SAME_PERSON else (None, best_score)

    def scan(self, frame):
        """[(name or None, score, box, embedding)] for each face in the image."""
        return [(*self.identify(emb), box, emb) for box, emb in self.faces(frame)]

    def who(self, frame):
        """[(name or None, score, box)] for each face in the image."""
        return [s[:3] for s in self.scan(frame)]

    @staticmethod
    def note(seen, friend=None, friend_ago=None):
        """Sentence for the LLM from scan(). friend: your first name (your face
        is then called "your friend"); friend_ago: seconds since you were last
        recognized (None: not recently).

        With no face detected (profile, back turned, too far) nothing used to
        be said, and the LLM kept calling the user "new human". So the module
        always says what it knows, including "I don't know"."""
        recent = (f"your friend {friend} was recognized {friend_ago:.0f} seconds ago"
                  if friend and friend_ago is not None and friend_ago < FRIEND_RECENT_S else None)
        if not seen:
            if recent:
                return (f" (Face recognition: no clear face right now; {recent}, so a human you see is most likely "
                        f"still {friend}.)")
            return " (Face recognition: no clear face right now: you cannot tell who a human in view is.)"
        parts = []
        for name in dict.fromkeys(s[0] for s in seen if s[0]):
            parts.append(f"{name} (your friend)" if friend and name.lower() == friend.lower() else name)
        unsure = sum(1 for s in seen if s[0] is None and s[1] >= UNSURE)
        unknown = sum(1 for s in seen if s[0] is None and s[1] < UNSURE)
        if unknown == 1 and len(seen) == 1 and friend and friend_ago is not None and friend_ago < LONE_FACE_RECENT_S:
            # Only face, "never seen", while you were recognized moments ago:
            # most likely you on a bad frame (seen: 0.27 on one frame,
            # 0.68-0.73 just before and after, and Rocky said "new human").
            unsure, unknown = 1, 0
        if unsure:
            parts.append(("one face" if unsure == 1 else f"{unsure} faces") + " too blurry or turned to recognize"
                         + (f" ({recent})" if recent else ""))
        if unknown:
            parts.append("one human you have never seen" if unknown == 1 else f"{unknown} humans you have never seen")
        return " (Face recognition: " + ", ".join(parts) + ".)"

    @staticmethod
    def friend_face(seen, friend):
        """Box of your face among scan(), or None. Recognized: the largest.
        Otherwise the only unsure face (>= UNSURE) that clearly stands out
        from the others (FRIEND_MARGIN). Real case: on "follow me" you were at
        the edge of the image (0.39) and another person in the center (0.20);
        the vision module picked the other person and Rocky walked to them."""
        if not friend or not seen:
            return None
        mine = [s for s in seen if s[0] and s[0].lower() == friend.lower()]
        if mine:
            return max(mine, key=lambda s: s[2][2])[2]
        unsure = sorted((s for s in seen if s[0] is None), key=lambda s: -s[1])
        # (a face recognized under another name is not you: not compared)
        if unsure and unsure[0][1] >= UNSURE and all(unsure[0][1] - s[1] >= FRIEND_MARGIN for s in unsure[1:]):
            return unsure[0][2]
        return None

    def learn_from_memory(self, fact, seen):
        """Rocky just remembered a name ("[remember: The child is named Zoe]")
        and ONE unknown face is in the image: it is most likely that person,
        so Rocky learns the face. Returns the learned name, or None."""
        unknown = [s for s in seen if s[0] is None]
        low = fact.lower() + " "
        if len(unknown) != 1 or not any(w in low for w in _HUMAN_WORDS) or any(w in low for w in _ANIMAL_WORDS):
            return None
        known = {n.lower() for n in self.people} | {"friend", "ami", "rocky", "the", "le", "la", "une", "un", "a"}
        name = next((m.group(1) for m in _NAMED.finditer(fact) if m.group(1).lower() not in known), None)
        if not name:
            return None
        self.enroll(name, [unknown[0][3]])
        return name

    def enroll(self, name, embeddings):
        self.people.setdefault(name, []).extend(embeddings)
        self.people[name] = self.people[name][-MAX_PER_PERSON:]
        self.save()

    def forget(self, name):
        self.people.pop(name, None)
        self.save()

    def save(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({n: [e.round(5).tolist() for e in es] for n, es in self.people.items()}, f)
        os.replace(tmp, self.path)


def frames_from(path, every_s=0.5):
    if path.lower().endswith((".mp4", ".avi", ".mov", ".mkv")):
        cap = cv2.VideoCapture(path)
        step = max(1, int(round((cap.get(cv2.CAP_PROP_FPS) or 10) * every_s)))
        i = 0
        while True:
            ok, f = cap.read()
            if not ok:
                break
            if i % step == 0:
                yield f
            i += 1
        cap.release()
    else:
        f = cv2.imread(path)
        if f is not None:
            yield f


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("action", nargs="?", choices=["enroll", "who", "list", "forget"])
    ap.add_argument("args", nargs="*")
    ap.add_argument("--fetch", action="store_true", help="download the two models")
    a = ap.parse_args()
    if a.fetch:
        fetch()
    if not a.action:
        return
    if not available():
        sys.exit("models missing: faces.py --fetch")
    book = FaceBook()
    if a.action == "list":
        for n, es in book.people.items():
            print(f"  {n}: {len(es)} embedding(s)")
    elif a.action == "forget":
        book.forget(a.args[0])
        print(f"{a.args[0]} forgotten")
    elif a.action == "who":
        for path in a.args:
            for f in frames_from(path):
                print(path, [(n or "unknown", round(float(s), 2), box) for n, s, box in book.who(f)])
    else:   # enroll NAME files...
        name, paths = a.args[0], a.args[1:]
        embs = []
        for path in paths:
            for f in frames_from(path):
                found = book.faces(f)
                if found:
                    embs.append(found[0][1])   # the largest face
        if not embs:
            sys.exit("no face found")
        book.enroll(name, embs)
        print(f"{name}: {len(embs)} embedding(s) added ({len(book.people[name])} total)")


if __name__ == "__main__":
    main()
