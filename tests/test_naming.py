# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""Another name than Rocky: setting, spoken command, listening (naming.py, wake.py)."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "brain"))

import brain_settings  # noqa: E402
import naming  # noqa: E402
import wake  # noqa: E402


@pytest.mark.parametrize("text,name", [
    ("Rocky, maintenant tu t'appelles Caillou.", "Caillou"), ("Je veux t'appeler Zoé.", "Zoé"),
    ("Est-ce que je peux t'appeler Caillou ?", "Caillou"), ("Tu peux t'appeler Max ?", "Max"),
    ("Tu t'appelles comment ?", None), ("Tu t'appelles Rocky ?", None), ("Tu ne t'appelles pas Max.", None),
    ("Tu t'appelles Rocky.", "Rocky"), ("Ton nouveau nom est Jean-Luc.", "Jean-Luc"), ("Your new name is Bob.", "Bob"),
    ("I'll call you Monday.", None), ("I'll call you Monday morning.", None), ("Can I call you Friday?", None),
    ("I'll call you May 3rd.", None), ("Je vais t'appeler Lundi.", None), ("Je peux t'appeler Mardi ?", None),
    ("I'll call you Max.", "Max"), ("Can I call you Max?", "Max"), ("I'll call you Max from now on.", "Max"),
    ("I'll call you Friday from now on.", "Friday"), ("Désormais, je vais t'appeler Mardi.", "Mardi"),
    ("Your new name is April.", "April")])
def test_new_name(text, name):
    assert naming.new_name(text) == name


def test_name_setting(tmp_path, monkeypatch):
    path = str(tmp_path / "settings.conf")
    monkeypatch.setattr(brain_settings, "load", lambda p=path, load=brain_settings.load: load(path))
    assert brain_settings.robot_name() == "Rocky"
    (tmp_path / "settings.conf").write_text("# mine\nROBOT_HOST=10.0.0.2\n#ROCKY_NAME=Rocky\n", encoding="utf-8")
    brain_settings.save("ROCKY_NAME", "Zoé", path)
    assert brain_settings.robot_name() == "Zoé"
    brain_settings.save("ROCKY_NAME", "élan", path)
    assert brain_settings.robot_name() == "Élan"
    assert (tmp_path / "settings.conf").read_text(encoding="utf-8").count("\nROCKY_NAME=") == 1
    for bad in ("R2D2", "Jean Luc", "X", "a" * 21, "-Max", "Max-"):
        brain_settings.save("ROCKY_NAME", bad, path)
        assert brain_settings.robot_name() == "Rocky"
    brain_settings.save("ROCKY_NAME", None, path)
    assert (tmp_path / "settings.conf").read_text(encoding="utf-8") == "# mine\nROBOT_HOST=10.0.0.2\n#ROCKY_NAME=Rocky\n"


@pytest.fixture
def named():
    yield wake.set_name
    wake.set_name("Rocky")


def test_answers_to_the_new_name(named):
    named("Caillou")
    for text in ("Caillou, qu'est-ce que tu vois ?", "Kayou, viens.", "Cailloux, regarde !", "Qu'est-ce que tu fais, Caillou ?",
                 "Rocky, stop."):
        assert wake.split_wake(text)[0], text
    for text in ("Il fait beau aujourd'hui.", "Je vais à la cave.", "Ça caille ici."):
        assert not wake.split_wake(text)[0], text
    named("Zoé")
    assert wake.split_wake("Zoë, tu viens ?") == (True, "tu viens?")
    assert not wake.split_wake("Tu as vu le zoo ?")[0]
    named("Max")
    assert wake.split_wake("Max, viens.")[0] and not wake.split_wake("C'est ma bouteille.")[0]
    named("Jean-Luc")
    assert wake.split_wake("Jean-Luc, regarde.") == (True, "regarde.") and wake.split_wake("Jean Luc, regarde.")[0]
    named("Rocky")
    assert not wake.split_wake("Caillou, viens.")[0]


def test_prompt_with_another_name():
    assert naming.named_prompt("You are Rocky.", "Rocky") == "You are Rocky."
    assert naming.named_prompt("You are Rocky.", "Caillou").startswith("You are Caillou.")
