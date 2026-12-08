from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest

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
