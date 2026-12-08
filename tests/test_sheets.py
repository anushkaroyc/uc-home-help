from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from streamlit.testing.v1 import AppTest

from agent import interpret

from db import DEMO_ID, SHEET_HEADERS, SheetsStore, choose_proof
from seed import seed_sheet


class Worksheet:
    def __init__(self, title):
        self.title = title
        self.rows = []
        self.reads = 0

    def update_title(self, title):
        self.title = title

    def row_values(self, row):
        return self.rows[row - 1] if row <= len(self.rows) else []

    def update(self, *, range_name, values, value_input_option):
        assert range_name == "A1" and value_input_option == "RAW"
        self.rows[:len(values)] = deepcopy(values)

    def get_all_values(self):
        self.reads += 1
        return [[str(value) for value in row] for row in deepcopy(self.rows)]

    def append_row(self, row, *, value_input_option):
        assert value_input_option == "RAW"
        self.rows.append(deepcopy(row))

    def append_rows(self, rows, *, value_input_option):
        for row in rows:
            self.append_row(row, value_input_option=value_input_option)


@pytest.fixture
def mock_sheet(monkeypatch):
    sheets = [Worksheet("Sheet1")]
    spreadsheet = SimpleNamespace(id=str(uuid4()), worksheets=lambda: list(sheets))

    def add_worksheet(name, *, rows, cols):
        assert cols == len(SHEET_HEADERS[name])
        worksheet = Worksheet(name)
        sheets.append(worksheet)
        return worksheet

    spreadsheet.add_worksheet = add_worksheet
    open_by_key = Mock(return_value=spreadsheet)
    credentials = {"client_email": "fixture@example.invalid"}
    authorize = Mock(return_value=SimpleNamespace(open_by_key=open_by_key))
    monkeypatch.setattr("db.gspread.service_account_from_dict", authorize)
    store = SheetsStore(spreadsheet.id, credentials)
    authorize.assert_called_once_with(credentials, scopes=["https://www.googleapis.com/auth/spreadsheets"])
    open_by_key.assert_called_once_with(spreadsheet.id)
    return store, spreadsheet


def test_seed_header_and_vouch_counts_are_idempotent(mock_sheet):
    store, sheet = mock_sheet
    seed_sheet(sheet)
    seed_sheet(sheet)
    assert set(store.worksheets) == set(SHEET_HEADERS)
    assert {w.title for w in sheet.worksheets()} == set(SHEET_HEADERS)
    for name, columns in SHEET_HEADERS.items():
        assert store.worksheets[name].rows[0] == list(columns)
    assert len(store.worksheets["societies"].rows) == 2
    assert len(store.worksheets["vouches"].rows) == 12
    assert len(store.worksheets["professionals"].rows) == 22
    assert [pro.first_name for pro in store.professionals(DEMO_ID, "plumbing")] == ["Nivaro"]
    assert choose_proof(store.society(DEMO_ID), store.counts(DEMO_ID), "plumbing").count == 9


def test_case_insensitive_join_locality_vouches_and_cache_invalidation(mock_sheet):
    store, _ = mock_sheet
    oak = store.join("Oak Court", "560102", "HSR Layout, Bengaluru")
    elm = store.join("Elm Court", "560102", "HSR Layout, Bengaluru")
    assert store.join("oAK Court", "560102", "HSR Layout, Bengaluru")["id"] == oak["id"]
    assert len(store.societies("560102")) == 3

    votes = store.worksheets["vouches"]
    store.counts(oak["id"])
    first_read_count = votes.reads
    store.counts(oak["id"])
    assert votes.reads == first_read_count
    assert store.vouch(oak["id"], "plumbing", "1")
    assert not store.vouch(oak["id"], "plumbing", "1")
    assert next(r["count"] for r in store.counts(oak["id"]) if r["scope"] == "building") == 1
    for session in range(1, 6):
        assert store.vouch(elm["id"], "plumbing", str(session))
    proof = choose_proof(oak, store.counts(oak["id"]), "plumbing")
    assert proof.count == 5 and proof.place == oak["locality"] and not proof.sample


def test_event_row_writes_only_the_expected_fields(mock_sheet):
    store, _ = mock_sheet
    store.event("session", "ask")
    row = store.worksheets["events"].rows[-1]
    assert len(row) == len(SHEET_HEADERS["events"])
    assert row[1:4] == ["session", "ask", ""]

@pytest.fixture
def hosted_app(monkeypatch, mock_sheet):
    store, sheet = mock_sheet
    monkeypatch.delenv("UC_LOCAL_DEV", raising=False)
    make_client = Mock(return_value=object())
    agent = Mock(side_effect=lambda history, catalogue, **_: interpret(history, catalogue, local=True))
    monkeypatch.setattr("llm.make_client", make_client)
    monkeypatch.setattr("agent.interpret", agent)
    at = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"), default_timeout=10)
    at.secrets.update({"GROQ_API_KEY": "test", "SHEET_ID": sheet.id,
                       "gcp_service_account": {"client_email": "fixture@example.invalid"}})
    return at, store, agent


def ask_plumbing(at):
    at.run()
    assert not at.exception
    at.text_input(key="ask_text").set_value("kitchen sink choked water not going")
    next(b for b in at.button if b.label == "Find a service").click().run()
    assert not at.exception


def test_professional_request_explains_and_only_logs_one_event(hosted_app, monkeypatch):
    at, store, agent = hosted_app
    ask_plumbing(at)
    assert any("Recommended by your building" in item.value for item in at.markdown)
    assert any("sample data" == item.value for item in at.caption)
    assert any("If they can't take it" in item.value for item in at.caption)
    assert any("11 jobs in Demo Residency · 4.8★ from your neighbours" == item.value for item in at.text)
    assert agent.call_count == 1
    def unexpected_network(*args, **kwargs):
        pytest.fail("A request preview must not start a network connection")
    monkeypatch.setattr("socket.create_connection", unexpected_network)
    reads = {name: sheet.reads for name, sheet in store.worksheets.items()}
    all_rows = {name: deepcopy(sheet.rows) for name, sheet in store.worksheets.items()}
    next(b for b in at.button if b.label == "Request this professional").click().run()
    assert not at.exception
    assert agent.call_count == 1
    assert {name: sheet.reads for name, sheet in store.worksheets.items()} == reads
    for name, sheet in store.worksheets.items():
        if name == "events":
            assert sheet.rows[:-1] == all_rows[name]
            assert sheet.rows[-1][2:4] == ["pro_request_demo", "plumbing"]
        else:
            assert sheet.rows == all_rows[name]
    assert any("In the Urban Company app, this sends a request to Nivaro." in item.value
               and "This demo does not send any request." in item.value for item in at.info)
    assert any(item.proto.label == "See this service on Urban Company ↗"
               and item.proto.url == "https://www.urbancompany.com/" for item in at.get("link_button"))


def test_section_is_hidden_without_an_eligible_professional(hosted_app):
    at, store, _ = hosted_app
    sheet = store.worksheets["professionals"]
    columns = sheet.rows[0]
    for row in sheet.rows[1:]:
        if row[columns.index("category_key")] == "plumbing":
            row[columns.index("open_slots_next_48h")] = 0
    ask_plumbing(at)
    assert not any("Recommended by your building" in item.value for item in at.markdown)
    assert not any(b.label == "Request this professional" for b in at.button)
    assert any("9 sample homes" in item.value for item in at.info)
