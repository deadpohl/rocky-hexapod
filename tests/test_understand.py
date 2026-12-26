# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""What your words ask for (understand.py): camera, question, memory."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "brain"))

import understand  # noqa: E402
from memory import RockyMemory  # noqa: E402


@pytest.mark.parametrize("text", [
    "Qu'est-ce que tu vois ?", "Regarde ça !", "Est-ce que je porte des lunettes ?", "De quelle couleur est mon pull ?",
    "Combien de doigts je montre ?", "C'est quoi ça ?", "Où est mon chat ?", "Et ça ?", "Qu'est-ce que c'est ?", "C'est quoi ce truc ?",
    "Est-ce que tu saurais me reconnaître ?", "C'est qui lui ?", "On va te présenter un doudou.",
    "Au-dessus de la porte il y a une horloge.", "What is this?", "Tu me reconnais ?",
    "What do you see?", "What am I holding?", "How many fingers?"])
def test_needs_the_camera(text):
    assert understand.wants_view(text)


@pytest.mark.parametrize("text", [
    "Et toi, comment tu t'appelles ?", "Est-ce que je peux te donner un autre nom ?", "Bonjour Rocky, moi c'est Camille.",
    "Combien font sept plus cinq ?", "Raconte-moi d'où tu viens.", "Comment s'appelle mon chat ?", "On verra demain.",
    "Donc toi, c'est quoi ton nouveau prénom ?", "C'est quoi une étoile ?", "What is a star?", "Tu peux tourner à droite ?",
    "Tu veux qu'on te présente d'autres jouets ?", "What is your name?", "I see, thank you."])
def test_does_not_need_the_camera(text):
    assert not understand.wants_view(text)


def test_question():
    for t in ("Comment tu t'appelles ?", "Et toi, comment tu t'appelles", "What is your name"):
        assert understand.is_question(t)
    for t in ("Bonjour Rocky.", "Je m'appelle Camille."):
        assert not understand.is_question(t)


@pytest.fixture
def mem(tmp_path):
    return RockyMemory(str(tmp_path / "memory" / "m.json"))


def facts(mem):
    return [f["fact"] for f in RockyMemory(mem.path).facts]   # read from the disk, as at the next start


def test_name(mem):
    understand.store(mem, "Bonjour Rocky, moi c'est Camille, et toi ?")
    assert facts(mem) == ["Friend's name is Camille"]
    assert understand.store(mem, "Je m'appelle Camille.") == []
    understand.store(mem, "Je m'appelle Zoé.")   # a visitor
    assert facts(mem) == ["Friend's name is Camille", "Someone else is named Zoé"]
    understand.store(mem, "Non, je m'appelle Camila.")   # misheard
    assert "Friend's name is Camila" in facts(mem) and "Friend's name is Camille" not in facts(mem)


@pytest.mark.parametrize("text", ["Je m'appelle comment ?", "Moi c'est pareil.", "Moi c'est Bien.", "Comment je m'appelle ?",
                                  "Tu te souviens que mon chat s'appelle Pixel ?", "Tu t'appelles Rocky.",
                                  "Rappelle-moi dans dix minutes de sortir le gâteau."])
def test_nothing_to_store(mem, text):
    assert understand.store(mem, text) == []


def test_remember_word_for_word(mem):
    understand.store(mem, "Retiens que mon chat s'appelle Pixel.")
    understand.store(mem, "Tu peux retenir que je tiens un magasin ?")
    assert facts(mem) == ["Friend asked to remember: mon chat s'appelle Pixel",
                          "Friend asked to remember: je tiens un magasin"]


def test_names_for_whisper(mem):
    assert understand.hotwords("Rocky", mem) == understand.hotwords("Rocky", None) == "Rocky"
    understand.store(mem, "Moi c'est Camille.")
    understand.store(mem, "Retiens que mon chat s'appelle Pixel.")
    assert understand.hotwords("Rocky", mem) == "Rocky, Pixel, Camille"
