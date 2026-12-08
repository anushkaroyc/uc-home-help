from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from db import SQLiteStore

APP = Path(__file__).resolve().parents[1] / "app.py"


@pytest.fixture
def preview(monkeypatch, tmp_path):
    monkeypatch.setenv("UC_LOCAL_DEV", "1")
    original = SQLiteStore.__init__
    def use_temp(self, _path):
        original(self, tmp_path / "app.sqlite3")
    monkeypatch.setattr(SQLiteStore, "__init__", use_temp)
    at = AppTest.from_file(str(APP), default_timeout=10).run()
    assert not at.exception
    return at


def ask(at, value):
    at.text_input(key="ask_text").set_value(value)
    next(b for b in at.button if b.label == "Find a service").click().run()
    assert not at.exception


def test_ask_to_public_link(preview):
    at = preview
    ask(at, "kitchen sink choked water not going")
    assert any(h.value == "Sink or drain blockage" for h in at.subheader)
    assert any("9 sample homes" in v.value for v in at.info)
    assert any(x.proto.url == "https://www.urbancompany.com/" for x in at.get("link_button"))
    next(b for b in at.button if b.label == "Used this service? Add a demo vouch").click().run()
    assert not at.exception
    next(b for b in at.button if b.label == "Ask something else").click().run()
    assert not any(h.value == "Sink or drain blockage" for h in at.subheader)
    ask(at, "smell of gas in kitchen")
    assert any("Safety first" in e.value for e in at.error)
    assert not at.get("link_button")


@pytest.mark.parametrize(("chip", "service"), [
    ("Kitchen sink choked", "Sink or drain blockage"),
    ("AC se paani tapak raha hai", "AC repair"),
    ("Need threading and waxing", "Waxing and threading"),
    ("Cockroaches in kitchen", "General pest control"),
])
def test_example_chip(preview, chip, service):
    at = preview
    next(b for b in at.button if b.label == chip).click().run()
    assert at.text_input(key="ask_text").value == chip
    next(b for b in at.button if b.label == "Find a service").click().run()
    assert any(h.value == service for h in at.subheader)
