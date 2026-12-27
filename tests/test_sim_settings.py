# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""Name picked in the extended simulator: what the brain will read."""
import os

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SIM = os.path.join(ROOT, "sim")


@pytest.fixture
def settings(monkeypatch, tmp_path):
    monkeypatch.syspath_prepend(SIM)
    from extended import settings as module
    monkeypatch.setattr(module, "PATH", str(tmp_path / "settings.conf"))
    return module


def test_other_settings_are_kept(settings):
    with open(settings.PATH, "w", encoding="utf-8") as f:
        f.write("# my robot\nROBOT_HOST=localhost\nROCKY_NAME=Zoé\nVIDEOS_DIR=\n")
    settings.set_name("Nova")
    assert settings.name() == "Nova"
    with open(settings.PATH, encoding="utf-8") as f:
        assert f.read() == "# my robot\nROBOT_HOST=localhost\nVIDEOS_DIR=\nROCKY_NAME=Nova\n"


def test_brain_reads_the_same_file(settings, monkeypatch, tmp_path):
    import importlib.util
    spec = importlib.util.spec_from_file_location("brain_settings_for_test", os.path.join(ROOT, "brain", "brain_settings.py"))
    brain = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(brain)
    monkeypatch.undo()
    assert brain.PATH == settings.PATH
    monkeypatch.setattr(settings, "PATH", str(tmp_path / "settings.conf"))
    settings.set_name("l'Étoile")
    assert brain.load(settings.PATH) == {"ROCKY_NAME": "L'Étoile"}


def test_rename_and_back(settings):
    assert settings.name() == "Rocky"
    settings.set_name(" nova ")
    assert settings.name() == "Nova"
    settings.set_name("")
    with open(settings.PATH, encoding="utf-8") as f:
        assert f.read() == ""
    settings.set_name("Zoé")
    settings.set_name("Rocky")
    assert settings.name() == "Rocky"


@pytest.mark.parametrize("name", ["A", "R2D2", "Jean Paul", "Nova-", "a" * 21, "No\nROBOT_HOST=x", "Nova#", None, 3])
def test_wrong_names_are_refused(settings, name):
    settings.set_name("Zoé")
    with pytest.raises(ValueError):
        settings.set_name(name)
    assert settings.name() == "Zoé"


def test_route(settings, monkeypatch):
    pytest.importorskip("flask_sock")
    from types import SimpleNamespace
    from extended.robot import VirtualServer
    from flask import Flask
    server = VirtualServer.__new__(VirtualServer)
    server.app, server.sim = Flask("test"), None
    server.sock = SimpleNamespace(route=lambda _: lambda f: f)
    monkeypatch.setattr("extended.robot.robot_server.HexapodServer.setup_routes", lambda self: None)
    server.setup_routes()
    web = server.app.test_client()
    assert web.get("/sim/name").json == {"name": "Rocky"}
    assert web.post("/sim/name", json={"name": "nova"}).json == {"name": "Nova"}
    assert web.post("/sim/name", json={"name": "R2D2"}).status_code == 400 and web.post("/sim/name", json=3).status_code == 400
    assert web.get("/sim/name").json == {"name": "Nova"}
