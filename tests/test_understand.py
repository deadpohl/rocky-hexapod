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
    "What do you see?", "What am I holding?", "How many fingers?",
    "J'ai l'air comment ?", "Est-ce que je souris ?", "J'ai quoi sur la tête ?", "Qu'est-ce que j'ai dans la main ?",
    "Est-ce que tu m'as vu ?", "Tu peux me décrire ?", "Il y a quelqu'un avec moi ?", "Tu utilises la webcam ?", "Am I smiling?"])
def test_needs_the_camera(text):
    assert understand.wants_view(text)


@pytest.mark.parametrize("text", [
    "Et toi, comment tu t'appelles ?", "Est-ce que je peux te donner un autre nom ?", "Bonjour Rocky, moi c'est Camille.",
    "Combien font sept plus cinq ?", "Raconte-moi d'où tu viens.", "Comment s'appelle mon chat ?", "On verra demain.",
    "Donc toi, c'est quoi ton nouveau prénom ?", "C'est quoi une étoile ?", "What is a star?", "Tu peux tourner à droite ?",
    "Tu veux qu'on te présente d'autres jouets ?", "What is your name?", "I see, thank you.",
    "Tu veux jouer avec moi ?", "Tu me donnes l'heure ?", "Tu me trouves une blague ?", "Et maintenant ?",
    "La Terre tourne autour du soleil ?", "Pourquoi il fait nuit le soir ?"])
def test_does_not_need_the_camera(text):
    assert not understand.wants_view(text)


def test_camera_again():
    """"And now?" is about the image only after a question about the image."""
    for text in ("Et maintenant ?", "Tu es sûr ?", "And now?"):
        assert understand.wants_view(text, before=True) and not understand.wants_view(text)
    assert not understand.wants_view("Maintenant raconte-moi une histoire.", before=True)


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


@pytest.mark.parametrize("text", [
    "I can't remember the word.", "I remember when we went to Paris.", "I don't remember that day.", "I'll try to remember the word.",
    "Sorry, I never remember names.", "We remember that trip.", "Remember when we went to Paris?", "Remember when we went to Paris.",
    "Do you remember my cat?", "I don't forget my friends.", "I try and remember the names.",
    "Je retiens mal les noms.", "Je ne retiens pas les prénoms.", "J'ai du mal à retenir les prénoms.",
    "Je n'arrive pas à retenir le mot.", "Je n'oublie pas mes amis.", "On garde en mémoire les vacances."])
def test_talking_about_memory_is_not_a_request(mem, text):
    assert understand.store(mem, text) == []


@pytest.mark.parametrize("text,kept", [
    ("Remember that my cat is called Pixel.", "my cat is called Pixel"), ("Rocky, please remember my birthday is in May.", "my birthday is in May"),
    ("Can you remember that I run a shop?", "I run a shop"), ("I want you to remember that I like tea.", "I like tea"),
    ("Don't forget that I like tea.", "I like tea"), ("Hey Rocky remember to water the plants.", "water the plants"),
    ("My cat is hungry and remember that he is old.", "he is old"),
    ("I can't remember the word. Remember that I like tea.", "I like tea"),
    ("Souviens-toi que j'aime le thé.", "j'aime le thé"), ("Il faut retenir que j'aime le thé.", "j'aime le thé"),
    ("N'oublie pas que j'aime le thé.", "j'aime le thé"), ("Rocky, retiens bien que j'aime le thé.", "j'aime le thé"),
    ("Je retiens mal, alors retiens que j'aime le thé.", "j'aime le thé")])
def test_request_to_remember(mem, text, kept):
    understand.store(mem, text)
    assert facts(mem) == [f"Friend asked to remember: {kept}"]


def test_names_for_whisper(mem):
    assert understand.hotwords("Rocky", mem) == understand.hotwords("Rocky", None) == "Rocky"
    understand.store(mem, "Moi c'est Camille.")
    understand.store(mem, "Retiens que mon chat s'appelle Pixel.")
    assert understand.hotwords("Rocky", mem) == "Rocky, Pixel, Camille"


def test_needs_thought():
    for t in ("Pourquoi le ciel est bleu ?", "C'est quoi, une grand-mère ?", "À ton avis, un robot peut être triste ?",
              "Un kilo de plumes ou un kilo de fer, lequel est le plus lourd ?", "Bientôt, je vais te fabriquer un vrai corps.",
              "Why is the sky blue?", "What do you think about cats?"):
        assert understand.needs_thought(t), t
    for t in ("Comment tu t'appelles ?", "Comment ça va ?", "Avance un peu.", "Viens vers moi.", "Merci !", "How are you?",
              "Qu'est-ce que tu vois ?", "Tourne à droite s'il te plaît."):
        assert not understand.needs_thought(t), t


def test_people_you_name():
    assert understand.others("Ma fille s'appelle Léa.") == ["Friend said: Ma fille s'appelle Léa"]
    assert understand.others("Je te présente ma sœur Anna.") == ["Friend introduced someone named Anna"]
    for t in ("Comment s'appelle mon chat ?", "Voici mon chat.", "Elle s'appelle comment ?"):
        assert understand.others(t) == [], t


def _spoken(monkeypatch, *pieces):
    for package in ("sounddevice", "torch", "TTS"):
        pytest.importorskip(package)
    import voice_core as vc
    monkeypatch.setattr(vc.llm, "stream_chat", lambda *a, **k: (p for p in pieces))
    tags = []
    return " ".join(vc.stream_sentences("m", [], 8, 400, on_tag=lambda *a: tags.append(a))), tags


def test_silent_plan_is_never_spoken(monkeypatch):
    text, tags = _spoken(monkeypatch, "[think: a. b? c", ". d]\n\nLe ciel", " est bleu. Parce que l'air", " disperse la lumière.")
    assert text == "Le ciel est bleu. Parce que l'air disperse la lumière."
    assert tags == [("think", "a. b? c. d")]
    assert _spoken(monkeypatch, "[think: a. b? never closed")[0] == ""
    text, tags = _spoken(monkeypatch, "[think: She is 12 (6x2). In 4 years, 16.] Elle aura", " seize ans, ami.")
    assert text == "Elle aura seize ans, ami." and len(tags) == 1
    # A command closed with the wrong bracket holds nothing back
    text, tags = _spoken(monkeypatch, "[point: left) Regarde cette chose. ", "Elle est belle, ami.")
    assert text == "Regarde cette chose. Elle est belle, ami." and tags == [("point", "left")]


def test_command_without_its_name(monkeypatch):
    for said in ("[turn_left] Je tourne maintenant.", "Turn_left. Je tourne maintenant.", "[move: turn_left] Je tourne maintenant."):
        text, tags = _spoken(monkeypatch, said)
        assert "urn" not in text.replace("tourne", "") and "Je tourne maintenant." in text and tags == [("move", "turn_left")], said


def test_thought_note():
    assert understand.thought_note("Pourquoi le ciel est bleu ?") == understand.LONGER_NOTE
    assert understand.thought_note("Ma sœur a deux fois mon âge. Dans quatre ans, elle aura quel âge ?") == understand.PLAN_NOTE
    assert understand.thought_note("Pourquoi le ciel est bleu ?", "plan") == understand.PLAN_NOTE
    assert understand.thought_note("Avance un peu.") == ""
    # The note leaves the history with the other internal notes
    from rocky_speak import history_text
    assert history_text("Pourquoi ?" + understand.PLAN_NOTE) == "Pourquoi ?"


def test_no_emphasis_inside_an_explanation():
    from rocky_speak import rocky_transform_fr
    assert "triste triste" not in rocky_transform_fr("Un robot ne peut pas être triste comme les humains.")
    assert rocky_transform_fr("Je suis content !") == "Je suis content content content !"
