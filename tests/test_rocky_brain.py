# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""tests/test_rocky_brain.py -- Rocky's brain on the PC (brain/): the
logic, without torch, Ollama, audio or robot (body stubbed out), < 2s.
The full pipeline (voice, LLM, camera) is checked separately, silently:
brain/.venv-tts/Scripts/python brain/silent_check.py
"""
import os
import queue
import sys
import time

ROCKY_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "brain")
sys.path.append(ROCKY_DIR)

import numpy as np

import memory
import music
import rocky_moves as moves
import wake
from hexapod_link import HexapodLink
from rocky_body import EMOTES, RockyBody, emote_seconds
from rocky_speak import rocky_line


# ---- Wake word and session ------------------------------------------------
def test_wake_word():
    split = wake.split_wake
    assert split("Rocky, qu'est-ce que tu vois ?") == (True, "qu'est-ce que tu vois?")
    assert split("Hey Rocky what do you see") == (True, "Hey what do you see")
    assert split("Qu'est-ce que tu vois, Rocky ?") == (True, "Qu'est-ce que tu vois?")
    assert split("Roki, tu es la ?")[0] and split("Rocké salut")[0]
    assert split("Rocky.") == (True, "")
    for heard in ("Roquis, viens me voir.", "Comment ça va, Rokik ?", "Ok, et là tu vois quoi Rokis ?",
                  "Comment ça va Roquet ?", "Ok, Roque, il vient me voir."):   # real mishearings
        assert split(heard)[0], heard
    assert split("Ron Kee, qu'est-ce que tu vois ?") == (True, "qu'est-ce que tu vois?")
    for not_called in ("Je mets du rock dans la voiture", "Those rocks are big", "Ricky is coming tonight",
                       "je pensais hier soir que le film Rocky etait vraiment tres bon pour moi", ""):
        assert not split(not_called)[0], not_called


def test_sentence_finished():
    f = wake.sentence_finished
    assert f("Rocky, qu'est-ce que tu vois ?") and f("Regarde mon chat.") and f("Stop !") and f("Non.")
    # A single word, or the name plus interjections: the rest often comes
    # after a pause ("Hey... Rocky, stop" gets transcribed as "Aie!" on the "Hey").
    assert not f("Aïe !") and not f("Regarde.") and not f("Rocky !") and not f("Hey Rocky !")
    assert not f("Regarde, je te présente..."), "points de suspension : il continue"
    assert not f("Je voulais te dire que."), "mot qui annonce une suite"
    assert not f("Et ça, c'est le chien des voisins et"), "pas de point final"
    assert not f("") and not f("Hum,")


def test_session():
    t = [1000.0]
    s = wake.Session(timeout=30, clock=lambda: t[0])
    assert not s.is_open() and not s.ended()
    s.start()
    t[0] += 29
    assert s.is_open()
    s.touch()
    t[0] += 29
    assert s.is_open()
    t[0] += 2
    assert not s.is_open()
    assert (s.ended(), s.ended()) == (True, False), "fin annoncee une seule fois"
    s.extend(15)
    assert s.is_open()
    s.start()
    s.extend(15)
    assert s.open_until - t[0] == 30.0, "extend ne raccourcit jamais"
    assert wake.Session(always=True).is_open()


# ---- Speech style -------------------------------------------------------
def test_rocky_speak_english():
    assert rocky_line("I don't know what that is.") == "I not know what that.", "la ponctuation reste"
    assert rocky_line("This is a great tool.") == "This good good good tool."
    assert rocky_line("Is it food?") == "Is it food, question?", "auxiliaire garde en tete (regle rocky-tts)"
    assert rocky_line("SILENT") == ""
    assert rocky_line("Nice box. Is it heavy?", allow_question=False) == "Nice box."
    assert rocky_line("Is it heavy?", allow_question=False) == "Is it heavy, question?", "seule phrase : gardee"


def test_rocky_speak_french():
    assert rocky_line("C'est incroyable !", lang="fr") == "C'est incroyable incroyable !"
    assert rocky_line("Incroyable incroyable incroyable !", lang="fr") == "Incroyable incroyable !", \
        "jamais plus de 2 incroyable, meme si le LLM en met deja"
    assert rocky_line("Good good good good good.") == "Good good good."


def test_question_formatting():
    assert rocky_line("Nourriture question.", lang="fr") == "Nourriture, question ?", "virgule et ton interrogatif"
    assert rocky_line("Ce chat dort question ! Bizarre.", lang="fr") == "Ce chat dort, question ? Bizarre."
    assert rocky_line("You hurt question?") == "You hurt, question?"
    assert rocky_line("Heavy question, friend.") == "Heavy, question? Friend.", "question au milieu : fin de phrase"
    assert rocky_line("Bonne question !", lang="fr") == "Bonne question !", "le nom, pas une question"
    assert rocky_line("Good question.") == "Good question."


def test_single_question_closes_the_line():
    from rocky_speak import one_question
    assert one_question("Furry creature. Soft, question? Food, question?", False) == \
        ("Furry creature. Soft, question?", True)
    assert one_question("It sleeps.", True) == ("", True), "rien apres la question (phrase suivante du LLM)"
    assert one_question("Big chair. Soft.", False) == ("Big chair. Soft.", False)
    assert one_question("Strong legs, question?", False, allow=False, said=True) == ("", False), \
        "question interdite, meme seule dans son morceau du flux"
    assert one_question("Food, question?", False, allow=False, said=False) == ("Food, question?", True), \
        "seul contenu de la replique : gardee"
    assert one_question("Pouce levé. Signe positif. Ami, question ?", False) == \
        ("Pouce levé. Signe positif.", False), "question vide retiree"
    assert one_question("Ami, question ?", False, said=True) == ("", False), "vide, meme dans un morceau du flux"
    assert one_question("Ami, c'est qui, question ?", False, said=True) == ("Ami, c'est qui, question ?", True)
    assert one_question("Gloup, question ?", False, said=True) == ("Gloup, question ?", True)


def test_no_recent_repeats():
    from rocky_speak import drop_repeats
    recent = ["Big chair.", "Friend! I here. Good good good."]
    assert drop_repeats("Friend! I here. New box on table.", recent) == "New box on table."
    assert drop_repeats("Good good good. Small creature. Six legs.", ["Small creature. Eight legs.", "Good good good."]) \
        == "Small creature. Six legs.", "phrase courte : seulement pas deux fois de suite ; l'emphase, jamais"
    assert drop_repeats("Friend, I am here!", ["Friend! I am here."]) == "", "quasi identique"
    assert drop_repeats("Chair is soft. Chair is soft.", []) == "Chair is soft.", "pas deux fois dans la meme replique"
    assert rocky_line("Tu utiliser outils ?", lang="fr") == "Tu utiliser outils, question ?"
    assert rocky_line("Bien bien bien.", lang="fr") == "Bien bien bien."


# ---- Movement ----------------------------------------------------------------
class FirstChoice:
    def choice(self, seq):
        return seq[0]


def test_movement_phrases():
    w = moves.move_from_words
    assert w("Rocky, viens me voir !", False) == "come"
    assert w("Tu viens d'où ?", False) is None
    assert w("Va te promener un peu", False) == "explore"
    assert w("Rocky, suis-moi !", False) == "follow"
    assert w("arrête de parler", False) is None, "stop seulement s'il bouge"
    assert w("Rocky, stop", True) == "stop"


def test_explore():
    e = moves.Explore(rng=FirstChoice())
    assert e.start() == [("tilt", 0.0)]
    assert e.decide({"path": "clear"}) == [("walk", 2.0)]
    e.decide({"path": "clear"})
    e.decide({"path": "clear"})
    assert e.decide({"path": "clear"}) == [("turn", ("left", 0.8))], "regarde autour tous les 3 pas"
    assert e.decide({"path": "blocked"}) == [("turn", ("left", 0.8))]
    assert e.decide({}) == [("turn", ("left", 0.8))], "pas de reponse = prudence"
    for _ in range(20):
        e.decide({"path": "blocked"})
    assert (e.done, e.end_prompt) == (True, moves.EXPLORE_STUCK_PROMPT)
    assert moves.Explore(rng=FirstChoice()).decide({"path": "clear"}, obstacle=True) == [("turn", ("left", 0.8))], \
        "le ToF prime sur le LLM"


def test_come_to_you():
    c = moves.ComeToMe()
    assert c.start() == [("tilt", 0.6)]
    assert c.decide({"friend": "none"}) == [("turn", ("left", 0.8))]
    assert c.decide({"friend": "right"}) == [("turn", ("right", 0.4))]
    assert c.decide({"friend": "none"}) == [("turn", ("right", 0.8))], "te cherche du cote ou il t'a perdu"
    assert c.decide({"friend": "center"}) == [("walk", 2.0)]
    assert (c.decide({"friend": "close"}), c.done, c.end_prompt) == ([], True, moves.ARRIVED_PROMPT)
    assert c.finish() == [("tilt", 0.0)]
    assert moves.ComeToMe().decide({"friend": "center"}, obstacle=True) == [], "ToF + en face = arrive"
    lost = moves.ComeToMe()
    for _ in range(30):
        lost.decide({"friend": "none"})
    assert (lost.done, lost.end_prompt) == (True, moves.LOST_PROMPT)


def test_follow_you():
    f = moves.Follow()
    assert f.decide({"friend": "center"}) == [("walk", 2.0)]
    assert f.decide({"friend": "close"}) == [("wait", 1.0)] and not f.done, "reste et continue"
    assert f.decide({"friend": "center"}, obstacle=True) == [("wait", 1.0)]
    assert f.decide({"friend": "left"}) == [("turn", ("left", 0.4))]
    for _ in range(30):
        f.decide({"friend": "none"})
    assert (f.done, f.end_prompt) == (True, moves.FOLLOW_LOST_PROMPT)
    short = moves.Follow(max_steps=5)
    for _ in range(5):
        short.decide({"friend": "close"})
    assert (short.done, short.end_prompt) == (True, moves.FOLLOW_DONE_PROMPT)


def test_look_around():
    assert moves.move_from_words("Rocky, regarde autour de toi", False) == "look_around"
    assert moves.move_from_words("look around", False) == "look_around", "plus confondu avec explorer"
    b = moves.LookAround(turn_seconds=0.8, steps=4)
    assert b.start() == [("tilt", 0.3)]
    assert "SILENT" in b.step_prompt() and "ALREADY" not in b.step_prompt()
    assert b.decide({}) == [("turn", ("left", 0.8))]
    b.note_said("Big window. Light.")
    assert "Big window. Light." in b.step_prompt(), "sait ce qu'il a deja dit"
    b.decide({})
    b.decide({})
    assert (b.decide({}), b.done, b.end_prompt) == ([], True, moves.LOOK_AROUND_DONE_PROMPT)
    assert b.finish() == [("tilt", 0.0)]


def test_stop_hand_sign():
    for b in (moves.Explore(rng=FirstChoice()), moves.ComeToMe(), moves.Follow()):
        tags = {"path": "stop"} if b.name == "explore" else {"friend": "stop"}
        assert (b.decide(tags), b.done, b.end_prompt) == ([], True, moves.STOP_SIGN_PROMPT), b.name


def test_pointing_finger():
    assert moves.wants_finger("Rocky, regarde par là", None)
    assert moves.wants_finger("blabla", "look_around")
    assert not moves.wants_finger("Qu'est-ce que tu vois ?", None)
    assert moves.finger_side({"finger": "left"}) == "left" and moves.finger_side({"finger": "none"}) is None


def test_turn_calibration_from_camera():
    import cv2
    from rocky_calib import analyse_turn
    rng = np.random.default_rng(3)
    pano = np.full((480, 3600, 3), 128, np.uint8)       # 3600 px = 360 degrees
    for _ in range(400):                                 # scenery: random shapes
        x, y = int(rng.integers(0, 3600)), int(rng.integers(0, 480))
        color = tuple(int(c) for c in rng.integers(0, 255, 3))
        if rng.random() < 0.5:
            cv2.rectangle(pano, (x, y), (x + int(rng.integers(10, 80)), y + int(rng.integers(10, 80))), color, -1)
        else:
            cv2.circle(pano, (x, y), int(rng.integers(5, 40)), color, -1)
    view = lambda off: np.roll(pano, off, axis=1)[:, :600].copy()   # noqa: E731 -- 60 degree field of view
    frames = [view(k * 330) for k in range(13)]          # 33 degrees per step, to the left
    r = analyse_turn(frames)
    assert abs(r["degres_par_pas"] - 33.0) < 0.5 and r["sens"] == "gauche"
    assert abs(r["champ_horizontal_deg"] - 60.0) < 2


def test_face_note_and_learning_a_name():
    import faces
    book = object.__new__(faces.FaceBook)      # without the models: only the logic is tested
    book.people, learned = {}, []
    book.enroll = lambda name, embs: learned.append(name)
    assert faces.FaceBook.note([("Fabien", 0.8, None, None), (None, 0.1, None, None)], "Fabien") == \
        " (Face recognition: Fabien (your friend), one human you have never seen.)"
    # No sharp face: the module says so and relies on your last recognition
    # (otherwise it announced a "new human" over and over).
    assert "cannot tell who" in faces.FaceBook.note([], "Fabien")
    assert "most likely still Fabien" in faces.FaceBook.note([], "Fabien", 40)
    assert "most likely" not in faces.FaceBook.note([], "Fabien", faces.FRIEND_RECENT_S + 1)
    blurry = faces.FaceBook.note([(None, 0.35, None, None)], "Fabien", 20)
    assert "too blurry" in blurry and "never seen" not in blurry and "Fabien was recognized" in blurry
    seen = [("Fabien", 0.8, None, None), (None, 0.1, None, "empreinte")]
    assert book.learn_from_memory("The child with long hair is named Zoe", seen) == "Zoe" and learned == ["Zoe"]
    book.people = {"Fabien": []}
    assert book.learn_from_memory("Fabien's neighbor is Zoé", seen) == "Zoé", "tournure reelle du LLM"
    assert book.learn_from_memory("La petite humaine aux cheveux longs est Zoé, la voisine de Fabien.", seen) == "Zoé"
    assert book.learn_from_memory("Friend is Fabien", seen) is None, "deja connu"
    assert book.learn_from_memory("Friend has a cat named Pixel", seen) is None, "pas un humain"
    assert book.learn_from_memory("Friend has a cat", seen) is None, "pas de nom"
    assert book.learn_from_memory("The girl is named Max", seen + [(None, 0.2, None, "x")]) is None, \
        "deux inconnus : on ne sait pas lequel"


def test_change_in_the_room(tmp_path):
    import cv2
    import room
    rng = np.random.default_rng(5)
    scene = np.full((480, 640, 3), 140, np.uint8)
    for _ in range(120):                                # scenery: random shapes
        x, y = int(rng.integers(0, 640)), int(rng.integers(0, 480))
        color = tuple(int(c) for c in rng.integers(0, 255, 3))
        cv2.rectangle(scene, (x, y), (x + int(rng.integers(8, 60)), y + int(rng.integers(8, 60))), color, -1)
    other = np.ascontiguousarray(scene[::-1, ::-1])     # a completely different view

    def moved(img, dx, gain=1.0):
        m = np.float32([[1, 0, dx], [0, 1, 3]])
        out = cv2.warpAffine(img, m, (640, 480), borderMode=cv2.BORDER_REFLECT)
        return np.clip(out.astype(np.float32) * gain, 0, 255).astype(np.uint8)

    t = [1000.0]
    rm = room.RoomMemory(str(tmp_path), clock=lambda: t[0])
    rm.add(scene)
    assert rm.find_change(scene) is None, "vue de la meme session : pas un 'avant'"
    t[0] += room.MIN_AGE_S + 1
    assert rm.find_change(moved(scene, 10, 0.8)) is None, "robot un peu decale, autre exposition : rien"
    box = moved(scene, 10)
    cv2.rectangle(box, (60, 330), (230, 470), (30, 80, 200), -1)
    change = rm.find_change(box)
    assert change and change["where"] == "bottom left part"
    assert rm.find_change(other) is None, "autre vue : pas de comparaison"
    rm2 = room.RoomMemory(str(tmp_path), clock=lambda: t[0])
    assert len(rm2.views) == 1, "index relu"


def test_wifi_monitoring():
    from hexapod_link import WifiMonitor

    class Link:
        rtt, t_last_ok = 0.08, 0.0

    link = Link()
    mon = WifiMonitor(link, weak_s=1.0, weak_samples=3, good_samples=6)
    t = 0.0
    events = []
    for rtt in [0.08] * 4 + [1.4, 1.6, 1.2, 2.0] + [0.1] * 6:   # drop, then recovery
        t += 0.5
        link.rtt, link.t_last_ok = rtt, t
        events.append(mon.sample(t))
    assert events[6] == ("weak", 1.2), "3 mesures lentes de suite"
    assert [e for e in events if e][1][0] == "back" and [e for e in events if e][1][2] == 2.0
    assert sum(1 for e in events if e) == 2, "un seul episode"
    link.t_last_ok = t   # no reply at all: counts as slow
    hits = [mon.sample(t + 0.5 * k) for k in range(1, 8)]
    assert any(h and h[0] == "weak" for h in hits), "robot muet = WiFi faible"


def test_description_for_the_video():
    assert moves.describe({"friend": "center"}, [("walk", 2.0)], True) == "ami au centre, obstacle ToF -> avance 2s"
    assert moves.describe({}, []) == "? -> fin"


# ---- Memory ----------------------------------------------------------------
def test_memory(tmp_path):
    p = str(tmp_path / "memory" / "rocky_memory.json")
    m = memory.RockyMemory(p)
    assert "none yet" in m.prompt_section()
    assert m.add("Friend has a black cat named Pixel.")
    assert not m.add("friend has a black cat named pixel"), "doublon"
    assert not m.add("  "), "vide"
    assert m.add("Friend's name is Fabien")
    m2 = memory.RockyMemory(p)
    assert [f["fact"] for f in m2.facts] == ["Friend has a black cat named Pixel", "Friend's name is Fabien"]
    assert "Pixel" in m2.prompt_section()
    m2.forget()
    assert m2.facts == [] and not os.path.exists(p)
    assert any(n.endswith(".bak.json") for n in os.listdir(os.path.dirname(p))), "mise de cote, pas effacee"


# ---- Music -------------------------------------------------------------------
def test_music_hysteresis_and_tempo():
    w = music.MusicWatch(None, None, busy=lambda: False, recent_audio=lambda s: None, start=False)
    assert w.is_music({"Music": 0.4, "Speech": 0.1}) and not w.is_music({"Music": 0.4, "Speech": 0.6})
    assert not w.is_music({"Music": 0.1})
    assert [w.update(x) for x in (True, True, True, False, False)] == [None, "start", None, None, "stop"]
    assert [w.update(x) for x in (True, False, True)] == [None, None, None], "un bruit isole ne suffit pas"
    w.update(False)
    assert w.update(True, strong=True) == "start", "musique franche : une seule analyse suffit"
    w.music_level = 0.1
    assert w.is_silent(np.full(16000, 0.002, np.float32)) and not w.is_silent(np.full(16000, 0.05, np.float32))
    assert w.silence() == "stop" and w.silence() is None, "silence : arret immediat"
    assert music.MusicWatch.fold_tempo(234.0) == 117.0 and music.MusicWatch.fold_tempo(45.0) == 90.0


# ---- Body without a robot ----------------------------------------------------
def _body():
    body = RockyBody(HexapodLink(None, log=lambda *_: None), log=lambda *_: None)
    body.queue = queue.Queue()      # the worker thread stays blocked on the old queue: nothing runs
    return body


def test_one_gesture_per_reply():
    body = _body()
    assert body.handle_tag("point", "left")
    assert not body.handle_tag("point", "right"), "une seule designation par replique"
    assert not body.handle_tag("emote", "hello"), "un seul geste par replique"
    body.end_reply()
    assert body.handle_tag("emote", "hello")
    assert not body.handle_tag("emote", "dab"), "emote inconnue"
    assert not body.handle_tag("look", "center")
    actions = [body.queue.get_nowait() for _ in range(body.queue.qsize())]
    assert ("emote", EMOTES["hello"]) in actions


def test_pointing_not_too_often():
    t = [100.0]
    body = RockyBody(HexapodLink(None, log=lambda *_: None), point_cooldown=20.0, point_every=4,
                     log=lambda *_: None, clock=lambda: t[0])
    body.queue = queue.Queue()
    assert body.handle_tag("point", "left")
    body.end_reply()
    t[0] += 10
    assert not body.handle_tag("point", "right"), "trop tot apres la precedente"
    body.end_reply()
    t[0] += 11
    assert not body.handle_tag("point", "right"), "delai passe, mais seulement 2 repliques depuis"
    body.end_reply()
    body.end_reply()
    assert body.handle_tag("point", "right")


def test_pointing_with_the_leg_on_the_right_side():
    sent = []

    class Link:
        autonomous = True

        def status(self):
            return {"standing": True}

        def wait_still(self):
            return True

        def curious(self, pressed, direction=None, amount=0.0, leg=None, elevation=0.0):
            sent.append((leg, direction, round(amount)))

    body = RockyBody(Link(), log=lambda *_: None)
    for d in ("left", "center", "right"):
        body._point(d)
        body.pointing = False
    # Aim measured on the robot (POINT_CALIB): left = L1 ~20 deg, straight
    # ahead = R1 slightly to the left, right = R1 ~26 deg.
    assert sent == [("L1", "left", 20), ("R1", "left", 6), ("R1", "right", 26)]


def test_pointing_at_a_named_thing():
    """[point: the red box]: the thing is located in the image and the leg
    aims at its position (width and height); not found: no gesture."""
    sent = []

    class Link:
        autonomous = True

        def status(self):
            return {"standing": True}

        def wait_still(self):
            return True

        def curious(self, pressed, direction=None, amount=0.0, leg=None, elevation=0.0):
            sent.append((leg, direction, round(amount), round(elevation)))

    where = {"the red box": (104 / 640, 147 / 480)}
    body = RockyBody(Link(), log=lambda *_: None, locate=where.get)
    assert body.handle_tag("point", "the red box")
    body._point("the red box")
    from rocky_body import point_command
    assert sent == [("L1", "left", round(point_command(104, elevation=50)[2]), 50)]   # raised: aimed at its height
    body.pointing = False
    body._point("a unicorn")
    assert len(sent) == 1, "introuvable : pas de geste"
    assert not RockyBody(Link(), log=lambda *_: None).handle_tag("point", "the red box"), "sans locate : refuse"
    from rocky_moves import parse_box
    assert parse_box("[696, 133, 823, 195]") == (0.164, 0.7595) and parse_box("NONE") is None
    assert parse_box("[500, 900, 400, 100]") is None, "cadre incoherent"


def test_pointing_on_request_has_no_limit():
    t = [0.0]
    body = RockyBody(HexapodLink(None, log=lambda *_: None), log=lambda *_: None, clock=lambda: t[0],
                     point_cooldown=60, point_every=4)
    assert body.handle_tag("point", "left")
    body.end_reply()
    assert not body.handle_tag("point", "right"), "juste apres : limite de frequence"
    assert moves.wants_point("Rocky, montre-moi la boîte avec ta patte") and not moves.wants_point("Tu vas bien ?")
    body.ask_point()
    assert body.handle_tag("point", "right"), "demande explicite : pas de limite"
    assert not body.handle_tag("point", "left"), "mais toujours un seul geste par replique"
    body.end_reply()
    assert not body.handle_tag("point", "left"), "la demande ne vaut que pour une replique"


def test_come_to_me_stops_thanks_to_the_face():
    """Wide-angle camera: the LLM never said "close". A face large enough, or a
    close face leaving the frame while he sees you straight ahead: arrived."""
    b = moves.ComeToMe(walk_seconds=2.0)
    assert b.decide({"friend": "center"}, face_px=30) == [("walk", 2.0)]
    assert b.decide({"friend": "center"}, face_px=50) == [("walk", 1.0)], "proche : pas raccourcis"
    assert b.decide({"friend": "center"}, face_px=None) == [] and b.done, "trop pres pour voir le visage"
    b = moves.ComeToMe()
    assert b.decide({"friend": "center"}, face_px=moves.CLOSE_FACE_PX) == [] and b.done
    f = moves.Follow()
    assert f.decide({"friend": "center"}, face_px=70) == [("wait", f.wait_seconds)] and not f.done
    assert moves.move_from_words("Rocky, regarde-moi", False) == "look_at_me"
    assert moves.move_from_words("regarde autour de toi", False) == "look_around"


def test_small_moves_from_voice():
    f = moves.move_from_words
    assert f("Rocky, tourne à droite", False) == "turn_right" and f("tourne un peu a gauche", False) == "turn_left"
    assert f("avance un peu Rocky", False) == "step_forward" and f("Recule !", False) == "step_back"
    assert f("Rocky, viens me voir", False) == "come", "les comportements passent avant"
    assert moves.SMALL_MOVES["step_back"][1] < 0 < moves.SMALL_MOVES["step_forward"][1]
    assert f("Regarde un peu à gauche, Rocky", False) == "turn_left", "il decrivait sans bouger (2026-10-09)"
    assert moves.wants_point("C'est un petit ordinateur, est-ce que tu peux le montrer maintenant ?")


def test_search_for_a_thing():
    f = moves.move_from_words
    said = "Oui, j'ai posé une boîte rouge à côté de toi, tourne autour de toi, regarde autour de toi pour la trouver."
    assert f(said, False) == "search", "recherche, pas simple tour d'horizon"
    assert f("Rocky, cherche la boîte rouge", False) == "search" and f("Où est ma gourde ?", False) == "search"
    assert f("regarde autour de toi", False) == "look_around" and f("Qu'est-ce que tu trouves joli ?", False) is None
    assert f("Je vais chercher ma bouteille d'eau.", False) == "search", "\"va chercher ma gourde\" mal transcrit"
    assert f("Qu'est-ce que tu cherches ?", False) is None
    assert f("Oui mais moi je veux que tu trouves le panier gris. Tourne à droite.", False) == "search"
    assert f("tourne à droite et cherche la boîte rouge", False) == "search"
    assert moves.side_in_words("tourne à droite et cherche la boîte rouge") == "right"
    assert moves.side_in_words("cherche la boîte") is None
    assert moves.parse_find("[find: the red box]") == "the red box" and moves.parse_find("[find: none]") is None
    assert moves.parse_find("je ne sais pas") is None
    b = moves.Search("the red box", turn_seconds=1.2, steps=3)
    assert b.start() == [("tilt", 0.0)]
    assert b.decide(None) == [("turn", ("left", 1.2))] and not b.done
    assert b.decide((0.7, 0.6)) == [] and b.done and b.found == (0.7, 0.6) and "just found it" in b.end_prompt
    b = moves.Search("the red box", steps=3)
    b.decide(None)
    b.decide(None)
    assert b.decide(None) == [] and b.done and b.found is None and "did not see it" in b.end_prompt
    # Seen once (his own leg), not seen again: the search goes on
    b = moves.Search("the red box", turn_seconds=1.2, steps=3)
    b.decide((0.82, 0.38))
    assert b.unconfirmed() == [("turn", ("left", 1.2))] and not b.done and b.found is None
    b.unconfirmed()
    assert b.unconfirmed() == [] and b.done and b.found is None and "did not see it" in b.end_prompt, \
        "jamais plus d'un tour"
    assert "robot legs" in moves.LOCATE_PROMPT
    # Seen again at the same place after turning: his leg; that place is ignored afterwards
    b = moves.Search("the red box", steps=9)
    b.decide((0.82, 0.43))
    b.unconfirmed(stuck=True)
    assert b.decide((0.80, 0.40)) == [("turn", ("left", b.turn_seconds))] and not b.done, "sa patte, encore"
    assert b.decide((0.68, 0.81)) == [] and b.done and b.found == (0.68, 0.81), "la vraie boite, ailleurs"


def test_too_long_request_shortens_history(monkeypatch):
    """llama.cpp rejects a request longer than the context (400): the oldest
    exchanges are dropped, the system prompt and your sentence stay."""
    import llm
    sent = []

    class Resp:
        def __init__(self, n):
            self.status_code, self.text = (400, "exceeds the available context size") if n > 3 else (200, "")

        def json(self):
            return {"choices": [{"message": {"content": "ok"}}]}

        def raise_for_status(self):
            pass

        def close(self):
            pass

    def post(url, json, **kw):
        sent.append([m["content"] for m in json["messages"]])
        return Resp(len(json["messages"]))

    monkeypatch.setattr(llm, "BACKEND", "llamacpp")
    monkeypatch.setattr(llm, "SERVER", None)
    monkeypatch.setattr(llm.requests, "post", post)
    msgs = [{"role": "system", "content": "S"}] + [{"role": "user", "content": str(i)} for i in range(4)]
    assert llm.chat("m", msgs) == "ok"
    assert sent[-1] == ["S", "2", "3"] and len(msgs) == 5, "la liste de Rocky n'est pas modifiee"


def test_hesitation_alone_gets_no_reply():
    assert wake.is_filler("Euh...") and wake.is_filler("Hum.") and wake.is_filler("...")
    assert not wake.is_filler("Euh, regarde ça") and not wake.is_filler("Stop.")


def test_stop_cancels_move_already_taken_off_queue():
    """A move taken off the queue before the stop (the thread was waiting for
    the leg to return) still ran: the robot turned after "Stop."."""
    body = RockyBody(HexapodLink(None, log=lambda *_: None), log=lambda *_: None)
    body._item_seq = body._cancel_seq
    assert not body._cancelled()
    body.cancel_moves()
    assert body._cancelled()


def test_pointing_gesture_holds_until_the_end():
    """The gesture often starts at the end of the sentence (after locating the
    thing): the end of the reply must not recall the leg before POINT_HOLD_S."""
    import rocky_body
    events = []

    class Link:
        autonomous = True

        def status(self):
            return {"standing": True}

        def wait_still(self):
            return True

        def curious(self, pressed, direction=None, amount=0.0, leg=None, elevation=0.0):
            events.append((pressed, time.time()))

    old = rocky_body.POINT_HOLD_S
    rocky_body.POINT_HOLD_S = 0.3
    try:
        body = RockyBody(Link(), log=lambda *_: None)
        body._point("left")
        body._release(hold=True)
    finally:
        rocky_body.POINT_HOLD_S = old
    assert [p for p, _ in events] == [True, False] and events[1][1] - events[0][1] >= 0.29


def test_eye_gaze():
    import gaze
    g = gaze.Gaze()
    assert g.look(100.0, False, (0.3, 0.4)) is None, "pas eveille : l'oeil fait comme d'habitude"
    assert g.look(100.0, True, None) == "ahead", "rien de precis : calme devant"
    assert g.look(100.0, True, (0.3, 0.4)) == (0.3, 0.4), "un visage : il le regarde"
    g.show(0.8, 0.9, 100.0)
    assert g.look(101.0, True, (0.3, 0.4)) == (0.8, 0.9), "la chose designee passe avant le visage"
    assert g.look(100.0 + gaze.THING_S + 0.1, True, (0.3, 0.4)) == (0.3, 0.4), "puis retour au visage"


def test_nose_up_for_a_standing_human():
    import gaze
    g = gaze.Gaze()
    high, low = (0.5, 0.1), (0.5, 0.8)
    assert g.tilt(0.0, 0.0, high, free=True) is None, "un seul coup : pas encore"
    assert g.tilt(0.3, 0.0, high, free=True) == gaze.PERSON_TILT
    assert g.tilt(0.6, 0.0, high, free=False) is None and g.tilt(0.9, 0.0, high, free=False) is None, \
        "jamais pendant un mouvement"
    assert g.tilt(1.0, gaze.PERSON_TILT, (0.5, 0.5), free=True) is None, "visage au milieu : il garde le nez leve"
    assert g.tilt(1.3, gaze.PERSON_TILT, low, free=True) == 0.0, "visage bas : nez a plat"
    assert g.tilt(1.5, gaze.PERSON_TILT, None, free=True) is None
    assert g.tilt(1.3 + gaze.NO_FACE_S + 1, gaze.PERSON_TILT, None, free=True) == 0.0, "plus personne : a plat"
    assert gaze.face_center((300, 0, 40, 48), 640, 480) == (0.5, 0.05)


def test_body_follows_your_face():
    import gaze
    g = gaze.Gaze()
    right = (0.5 + 30 / gaze.HFOV_DEG, 0.4)   # face 30 deg to the right
    y = g.yaw(0.0, 0.0, right, free=True)
    assert y == round(gaze.YAW_GAIN * 30 / gaze.YAW_RANGE_DEG, 2) or y == gaze.YAW_MAX, "vers la droite, en partie"
    assert g.yaw(0.5, y, right, free=True) is None, "au plus une fois par seconde"
    assert g.yaw(2.0, 0.0, (0.52, 0.4), free=True) is None, "presque au centre : il ne bouge pas"
    assert g.yaw(3.0, 0.0, (0.0, 0.4), free=True) == -gaze.YAW_MAX, "borne"
    assert g.yaw(5.0, 0.5, right, free=False) is None, "jamais pendant un mouvement"
    assert g.yaw(6.0, 0.5, None, free=True) is None, "personne depuis peu : il attend"
    assert g.yaw(6.0 + gaze.YAW_RETURN_S, 0.5, None, free=True) == 0.0, "plus personne : corps droit"


def test_nods_when_you_pause():
    import gaze
    g = gaze.Gaze()
    assert not g.nod(10.0, False, 0.0, 9.0), "tu ne parles pas"
    assert not g.nod(10.1, True, 10.0, 10.05), "tu viens de commencer"
    assert not g.nod(12.1, True, 10.0, 12.0), "pas de pause"
    assert g.nod(12.4, True, 10.0, 12.0), "pause apres 2 s de parole : hochement"
    assert not g.nod(14.0, True, 10.0, 13.5), "pas deux de suite"
    assert not g.nod(17.0, True, 10.0, 13.6), "pas assez parle depuis le dernier"
    assert g.nod(17.5, True, 10.0, 17.1)


def test_startle_at_a_bang():
    import startle
    rng = np.random.default_rng(0)
    rate = 16000

    def noise(seconds, dbfs):
        return rng.standard_normal(int(seconds * rate)).astype(np.float32) * 10 ** (dbfs / 20)

    def seen(audio):
        """Like the thread: look at the last 2.5 s every 0.1 s."""
        ends = range(int(2.5 * rate), len(audio) + 1, rate // 10)
        return sum(startle.is_startle(audio[e - int(2.5 * rate):e], rate) for e in ends)

    calm = noise(2.5, -55)
    bang = np.concatenate([calm, noise(0.06, -8), noise(1.0, -55)])           # slamming door
    assert seen(bang) >= 1
    assert not seen(np.concatenate([calm, noise(0.06, -35), noise(1.0, -55)])), "trop faible : au loin"
    ramp = np.concatenate([calm] + [noise(0.032, -55 + 3 * k) for k in range(12)] + [noise(1.0, -18)])
    assert not seen(ramp), "voix : monte progressivement, puis tient"
    assert not seen(np.concatenate([calm, noise(1.5, -10)])), "cri tenu : pas de retombee"


def test_nose_level_before_pointing():
    """Nose up, the robot refuses the gesture (not "neutral"): leveled first;
    and the thing, seen lower in the image with the nose up, is aimed
    higher."""
    import rocky_body
    from rocky_body import point_elevation
    events = []

    class Link:
        autonomous = True

        def status(self):
            return {"standing": True}

        def wait_still(self):
            return True

        def look_tilt(self, tilt, yaw=0.0, roll=0.0, back=0.0, height=0.0, nose=0.0):
            events.append(("tilt", tilt, yaw))

        def curious(self, pressed, direction=None, amount=0.0, leg=None, elevation=0.0):
            events.append(("point", elevation))

    body = RockyBody(Link(), log=lambda *_: None)
    body.tilt, body.yaw = 0.8, 0.5
    body._point(("la gourde", 0.5, 0.5))
    assert [e[0] for e in events] == ["tilt", "point"] and events[0][1:] == (0.0, 0.0), "nez a plat, corps droit"
    assert body.tilt == 0.0 and body.yaw == 0.0
    assert events[1][1] > point_elevation(240), "visee corrigee du nez leve"
    events.clear()
    body._point(("la gourde", 0.5, 0.5))   # already pointing: nothing
    assert events == []
    assert rocky_body.TILT_IMAGE_SHIFT > 0


def test_question_about_you_raises_the_nose():
    assert moves.wants_whole_view("Rocky, qu'est-ce que je fais ?")
    assert moves.wants_whole_view("Tu me vois là ?")
    assert not moves.wants_whole_view("Qu'est-ce que tu vois ?")


def test_shown_objects(tmp_path):
    import objects
    frame = np.zeros((480, 640, 3), dtype=np.uint8)
    frame[100:200, 300:340] = 255
    book = objects.ObjectBook(folder=str(tmp_path), clock=lambda: 1791560000.0)
    assert book.reference("the water bottle") is None
    photo = objects.crop(frame, (300 / 640, 100 / 480, 340 / 640, 200 / 480))
    book.add("the grey water bottle", photo)
    assert objects.decode(photo).shape[0] > 100, "cadre + marge"
    assert book.find("the water bottle")["name"] == "the grey water bottle", "memes mots, couleur en plus"
    assert book.find("my bottle") and not book.find("the red box") and not book.find("the grey basket")
    assert book.reference("Fabien's water bottle")
    book.add("the water bottle", photo)   # shown again: replaces the old photo (same object)
    assert book.names() == ["the water bottle"]
    assert objects.ObjectBook(folder=str(tmp_path)).names() == ["the water bottle"], "gardee d'une session a l'autre"


def test_showing_him_an_object():
    assert moves.wants_teach("Regarde Rocky, c'est ma gourde.") and moves.wants_teach("Voici mon panier gris")
    assert not moves.wants_teach("Cherche ma gourde")
    assert moves.parse_object("[object: the grey water bottle]") == "the grey water bottle"
    assert moves.parse_object("[object: none]") is None and moves.parse_object("bof") is None
    assert moves.parse_box_full("[250, 100, 750, 300]") == (0.1, 0.25, 0.3, 0.75)
    assert moves.parse_box("[250, 100, 750, 300]") == (0.2, 0.5)


def test_go_to_the_water_bottle():
    assert moves.move_from_words("Va vers la gourde", False) == "go_to"
    assert moves.move_from_words("Approche-toi de la boîte rouge", False) == "go_to"
    assert moves.move_from_words("Approche-toi", False) == "come", "sans chose : vers toi"
    assert moves.move_from_words("Cherche ma gourde", False) == "search"
    g = moves.GoTo("the water bottle", walk_seconds=1.0, hfov_deg=100.0)
    assert g.approach((0.8, 0.4, 0.9, 0.5)) == [("turn_by", 35.0)], "loin du centre : se tourne d'abord"
    assert g.approach((0.45, 0.4, 0.5, 0.5)) == [("walk", 1.0)]
    assert g.approach((0.45, 0.5, 0.55, 0.8)) == [("walk", 0.5)], "proche : petits pas"
    assert g.approach(None) == [] and g.done and g.arrived, "sortie par le bas de l'image : il est dessus"
    g = moves.GoTo("the water bottle")
    assert g.approach((0.4, 0.6, 0.6, 0.95)) == [] and g.arrived, "bas du cadre tout en bas : arrive"
    g = moves.GoTo("the water bottle")
    assert g.approach((0.45, 0.3, 0.5, 0.4), obstacle=True) == [] and g.arrived, "obstacle du ToF : arrive"
    g = moves.GoTo("the water bottle")
    g.approach((0.45, 0.3, 0.5, 0.4))
    assert g.approach(None) == [] and not g.done, "une image ratee : on regarde encore"
    assert g.approach(None) == [] and g.done and not g.arrived and "lost sight" in g.end_prompt


def test_curiosity_goes_to_look_and_stops():
    c = moves.GoTo("the red box", curious=True, max_walks=moves.CURIOUS_MAX_WALKS)
    walks = 0
    while not c.done:
        acts = c.approach((0.45, 0.3, 0.5, 0.4))     # far, never closer (he does not approach it)
        walks += sum(a == "walk" for a, _ in acts)
    assert walks == moves.CURIOUS_MAX_WALKS and not c.arrived, "il abandonne au bout de 6 pas"
    assert "on your own" in c.end_prompt and "friend asked" not in c.end_prompt
    s = moves.GoTo("the red box", steps=3, curious=True)
    while not s.done:
        s.decide(None)
    assert "on your own" in s.end_prompt, "pas trouvee : il le dit a sa facon, pas 'tu m'as demande'"
    assert moves.parse_object("[object: the red box]") == "the red box"


def test_expression_from_his_words():
    e = moves.expression_from_line
    assert e("Incroyable incroyable ! Créature orange.") == "amazed"
    assert e("Boîte rouge, question ?") == "curious"
    assert e("Mots étranges. Tu répètes, question ?") == "puzzled", "il ne comprend pas, meme s'il demande"
    assert e("Pas trouvé. Triste.") == "sad"
    assert e("Bien bien bien ! Merci ami.") == "happy"
    assert e("Six pattes. Structure solide.") is None


def test_pointing_aim():
    from rocky_body import point_command
    assert point_command(104) == ("L1", "left", 20.0) and point_command(510) == ("R1", "right", 20.0)
    assert point_command(228) == ("L1", None, 0.0) and point_command(370) == ("R1", None, 0.0)
    assert point_command(0)[2] == point_command(640)[2] == 35.0, "borne aux bords"
    assert point_command(160, width=320) == point_command(320), "autre largeur d'image"
    # Raised leg: tables measured at 30 and 60 deg, interpolated between them
    assert point_command(416, elevation=60) == ("R1", "right", 20.0)
    assert point_command(135, elevation=60) == ("L1", "left", 20.0)
    assert 20 < point_command(470, elevation=45)[2] < point_command(470, elevation=60)[2]


def test_pointing_height():
    from rocky_body import point_elevation
    assert point_elevation(323) == 0.0 and point_elevation(400) == 0.0, "au sol : pose de base"
    assert point_elevation(272) == 20.0 and point_elevation(147) == 50.0 and point_elevation(20) == 60.0, \
        "au-dessus du dernier essai : borne a 60"
    assert 20 < point_elevation(260) < 30 and point_elevation(136, height=240) == 20.0


def test_rocky_emotes_exist_and_have_a_duration():
    import autonomy
    for name in EMOTES.values():
        assert name in autonomy.ROCKY_EMOTES, f"{name} absente de la liste blanche du robot"
        assert 0.5 < emote_seconds(name) < 15, name


def test_cancel_moves():
    body = _body()
    for item in (("walk", 2.0), ("release", None), ("turn", ("left", 0.8)), ("emote", "wave")):
        body.queue.put(item)
    body.cancel_moves()
    assert [body.queue.get_nowait()[0] for _ in range(body.queue.qsize())] == ["release", "emote"]


def test_reconnect_to_robot(monkeypatch):
    """Robot restarted during a session: connection lost -> control lost,
    sends ignored without crashing, then automatic reconnection."""
    import types
    import hexapod_link
    sent, conns = [], []

    class FakeWS:
        def __init__(self):
            self.alive = True
            conns.append(self)

        def recv(self):
            while self.alive:
                time.sleep(0.01)
            raise ConnectionError("robot relance")

        def send(self, msg):
            if not self.alive:
                raise ConnectionError("ferme")
            sent.append(msg)

        def close(self):
            self.alive = False

    monkeypatch.setitem(sys.modules, "websocket", types.SimpleNamespace(create_connection=lambda *a, **k: FakeWS()))

    class Resp:
        def json(self):
            return {"autonomous": True}

    monkeypatch.setattr(hexapod_link.requests, "get", lambda *a, **k: Resp())
    link = HexapodLink("ws://robot/ws", log=lambda *_: None)
    link.start_heartbeat()
    deadline = time.time() + 3   # older robot: 2 s wait on the WebSocket, then HTTP
    while not link.autonomous and time.time() < deadline:
        time.sleep(0.05)
    assert link.autonomous and link.ws_heartbeat is False
    link.send("rocky_face", state="listening")
    conns[0].alive = False                       # the robot restarts
    time.sleep(0.1)
    link.send("rocky_face", state="listening")   # does not crash
    deadline = time.time() + 4
    while len(conns) < 2 and time.time() < deadline:
        time.sleep(0.05)
    assert len(conns) == 2 and link.ws is conns[1], "reconnecte tout seul"
    link.close()
    assert sum('"rocky_face"' in m for m in sent) == 1


def test_heartbeat_over_websocket(monkeypatch):
    """Up-to-date robot: the heartbeat goes through the already open
    WebSocket, without any HTTP request; rtt and halt_seq come from its reply."""
    import json
    import queue
    import types
    import hexapod_link

    class FakeWS:
        def __init__(self):
            self.inbox = queue.Queue()

        def recv(self):
            return self.inbox.get()

        def send(self, msg):
            d = json.loads(msg)
            if d["cmd"] == "rocky_heartbeat":
                self.inbox.put(json.dumps({"type": "heartbeat", "id": d["id"], "autonomous": True,
                                           "halt_seq": 3, "tof_mm": 420}))

        def close(self):
            self.inbox.put("{}")

    monkeypatch.setitem(sys.modules, "websocket", types.SimpleNamespace(create_connection=lambda *a, **k: FakeWS()))

    def no_http(*a, **k):
        raise AssertionError("pas de HTTP avec un robot a jour")

    monkeypatch.setattr(hexapod_link.requests, "get", no_http)
    link = HexapodLink("ws://robot/ws", log=lambda *_: None)
    link.start_heartbeat()
    deadline = time.time() + 2
    while not link.autonomous and time.time() < deadline:
        time.sleep(0.02)
    assert link.autonomous and link.ws_heartbeat is True
    assert link.halt_seq == 3 and link.tof_mm == 420 and link.rtt is not None and link.rtt < 0.5
    link.close()


def test_describe_button_counted_from_the_heartbeat(monkeypatch):
    """X in autonomous mode: describe_seq rises on the robot; only an
    increase counts (a restarted robot starts again from 0)."""
    import json
    import queue
    import types
    import hexapod_link

    seqs = iter([4, 4, 5, 0, 1])

    class FakeWS:
        def __init__(self):
            self.inbox = queue.Queue()

        def recv(self):
            return self.inbox.get()

        def send(self, msg):
            d = json.loads(msg)
            if d["cmd"] == "rocky_heartbeat":
                self.inbox.put(json.dumps({"type": "heartbeat", "id": d["id"], "autonomous": True,
                                           "describe_seq": next(seqs, 1)}))

        def close(self):
            self.inbox.put("{}")

    monkeypatch.setitem(sys.modules, "websocket", types.SimpleNamespace(create_connection=lambda *a, **k: FakeWS()))
    monkeypatch.setattr(hexapod_link, "HEARTBEAT_PERIOD_S", 0.01)
    link = HexapodLink("ws://robot/ws", log=lambda *_: None)
    link.start_heartbeat()
    deadline = time.time() + 2
    while link._describe_seq != 1 and time.time() < deadline:
        time.sleep(0.02)
    link.close()
    assert link.describes == 2, "4 -> 5 then 0 -> 1: two presses, the first value is only a reference"


def test_abort_cuts_a_running_move():
    link = HexapodLink(None, log=lambda *_: None)
    result = {}

    def walk():
        t = time.time()
        result["ok"] = link.walk(5.0, 0.4)
        result["s"] = time.time() - t

    import threading
    th = threading.Thread(target=walk)
    th.start()
    time.sleep(0.2)
    link.abort()
    th.join(2)
    assert result == {"ok": False, "s": result["s"]} and result["s"] < 1.0


# ---- More lifelike (see gaze.py, features.py) --------------------------------
def test_behaviors_can_be_disabled(tmp_path):
    import features
    off, unknown = features.parse("breathing = off\nstartle = on  # commentaire\nimitaton = off\n# x = off\n")
    assert off == {"breathing"} and unknown == ["imitaton"], "faute de frappe signalee"
    path = tmp_path / "f.txt"
    path.write_text("dance = off\n", encoding="utf-8")
    f = features.Features(str(path), off=["startle", ""])
    assert not f.on("dance") and not f.on("startle") and f.on("imitation"), "absent du fichier : actif"
    assert features.Features(str(tmp_path / "absent.txt")).on("dance")
    import pytest
    with pytest.raises(KeyError):
        f.on("nimporte")
    with open(features.FEATURES_PATH, encoding="utf-8") as fh:
        text = fh.read()
    names = [line.split("=")[0].strip() for line in text.splitlines() if "=" in line.split("#")[0]]
    assert sorted(names) == sorted(features.FEATURES), "features.txt liste chaque comportement, une fois"
    assert features.parse(text)[1] == [], "aucun nom inconnu"


def test_thoughtful_gaze():
    import gaze
    g = gaze.Gaze()
    assert g.think(10.0, True) is None, "pas tout de suite"
    x, y = g.think(10.0 + gaze.THINK_DELAY_S, True)
    assert abs(x - 0.5) == pytest_approx(gaze.THINK_X, 1e-9) and y < 0.2, "en haut, d'un cote"
    assert g.think(11.0, False) is None, "il parle : les yeux reviennent"


def test_personal_space():
    import gaze
    g = gaze.Gaze()
    assert g.space(0.0, 0.0, 0.15, True) is None
    assert g.space(0.0, 0.0, 0.3, False) is None, "pas pendant un mouvement"
    assert g.space(1.0, 0.0, 0.3, True) == 1.0, "trop pres : il recule"
    assert g.space(2.0, 1.0, 0.3, True) is None, "tu restes pres : il reste en arriere"
    assert g.space(2.0 + gaze.SPACE_RETURN_S + 0.1, 1.0, 0.2, True) == 0.0, "plus trop pres : il revient"
    assert g.space(5.0, 0.0, 0.3, True) is None, "pas de nouveau recul tant que tu ne t'es pas eloigne"
    assert g.space(6.0, 0.0, 0.1, True) is None
    assert g.space(7.0, 0.0, 0.3, True) == 1.0
    t = 7.0
    while g.space(t, 1.0, 0.3, True) is None:   # you stay too close
        t += 0.25
    assert t - 7.0 == pytest_approx(gaze.SPACE_HOLD_MAX_S, 0.3), "il s'habitue"


def pytest_approx(value, tol):
    import pytest
    return pytest.approx(value, abs=tol)


def test_mimics_tilted_head():
    import gaze
    assert gaze.eye_roll((100, 100), (140, 100)) == 0.0
    assert gaze.eye_roll((140, 110), (100, 100)) > 10, "oeil de droite plus bas, ordre indifferent"
    g = gaze.Gaze()
    t, lean, out = 0.0, 0.0, []
    while t < 4.0:   # head tilted 14 deg toward the right of the image
        want = g.mirror(t, lean, 14.0 - lean, True)   # the camera tilts with him
        if want is not None:
            out.append((t, want))
            lean = want
        t += 0.25
    assert out and out[0][0] >= gaze.MIRROR_HOLD_S, "un peu plus tard"
    assert lean == pytest_approx(gaze.MIRROR_GAIN * 14.0, 1.0), "en plus petit, sans s'emballer"
    assert len(out) <= 3
    t_straight = t   # you straighten your head
    while (want := g.mirror(t, lean, 0.0 - lean, True)) is None:
        t += 0.25
    assert want == 0.0 and t - t_straight >= gaze.MIRROR_STRAIGHT_S - 0.25, "il se redresse, un peu plus tard"
    assert g.mirror(t + 0.25, 0.0, 0.0, True) is None, "deja droit : rien a renvoyer"
    assert g.mirror(20.0, 0.0, 30.0, False) is None, "pas pendant un mouvement"
    big, lean = gaze.Gaze(), 0.0
    for k in range(20):
        want = big.mirror(k * 0.25, lean, 60.0 - lean, True)
        lean = lean if want is None else want
    assert lean == gaze.MIRROR_MAX_DEG, "borne"
    assert gaze.Gaze().mirror(0.0, 0.0, 5.0, True) is None, "a peine penchee : rien"


def test_follows_you_out_of_view():
    import gaze
    g = gaze.Gaze()
    assert g.gone(0.0, (0.5, 0.5), True) is None
    assert g.gone(0.5, None, True) is None and g.gone(2.0, None, True) is None, "disparu au milieu : rien"
    g.gone(3.0, (0.92, 0.5), True)
    assert g.gone(3.5, None, True) is None, "pas tout de suite (detection qui clignote)"
    assert g.gone(4.2, None, True) == "right"
    assert g.gone(5.0, None, True) is None, "une seule fois"
    g.gone(6.0, (0.05, 0.5), True)
    assert g.gone(7.5, None, True) is None, "pas plus d'une fois par FOLLOW_EVERY_S"
    g.gone(30.0, (0.05, 0.5), True)
    assert g.gone(30.5, None, False) is None and g.gone(32.0, None, True) is None, "c'est lui qui tournait"


def test_dance_on_request():
    assert moves.wants_dance("Rocky, danse !") and moves.wants_dance("Dance, Rocky")
    assert moves.wants_dance("Fais-nous une danse")
    assert moves.wants_dance("Tu aimes danser ?") is None and moves.wants_dance("Tu danses bien") is None
    assert moves.wants_dance("J'adore ta danse") is None and moves.wants_dance("C'est la danse des canards") is None
    assert moves.wants_dance("Arrête de danser") is False and moves.wants_dance("stop dancing") is False
    assert moves.wants_dance("Rocky, arrête la danse") is False


def test_body_pose_and_breathing():
    sent = []

    class Link:
        autonomous = True
        dry_run = False

        def status(self):
            return {"standing": True}

        def look_tilt(self, **pose):
            sent.append(pose)

        def send(self, cmd, quiet=False, **fields):
            sent.append(cmd)

    body = RockyBody(Link(), log=lambda *_: None)
    body._set_layer("gaze", {"tilt": 0.8}, None, True)
    body._set_layer("space", {"back": 1.0}, None, False)
    assert sent[-1]["tilt"] == 0.8 and sent[-1]["back"] == 1.0 and body.back == 1.0, "chacun son axe"
    assert body.posed()
    body._set_layer("inspect", {"back": -1.0}, None, False)
    assert body.back == 1.0, "il recule (tu es trop pres) : examiner attend"
    body._set_layer("space", None, None, False)
    assert body.back == -1.0, "plus trop pres : il examine"
    body._set_layer("mood", {"roll": 0.6, "height": -1.0}, None, False)
    body._set_layer("mirror", {"roll": -0.5}, None, False)
    assert body.roll == 0.6 and body.height == -1.0, "l'emotion passe avant l'imitation"
    body._set_layer("mood", None, None, False)
    assert body.roll == -0.5 and body.height == 0.0, "puis l'imitation reprend"
    n = len(sent)
    body._set_layer("gaze", {"yaw": 0.3}, None, True)
    assert body.tilt == 0.8 and body.yaw == 0.3 and len(sent) == n + 1, "merge : le nez reste leve"
    body._set_layer("gaze", {"yaw": 0.3}, None, True)
    assert len(sent) == n + 1, "rien de change : rien d'envoye"
    body.pointing = True
    body._set_layer("mood", {"height": 1.0}, None, False)
    assert body.height == 0.0 and len(sent) == n + 1, "patte tendue : la posture attend"
    body.pointing = False
    body.layers = {"mood": ({"height": 1.0}, time.time() - 1.0)}
    body.queue = queue.Queue()   # (the body thread waits on the old one: nothing is consumed)
    body.expire()
    assert ("layer", ("mood", None, None, False)) in list(body.queue.queue)
    body.expire()
    assert len(list(body.queue.queue)) == 1, "une seule demande de retrait"
    body.queue.queue.clear()
    body.layers = {}
    body._apply()
    assert not body.posed()
    assert body.inhale() and sent[-1] == "rocky_inhale" and body.nod_until > time.time(), "les gestes attendent"
    body.working = True
    assert not body.inhale(), "pas par-dessus un mouvement"
    body.working = False
    body.forget_pose()
    assert body.tilt == body.roll == 0.0


def test_perks_up_when_called():
    import gaze
    g = gaze.Gaze()
    g.t_yaw = 9.9   # he just moved: normally he would wait YAW_EVERY_S
    g.perk(10.0)
    face = (0.5 + 10.0 / gaze.HFOV_DEG, 0.5)   # 10 deg to the right
    want = g.yaw(10.0, 0.0, face, True)
    assert want == round(10.0 / gaze.YAW_RANGE_DEG, 2), "tout l'ecart d'un coup, sans attendre"
    assert g.yaw(10.25, want, face, True) is None, "une seule fois"


def test_shared_attention():
    import gaze
    assert gaze.head_turn(((100, 100), (140, 100)), (120, 120)) == 0.0, "de face"
    assert gaze.head_turn(((140, 100), (100, 100)), (136, 120)) == 0.4, "tourne vers la droite de l'image"
    assert gaze.head_turn(((100, 100), (106, 100)), (105, 110)) is None, "visage trop loin"
    assert gaze.head_turn(((609, 72), (638, 71)), (637, 81), (609, 56, 31, 46), 640) is None, "coupe par le bord"
    g = gaze.Gaze()
    face = (0.5, 0.4)
    t = 0.0
    while g.attend(t, 0.5, True) is None:
        t += 0.25
        assert t < 3.0
    assert t >= gaze.SHARE_HOLD_S, "pas un simple coup d'oeil"
    look = g.look(t, True, face)
    assert look[0] > 0.8, "ses yeux partent du meme cote"
    assert g.yaw(t, 0.0, face, True) is None, "le corps attend un peu"
    assert g.yaw(t + gaze.SHARE_BODY_S + 0.05, 0.0, face, True) == gaze.YAW_MAX, "puis suit"
    t += 1.0
    g.attend(t, 0.0, True)                    # you look at him again
    g.attend(t + gaze.SHARE_END_S + 0.1, 0.0, True)
    assert g.look(t + 1.0, True, face) == face, "il te regarde de nouveau"
    assert g.attend(t + 5.0, -0.5, True) is None and g.attend(t + 6.5, -0.5, True) is None, \
        "pas plus d'une fois par SHARE_EVERY_S"
    h = gaze.Gaze()
    for k in range(10):
        h.attend(k * 0.25, 0.2, True)
    assert h.share is None, "tete a peine tournee : rien"


def test_follows_what_moves():
    import motion
    m = motion.MotionWatch()
    frame = np.full((480, 640, 3), 90, np.uint8)
    assert m.update(frame) is None, "premiere image"
    assert m.update(frame.copy()) is None, "rien ne bouge"
    ball = frame.copy()
    ball[300:360, 480:540] = 230
    x, y = m.update(ball)
    assert abs(x - 0.8) < 0.05 and abs(y - 0.69) < 0.05
    assert m.update(np.full((480, 640, 3), 200, np.uint8)) is None, "toute l'image change : la lumiere"


def test_examines_what_you_show():
    assert moves.wants_inspect("Regarde ça, Rocky") and moves.wants_inspect("C'est ma gourde")
    assert moves.wants_inspect("Qu'est-ce que c'est ?")
    assert not moves.wants_inspect("Regarde autour de toi") and not moves.wants_inspect("Regarde-moi")


def test_reacts_to_your_words_and_laugh():
    assert moves.feeling_from_words("Malheureusement le chat est malade") == "sad"
    assert moves.feeling_from_words("C'est génial !") == "happy"
    assert moves.feeling_from_words("C'est pas génial") is None, "negation"
    assert moves.feeling_from_words("Waouh, regarde") == "amazed"
    assert moves.feeling_from_words("Il fait beau") is None
    for t in ("Ha ha ha !", "Hahaha", "(Rires)", "[rires]", "mdr", "*laughs*"):
        assert moves.is_laugh(t), t
    for t in ("Le chat", "Hamburger", "Ah bon ?", "J'ai acheté un hamac"):
        assert not moves.is_laugh(t), t


def test_one_small_move_at_a_time():
    sent = []

    class Link:
        autonomous = True
        dry_run = False

        def send(self, cmd, quiet=False, **fields):
            sent.append((cmd, fields))

    body = RockyBody(Link(), log=lambda *_: None)
    assert body.perk() and sent[-1] == ("rocky_inhale", {"rise": 0.15, "fall": 0.7, "amp": 1.3})
    assert not body.inhale(), "le sursaut joue encore : pas d'a-coup"
    body.flourish_until = 0.0
    assert body.laugh() and sent[-1][0] == "rocky_laugh"

def _claps(times, total, rate=16000, level=0.3, seed=0):
    """Synthetic claps: short noise bursts (~15 ms decay) at these times."""
    rng = np.random.default_rng(seed)
    audio = rng.normal(0, 0.002, int(total * rate)).astype(np.float32)
    n = int(0.08 * rate)
    env = np.exp(-np.arange(n) / (0.015 * rate)).astype(np.float32)
    for t in times:
        i = int(t * rate)
        audio[i:i + n] += level * rng.normal(0, 1, n).astype(np.float32) * env[:len(audio[i:i + n])]
    return audio


def test_tapped_rhythm():
    import rhythm
    taps = [1.0, 1.4, 1.8, 2.0, 2.2]   # ta ta ta-ta-ta
    audio = _claps(taps, 3.4)
    found = rhythm.onsets(audio)
    assert len(found) == 5 and all(abs(a - b) < 0.02 for a, b in zip(found, taps))
    gaps = rhythm.pattern(audio)
    assert gaps and all(abs(g - e) < 0.02 for g, e in zip(gaps, (0.4, 0.4, 0.2, 0.2))), gaps
    assert rhythm.pattern(audio[: int(2.6 * 16000)]) is None, "pas encore fini"
    assert rhythm.pattern(_claps(taps, 5.0)) is None, "deja fini depuis longtemps : deja repete"
    assert rhythm.pattern(_claps([1.0, 1.5], 3.0)) is None, "deux coups : pas un rythme"
    assert rhythm.pattern(_claps([1.0], 2.5)) is None and not rhythm.more_taps(_claps([1.0], 2.0)), \
        "un coup seul : un sursaut"
    assert rhythm.more_taps(_claps([1.0, 1.4], 2.0))
    # Speech: sustained syllables (150 ms), same rate
    rng = np.random.default_rng(1)
    speech = rng.normal(0, 0.002, int(3.4 * 16000)).astype(np.float32)
    for t in taps:
        i = int(t * 16000)
        speech[i:i + 2400] += 0.2 * rng.normal(0, 1, 2400).astype(np.float32)
    assert rhythm.pattern(speech) is None, "des syllabes ne sont pas des claquements"


def test_wave_in_the_gestures():
    import ast
    # rocky_voice needs torch (XTTS): its constants are read from the source
    with open(os.path.join(ROCKY_DIR, "rocky_voice.py"), encoding="utf-8") as f:
        tree = ast.parse(f.read())
    consts = {n.targets[0].id: ast.literal_eval(n.value) for n in tree.body
              if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name)
              and n.targets[0].id in ("GESTURES", "LOOK_WORDS", "MOOD_POSES")}
    assert "wave" in consts["GESTURES"] and "coucou" in consts["LOOK_WORDS"]
    assert moves.wants_wave_check("Coucou Rocky !") and moves.wants_wave_check("Salut")
    assert not moves.wants_wave_check("Regarde ça")
    assert moves.parse_wave("[wave: yes]") and not moves.parse_wave("[wave: no]") and not moves.parse_wave("")
    import rocky_face
    from rocky_body import POSE_KEYS
    moods = consts["MOOD_POSES"]
    assert set(moods) <= set(rocky_face.EXPRESSIONS)
    assert all(set(p) <= set(POSE_KEYS) and all(-1.6 <= v <= 1.6 for v in p.values()) for p in moods.values()), \
        "au-dela, le robot coupe (control_modes.LEAN_MAX_FRAC)"


def test_expressions_demo():
    import expressions_demo as demo
    import rocky_face
    names = [n for n, _, _ in demo.SEQUENCE]
    assert set(names) <= set(rocky_face.EXPRESSIONS) and len(set(names)) == len(names), "une fois chacune"
    assert all(n in demo.NAMES_FR for n in names)
    assert all(names[i] != names[i + 1] for i in range(len(names) - 1))
    consts = demo.voice_constants("MOOD_POSES")
    assert demo.brain_settings.ROBOT_WS.startswith("ws://") and "sad" in consts["MOOD_POSES"]

def test_emphasis_is_rare():
    from rocky_speak import EMPHASIS_EVERY, has_emphasis, limit_emphasis
    assert limit_emphasis("Bien bien bien ! Robot content.", []) == "Bien bien bien ! Robot content.", "la premiere passe"
    assert limit_emphasis("Bien bien bien !", ["Ami ! Bien bien bien."]) == "Bien !", "pas deux de suite"
    assert limit_emphasis("Je t'entends bien, bien bien.", ["Bon, bon."]) == "Je t'entends bien."
    old = ["Bien bien bien."] + ["Pierre dure."] * (EMPHASIS_EVERY - 1)
    assert has_emphasis(limit_emphasis("Danger danger danger !", old)), "assez de repliques depuis"
    assert limit_emphasis("Mauvais mauvais. Bien bien bien.", []) == "Mauvais mauvais. Bien.", "une par replique"
    assert limit_emphasis("Bien bien !", [], said=["Incroyable incroyable."]) == "Bien !", "deja une dans celle-ci"
    # no "bien bien bien" next to "Fabien" (it rhymes)
    assert limit_emphasis("Fabien est la. Bien bien bien !", []) == "Fabien est la. Bon bon bon !"
    assert limit_emphasis("Bien, bien, bien.", [], said=["Ami Fabien !"]) == "Bon bon bon."
    assert limit_emphasis("Bien bien bien !", []) == "Bien bien bien !", "sans son prenom : inchange"
    # "Bien bien bien ! Je suis bien. Fabien, tu es la." (the name comes later in the reply)
    assert limit_emphasis("Bien bien bien ! Je suis bien.", [], rhyme=True) == "Bon bon bon ! Je suis bien."
    from rocky_speak import rhymes_with_bien
    assert rhymes_with_bien("Fabien") and rhymes_with_bien("fabien ") and not rhymes_with_bien("Alice")
    assert not rhymes_with_bien(None)
    assert rocky_line("C'est super !", True, "fr") == "C'est super !", "super reste super"

def test_nose_stays_up_while_moving():
    sent = []

    class Link:
        autonomous = True
        dry_run = False

        def status(self):
            return {"standing": True}

        def look_tilt(self, **pose):
            sent.append(pose)

    body = RockyBody(Link(), log=lambda *_: None)
    body.queue = queue.Queue()   # (nothing is run by the body thread)
    body._set_layer("gaze", {"tilt": 0.8, "yaw": 0.4}, None, True)
    body._set_layer("mood", {"height": -1.0}, None, False)
    body.clear_layers()
    assert body.queue.get_nowait() == ("layers_clear", True)
    body._clear_layers(True)
    assert body.tilt == 0.8 and body.yaw == 0.0 and body.height == 0.0, "corps droit, nez toujours leve"

def test_memory_rejects_what_only_holds_now(tmp_path):
    from memory import only_now
    for f in ("New human is here", "Une nouvelle humaine est là", "Fabien est près du meuble blanc",
              "Nouvelle créature humaine", "Fabien est assis maintenant"):
        assert only_now(f), f
    for f in ("Nouvelle créature humaine nommée Alice", "New human named Alice", "Fabien a un chat poilu",
              "Le chat a une grande tour blanche", "Fabien a parfois des lunettes"):
        assert not only_now(f), f
    mem = memory.RockyMemory(path=str(tmp_path / "m.json"))
    assert not mem.add("New human is here") and mem.add("Alice est une humaine que Fabien connaît")

def test_worn_shoe_does_not_count():
    """The "black shoe" was your feet in socks."""
    assert "worn by a person" in moves.locate_prompt("the black shoe")
    assert "the black shoe on its own" in moves.locate_prompt("the black shoe")
    for person in ("the small human", "Fabien", "the new Luma with long hair", "the girl in the black dress"):
        assert "worn by a person" not in moves.locate_prompt(person), person
    assert "{" not in moves.locate_prompt("the red box"), "tout est rempli"

def test_follows_your_face_not_someone_elses():
    """You at the edge (0.39, uncertain), Alice in the center (0.20)."""
    import faces
    ff = faces.FaceBook.friend_face
    you, her = (10, 50, 35, 40), (290, 60, 28, 34)
    assert ff([(None, 0.39, you, None), (None, 0.20, her, None)], "Fabien") == you
    assert ff([("Fabien", 0.61, you, None), (None, 0.36, her, None)], "Fabien") == you, "reconnu"
    assert ff([(None, 0.39, you, None), (None, 0.33, her, None)], "Fabien") is None, "trop proches : on ne sait pas"
    assert ff([(None, 0.25, her, None)], "Fabien") is None, "inconnu"
    assert ff([("Alice", 0.7, her, None)], "Fabien") is None
    assert ff([(None, 0.39, you, None), ("Alice", 0.7, her, None)], "Fabien") == you, "Alice reconnue : pas toi"
    assert ff([(None, 0.39, you, None)], None) is None

def test_does_not_describe_the_cat_again():
    from rocky_speak import drop_stale
    recent = ["Créature poilue. Elle dort. Très calme.", "Longs fils blancs. Capteurs de mouvement, question ?"]
    assert drop_stale("Créature avec poils. Elle dort.", recent) == "", "deja dit (poils = poilue)"
    assert drop_stale("Fils blancs longs. Nez rose.", recent) == "Nez rose.", "le neuf reste"
    assert drop_stale("Petite créature humaine. Elle est petite !", recent) == \
        "Petite créature humaine. Elle est petite !", "les mots generiques ne comptent pas"
    assert drop_stale("Je cherche.", recent) == "Je cherche.", "phrase trop courte : gardee"
    assert drop_stale("Poils orange. Poils orange encore.", []) == "Poils orange.", "dans la meme replique aussi"
    old = recent + ["a", "b", "c", "d"]
    assert drop_stale("Créature poilue. Elle dort.", old) != "", "assez de repliques depuis"


def test_misses_from_a_session():
    """Misses from a real session."""
    # "OK Google, mets la musique": not for Rocky
    for other in ("Ok Google made la musique", "OK Google stop", "Hey Siri, quelle heure", "Alexa, pause"):
        assert wake.for_other_assistant(other), other
    for mine in ("Rocky, regarde Google", "Ok Rocky, google ça", "C'est ok, Google marche"):
        assert not wake.for_other_assistant(mine), mine
    # Missed movement words
    assert moves.move_from_words("Tiens, Rocky, cherche-toi la manette s'il te plaît", False) == "search"
    assert moves.move_from_words("il faut que tu regardes à gauche.", False) == "turn_left"
    # A single "never seen" face right after recognizing you: most likely you (bad frame)
    import faces
    lone = [(None, 0.27, (0, 0, 76, 76))]
    assert "never seen" not in faces.FaceBook.note(lone, "Fabien", 16.0)
    assert "never seen" in faces.FaceBook.note(lone, "Fabien", faces.LONE_FACE_RECENT_S + 5)
    assert "never seen" in faces.FaceBook.note(lone + [("Fabien", 0.7, (0, 0, 80, 80))], "Fabien", 0.0)
    # Topic of a spontaneous comment
    p = moves.subject_prompt(["the black tripod", "the green ball"])
    assert "the black tripod; the green ball" in p and "nothing yet" in moves.subject_prompt([])
    assert moves.parse_subject("The blue lamp.") == "the blue lamp"
    assert moves.parse_subject("NONE") is None and moves.parse_subject("") is None
    assert moves.parse_subject("a " * 10) is None
    from rocky_speak import rocky_transform_fr
    assert rocky_transform_fr("Je arrive. Fabien, je suis là.") == "J'arrive. Fabien, je suis là."
    assert moves.already_talked("a man holding a device", ["the black tripod", "a man holding a device"])
    assert moves.already_talked("a microphone", ["a black microphone"])
    assert not moves.already_talked("a man holding a device", ["a man kneeling", "white lamp"])
    assert not moves.already_talked("a white lamp", [])


def test_wait_request():
    """[move: wait]: the LLM understands the request; the guard rejects
    questions and "attends, regarde" (false positives seen in a test run)."""
    for ok in ("Attends, je vais chercher un truc.", "Bouge pas, je reviens.", "Deux minutes Rocky, je téléphone.",
               "Chut, ne parle plus un moment.", "Reste là, j'arrive.", "Tu peux m'attendre deux minutes ?",
               "Wait here, I will be right back."):
        assert moves.wait_plausible(ok), ok
    for no in ("Attends... tu vois le chat ?", "Attends, regarde ça !", "Tu as vu la porte ?", None, ""):
        assert not moves.wait_plausible(no), no
    import features
    assert "wait" in features.FEATURES


def test_timer_photo_voice_time_requests():
    """Timer, photo, voice, time, "regarde Alice", hide and seek."""
    # Timer
    assert moves.parse_timer("10 min, take the cake out") == (600.0, "take the cake out")
    assert moves.parse_timer("1.5 h laundry") == (5400.0, "laundry")
    assert moves.parse_timer("cancel") == ("cancel", None) and moves.parse_timer("tomorrow") is None
    assert moves.say_duration(250) == "4 min 10 s" and moves.say_duration(3725) == "1 h 2 min"
    assert moves.wants_timer_cancel("Laisse tomber le rappel du gâteau, je l'ai sorti.")
    assert not moves.wants_timer_cancel("Laisse tomber.")
    assert not moves.wait_plausible("Rocky, rappelle-moi dans dix minutes de sortir le gâteau du four.")
    # Time: only when you talk about it, never because of a note
    assert moves.wants_time("Il est quelle heure ?") and moves.wants_time("On est quel jour ?")
    assert not moves.wants_time("Je suis heureux") and not moves.wants_time("Regarde. (It is time to look.)")
    import time as _t
    t = _t.mktime((2026, 10, 12, 17, 42, 0, 0, 0, -1))
    assert moves.now_words(t) == "Monday 12 October 2026, 17:42"
    # Voice: only if your sentence is about his voice (he kept repeating [voice: slower])
    assert moves.voice_plausible("Parle plus fort, je ne t'entends pas bien.")
    assert not moves.voice_plausible("Laisse tomber le rappel du gâteau.")
    # "Regarde Alice": a known face, your words are enough
    assert moves.look_at_from_words("Regarde Alice, elle est là.", ["Alice", "Fabien"]) == "Alice"
    assert moves.look_at_from_words("Dis bonjour à Alice !", ["Alice"]) == "Alice"
    assert moves.look_at_from_words("Alice est là", ["Alice"]) is None
    assert moves.look_at_from_words("Regarde le chat", ["Alice"]) is None
    # Hide and seek
    assert moves.move_from_words("On joue à cache-cache ?", False) == "hide_seek"
    b = moves.HideSeek()
    assert b.decide(None) and b.decide((0.4, 0.5)) == [] and "hide and seek" in b.end_prompt
    import rocky_face
    assert "closed" in rocky_face.EXPRESSIONS
    # Command written without brackets: never spoken
    assert rocky_line("Move: look", True, "fr") == ""
    assert rocky_line("Move: wait. Je reste ici.", True, "fr") == "Je reste ici."


def test_requested_face():
    """[face: X]: only expressions the eye can show."""
    import ast
    import rocky_face
    with open(os.path.join(ROCKY_DIR, "rocky_voice.py"), encoding="utf-8") as f:
        tree = ast.parse(f.read())
    c = {n.targets[0].id: ast.literal_eval(n.value) for n in tree.body
         if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name)
         and n.targets[0].id in ("FACE_ASK_NAMES", "FACE_ALIASES", "FACE_ASK_S")}
    assert set(c["FACE_ASK_NAMES"]) <= set(rocky_face.EXPRESSIONS)
    assert set(c["FACE_ALIASES"].values()) <= set(c["FACE_ASK_NAMES"])
    assert set(c["FACE_ASK_S"]) <= set(c["FACE_ASK_NAMES"])


def test_aim_with_turned_body():
    """The body turns toward you (yaw) then straightens before pointing; the
    aim must be computed in the frame of the straightened body."""
    from rocky_body import IMAGE_PX_PER_DEG, TILT_IMAGE_SHIFT, YAW_DEG, aim_neutral
    assert aim_neutral(0.5, 0.5, {}) == (320.0, 0.5), "corps droit : rien ne change"
    x, _ = aim_neutral(0.5, 0.5, {"yaw": 0.8})
    assert abs(x - (320 + 0.8 * YAW_DEG * IMAGE_PX_PER_DEG)) < 1e-6 and x > 320, "tourne a droite : plus a droite"
    x, _ = aim_neutral(0.5, 0.5, {"yaw": -0.5})
    assert x < 320
    _, y = aim_neutral(0.5, 0.5, {"tilt": 1.0})
    assert abs(y - (0.5 - TILT_IMAGE_SHIFT)) < 1e-9, "nez leve : comme avant"
    _, y_nose = aim_neutral(0.5, 0.5, {"nose": -1.0})
    assert y_nose > 0.5, "nez baisse (triste) : la chose est plus haute qu'elle n'y paraissait"


def test_command_guards():
    """He piled up earlier commands or made up a name (seen in a test run)."""
    assert moves.timer_plausible("Rocky, rappelle-moi dans dix minutes de sortir le gâteau.")
    assert moves.timer_plausible("Dans 5 minutes, dis-moi d'aller voir le four.")
    assert not moves.timer_plausible("On joue à cache-cache ?")
    assert moves.photo_plausible("Tu peux me prendre en photo ?") and not moves.photo_plausible("Regarde ça")
    assert moves.name_in_words("Alice", "Regarde Alice, elle est là.")
    assert not moves.name_in_words("Alice", "Regarde qui est là ! (Face recognition: Alice.)")
    from rocky_speak import OLD_PROMPT_NOTE, history_text
    assert history_text("Et là ? (Camera image attached. ...) (Face recognition: a (b).)") == "Et là ?"
    assert history_text("(Your friend says nothing. Long internal prompt...)") == OLD_PROMPT_NOTE


def test_find_and_photograph():
    """"Trouve le chat et prends-le en photo": a search, then the photo."""
    t = "Trouve le chat et prends-le en photo"
    assert moves.move_from_words(t, False) == "search" and moves.photo_plausible(t)
    assert "{thing}" in moves.SEARCH_PHOTO_PROMPT


def test_real_rocky_voice_and_whole_synthesis():
    """Effect on the whole chunk (same duration), and vc.speak_reply(whole=...):
    non-streamed synthesis, effect applied, sound pushed to the player."""
    import pytest
    pytest.importorskip("librosa")
    pytest.importorskip("TTS")   # full rocky_voice: only in .venv-tts
    import types
    import rocky_voice
    import voice_core as vc
    rate = vc.TTS_RATE
    tone = (0.3 * np.sin(2 * np.pi * 180 * np.arange(rate) / rate)).astype(np.float32)

    import torch

    class Model:
        def __init__(self, derail=0):
            self.texts, self.derail = [], derail

        def inference_stream(self, text, *a, **kw):
            self.texts.append(text)
            n = 60 if self.derail else 1   # derails: never stops
            if self.derail:
                self.derail -= 1
            for _ in range(n):
                yield torch.ones(rate // 4) * 0.2

    pushed = []
    player = types.SimpleNamespace(push=pushed.append)
    args = types.SimpleNamespace(max_pause=0.35, tts_max_piece=100, language="fr", speed=1.0)
    stats = {"sentences": []}
    m = Model()
    vc.speak_reply(m, (None, None), ["Je simplifie. Pour vous."], player, args, {"speed": 1.0}, stats,
                   whole=lambda a: a * 0.5)
    assert stats["sentences"] == ["Je simplifie. Pour vous."] and "t_first_audio" in stats
    assert m.texts == ["Je simplifie. Pour vous."], "le morceau tel que livre (un blanc entre phrases sinon)"
    assert any(len(p) and abs(float(np.max(p)) - 0.1) < 1e-3 for p in pushed), "effet applique au bloc"
    m = Model(derail=1)
    a = vc.render_capped(m, (None, None), "Votre esprit limité.", "fr", {"speed": 1.0}, 0.35)
    assert len(m.texts) == 2 and len(a) / rate < 2.0, "deraille : refaite, et la 2e est bonne"
    m = Model(derail=5)
    a = vc.render_capped(m, (None, None), "Votre esprit limité.", "fr", {"speed": 1.0}, 0.35)
    assert len(m.texts) == 2 and len(a) / rate <= vc.WHOLE_S_PER_CHAR * 20 + vc.WHOLE_S_BASE + 0.01, "coupee"

    # "Rocky est juste Rocky Puma.": cut after the last word of the text
    def whisper_hearing(*words):
        segs = [types.SimpleNamespace(words=[types.SimpleNamespace(word=w, start=s, end=e) for w, s, e in words])]
        return types.SimpleNamespace(transcribe=lambda *a, **k: (segs, None))

    voice = np.full(int(2.0 * rate), 0.3, np.float32)
    out = vc.trim_tail(whisper_hearing((" Rocky", 0.0, 0.5), (" juste", 0.5, 0.8), (" Rocky.", 0.8, 1.2),
                                       (" Puma.", 1.3, 1.8)), voice, "Rocky est juste Rocky.", "fr")
    assert abs(len(out) / rate - (1.2 + vc.TAIL_KEEP_S)) < 0.01, "coupe apres le 2e Rocky"
    # "Bad idea.": Whisper ends "idea" at 0.5 s, the voice at 0.75 s, then a
    # pause and an invented syllable: cut at the pause, not inside the word
    bad = np.zeros(int(1.6 * rate), np.float32)
    bad[:int(0.75 * rate)] = 0.3
    bad[int(0.9 * rate):int(1.4 * rate)] = 0.3
    out = vc.trim_tail(whisper_hearing((" Bad", 0.0, 0.25), (" idea.", 0.25, 0.5)), bad, "Bad idea.", "en")
    assert abs(len(out) / rate - 0.75) < 0.02, "cut at the pause after idea"
    whole = bad.copy()
    whole[int(0.9 * rate):] = 0.0
    assert len(vc.trim_tail(whisper_hearing((" Bad", 0.0, 0.25), (" idea.", 0.25, 0.5)), whole, "Bad idea.",
                            "en")) == len(whole), "word ends after Whisper's end, nothing invented: untouched"
    assert len(vc.trim_tail(whisper_hearing((" Rocky.", 0.0, 1.9)), voice, "Rocky est juste Rocky.", "fr")) \
        == len(voice), "rien apres : intact"
    assert len(vc.trim_tail(whisper_hearing((" Bonjour", 0.0, 0.5)), voice, "Rocky est juste Rocky.", "fr")) \
        == len(voice), "dernier mot pas retrouve : intact"
    assert len(vc.trim_tail(whisper_hearing((" Rocky", 0.0, 0.4), (" Puma", 0.5, 1.9)), voice,
                            "Rocky est juste Rocky.", "fr")) == len(voice), "seulement le 1er Rocky entendu : intact"

    # Live ("Incroyable incroyable ! en demande a Marne..."): the start plays right
    # away, the end waits for the check, and what is cut never plays
    class Streamer:
        def inference_stream(self, *a, **kw):
            for _ in range(12):
                yield torch.ones(rate // 4) * 0.2   # 3 s

    pushed, seen = [], []
    player = types.SimpleNamespace(push=pushed.append)

    def cut_last_second(audio, text):
        seen.append((len(audio), text))
        return audio[:-rate]

    text = "Elle regarde l'appareil. Incroyable incroyable !"
    args.stream_chunk = args.first_stream_chunk = 20
    vc.speak_reply(Streamer(), (None, None), [text], player, args, {"speed": 1.0},
                   {"sentences": []}, check=cut_last_second)
    hold = int(vc.HOLD_FROM * vc.EXPECT_S_PER_CHAR * len(text) * rate)
    assert len(pushed[0]) <= hold, "le debut part avant la fin de la synthese"
    assert seen and seen[0][1] == text and abs(sum(len(p) for p in pushed) - (seen[0][0] - rate)) < rate // 10, \
        "la seconde coupee ne sort pas"

    # checked_voice off: only the end of the reply (LLM done) is checked
    import llm
    real_stream = llm.stream_chat
    llm.stream_chat = lambda *a, **k: (t for t in ["Une phrase assez longue pour partir seule tout de suite. ",
                                                   "Technologie tres avancee. ", "Bon bon."])
    try:
        pieces = list(vc.stream_sentences("m", [], 4, 400, min_chars=50, first_min_chars=30))
    finally:
        llm.stream_chat = real_stream
    assert [isinstance(p, vc.FinalPiece) for p in pieces] == [False, True], pieces
    seen.clear()
    vc.speak_reply(Streamer(), (None, None), pieces, player, args, {"speed": 1.0}, {"sentences": []},
                   check=cut_last_second, check_final_only=True)
    assert [t for _, t in seen] == [pieces[1]], "the 1st chunk plays unchecked, the last one is checked"


# ---- Voice recognition (voice_id.py) ----------------------------------------
def test_voice_note_only_when_it_is_not_you():
    import voice_id
    note = voice_id.note
    assert note("Fabien", 0.7, "Fabien") == "", "toi : rien a dire (c'est le cas par defaut)"
    assert note(None, 0.25, "Fabien") == "", "incertain : rien"
    assert note(None, None, "Fabien") == "", "phrase trop courte : rien"
    assert "not Fabien's voice" in note(None, 0.05, "Fabien")
    assert "do not guess" in note(None, 0.05, "Fabien"), "pas de prenom invente (Alice, chat_check)"
    assert "Zoe said this" in note("Zoe", 0.6, "Fabien"), "une autre voix connue : son nom"
    assert note(None, 0.05, None) == "", "sans ton prenom, pas de note"


def test_voice_profile_learned_only_when_sure():
    import voice_id

    class Book(voice_id.VoiceBook):
        def __init__(self):   # without the ONNX model or any file
            self.people, self.saved = {"Fabien": [np.ones(4, np.float32) / 2]}, 0

        def save(self):
            self.saved += 1

    b = Book()
    e = np.array([0.5, 0.5, 0.5, 0.5], np.float32)
    assert not b.learn("Fabien", e, 3.0, voice_id.LEARN - 0.01), "pas assez sur"
    assert not b.learn("Fabien", e, voice_id.LEARN_MIN_S - 0.1, 0.9), "trop court"
    assert not b.learn("Zoe", e, 3.0, 0.9), "voix pas enregistree"
    assert b.learn("Fabien", e, 3.0, 0.9) and len(b.people["Fabien"]) == 2 and b.saved == 1
    for _ in range(voice_id.MAX_PER_PERSON + 5):
        b.learn("Fabien", e, 3.0, 0.9)
    assert len(b.people["Fabien"]) == voice_id.MAX_PER_PERSON, "les plus recentes seulement"


def test_repeated_question_new_take():
    """The same question ten times (takes for a video): his repetition filter
    dropped his answer and he described the room instead."""
    from rocky_speak import is_retake
    earlier = ["Est-ce que tu penses que les humains devraient avoir peur des IA ?", "Oui."]
    assert is_retake("est-ce que tu penses que les humains devraient avoir peur des IA?", earlier)
    assert is_retake("Est-ce que tu penses que les humains devraient avoir port des IA ?", earlier), "Whisper"
    assert not is_retake("Est-ce que les robots vont un jour se revolter contre les humains ?", earlier)
    assert not is_retake("Oui.", earlier), "les phrases courtes ne comptent pas"


def test_takes_photo_and_left_right():
    assert moves.wants_photo("Take a photo please.") and moves.wants_photo("Tiens, prends-moi un photo, Rocky.")
    assert moves.wants_photo("Can you take a picture of me please?") and not moves.wants_photo("C'est une photo.")
    assert moves.move_from_words("Hey, have a look on your left please.", False) == "turn_left"
    assert moves.move_from_words("Regarde à ta droite", False) == "turn_right"
    assert moves.side_in_words("Can you turn left please? Have a look around.") == "left"


def test_numbers_cut_at_silences():
    """"Un. Deux. Trois." rendered in one go, cut at the silences (a single
    word made XTTS invent syllables)."""
    import audio_split
    rate = 24000
    word = lambda s: (0.5 * np.sin(np.arange(int(s * rate)) * 0.07)).astype(np.float32)
    gap = lambda s: np.zeros(int(s * rate), np.float32)
    audio = np.concatenate([gap(0.1), word(0.4), gap(0.3), word(0.5), gap(0.05), word(0.1), gap(0.3), word(0.3), gap(0.1)])
    words = audio_split.split_on_pauses(audio, 3, rate)
    assert words and [round(len(w) / rate, 1) for w in words] == [0.5, 0.7, 0.4], "le petit blanc reste dans le mot"
    assert audio_split.split_on_pauses(audio, 5, rate) is None, "pas assez de blancs : on garde le rendu mot par mot"


def test_quirky_descriptions():
    """("Machine biologique poilue. Tres mou.") The quirky description is
    allowed when you show something or make him look, not on a real question;
    his [coin: thing = name] tag is parsed, and memory tells him to reuse that
    name when the thing comes back."""
    from rocky_speak import asks_what_held, parse_coin, wants_wtf
    assert wants_wtf("Regarde, c'est mon chat") and wants_wtf("Tiens, qu'est-ce que c'est ?")
    assert wants_wtf("Look at this!") and asks_what_held("Qu’est-ce que je tiens dans ma main ?")
    assert not wants_wtf("Est-ce que les humains devraient avoir peur des robots ?")
    assert not wants_wtf("Je suis vraiment voisin de toi"), "un mot entier, pas un bout de mot"
    assert parse_coin("the cat = machine biologique poilue") == ("the cat", "machine biologique poilue")
    assert parse_coin('fridge = "Boîte froide."') == ("fridge", "Boîte froide")
    assert parse_coin("just a cat") is None and parse_coin("cat =") is None
    assert "Rocky calls X" in memory.RockyMemory(path="nowhere.json").prompt_section()
    # Detection without a tag (real replies from a session)
    from rocky_speak import looks_like_wtf
    assert looks_like_wtf(["Large white structure.", "Many drawers.", "It stores things and hides them."])
    assert looks_like_wtf(["Fabien.", "Large biological machine.", "Skin soft material."])
    assert looks_like_wtf(["Lower limbs.", "Flesh and bone.", "They move you across ground."])
    assert not looks_like_wtf(["I take image now.", "Good good good."])
    assert not looks_like_wtf(["Friend!", "I in body now.", "Good good good."])
    assert not looks_like_wtf(["Fabien.", "Je vois Fabien.", "Très bien."])
    assert not looks_like_wtf(["Fabien, you work on machine.", "Many parts and wires."])


def test_reset_forgets_all_but_your_name(tmp_path):
    """L1 + Y (new take): memories and objects forgotten, old files kept
    alongside; the user's name stays."""
    import objects
    mem = memory.RockyMemory(path=str(tmp_path / "rocky_memory.json"))
    mem.add("Friend's name is Fabien")
    mem.add("Fabien has a black watch")
    mem.forget(keep=lambda fact: "Friend's name is" in fact)
    assert [f["fact"] for f in mem.facts] == ["Friend's name is Fabien"]
    assert [f["fact"] for f in memory.RockyMemory(path=mem.path).facts] == ["Friend's name is Fabien"], "sur disque"
    assert any(p.name.endswith(".bak.json") for p in tmp_path.iterdir()), "ancienne memoire gardee"
    n_bak = len(list(tmp_path.glob("*.bak.json")))
    mem.forget(keep=lambda fact: "Friend's name is" in fact)
    assert len(list(tmp_path.glob("*.bak.json"))) == n_bak, "rien de plus a garder : pas de nouvelle copie"
    book = objects.ObjectBook(folder=str(tmp_path / "objects"))
    book.add("the blue controller", objects.crop(np.zeros((40, 40, 3), np.uint8), (0.1, 0.1, 0.9, 0.9)))
    book.forget()
    assert book.names() == [] and objects.ObjectBook(folder=book.folder).names() == []
    assert any(p.name.endswith(".bak.json") for p in (tmp_path / "objects").iterdir())