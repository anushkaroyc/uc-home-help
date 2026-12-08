import re
import sqlite3
import uuid
from collections import defaultdict
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from difflib import SequenceMatcher
from threading import RLock

import gspread
import streamlit as st

from professionals import demo_rows, recommend_professionals

DEMO_ID = "1188fcd2-8a03-4595-8640-86b176113a53"
DEMO_COUNTS = {
    "cleaning": 21, "plumbing": 9, "electrical": 7, "ac_appliance": 12, "pest_control": 6,
    "salon_women": 14, "salon_men": 5, "spa_massage": 4, "carpentry": 3, "painting": 2,
    "water_purifier": 4,
}
THRESHOLD = 5


def valid_pincode(value):
    return bool(re.fullmatch(r"[0-9]{6}", value))


def clean_label(value):
    value = " ".join(value.split())
    if not 2 <= len(value) <= 80 or not all(c.isalnum() or c in " ,.'-–&()" for c in value):
        raise ValueError("Enter a building or locality name between 2 and 80 characters.")
    if re.search(r"\b[0-9]{6,}\b|\b(?:flat|unit|apt)\s+[a-z-]*\d", value, re.I):
        raise ValueError("Use the building or locality name without a phone or flat number.")
    return value


def match_name(name, rows):
    return next((row for row in rows if row["name"].casefold() == name.casefold()), None)


def similar_names(name, rows):
    return [r for r in rows if not r["is_demo"]
            and SequenceMatcher(None, name.casefold(), r["name"].casefold()).ratio() >= 0.87]


@dataclass(frozen=True)
class Proof:
    place: str
    count: int
    sample: bool


def choose_proof(society, counts, category):
    """Show demo seeds and self-reports separately, with a threshold for each real scope."""
    for scope, place in (("building", society["name"]), ("locality", society["locality"])):
        sample_count = sum(r["count"] for r in counts if r["scope"] == scope
                           and r["category_key"] == category and r["source"] == "sample")
        user_count = sum(r["count"] for r in counts if r["scope"] == scope
                         and r["category_key"] == category and r["source"] == "user")
        if user_count >= THRESHOLD:
            return Proof(place, user_count, False)
        if sample_count >= THRESHOLD and society["is_demo"]:
            return Proof(place, sample_count, True)
    return None


class SQLiteStore:
    def __init__(self, path):
        self.path = path
        with self.connection() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS societies (
                    id TEXT PRIMARY KEY, name TEXT NOT NULL COLLATE NOCASE,
                    pincode TEXT NOT NULL, locality TEXT NOT NULL, is_demo INTEGER NOT NULL,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP, UNIQUE(name, pincode)
                );
                CREATE TABLE IF NOT EXISTS vouches (
                    id TEXT PRIMARY KEY, society_id TEXT NOT NULL REFERENCES societies(id),
                    category_key TEXT NOT NULL, source TEXT NOT NULL, session_id TEXT NOT NULL,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(session_id, society_id, category_key, source)
                );
                CREATE TABLE IF NOT EXISTS events (
                    id TEXT PRIMARY KEY, session_id TEXT NOT NULL, event_type TEXT NOT NULL,
                    category_key TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP
                );
            """)
            db.execute("INSERT OR IGNORE INTO societies (id,name,pincode,locality,is_demo) VALUES (?,?,?,?,1)",
                       (DEMO_ID, "Demo Residency", "560102", "HSR Layout, Bengaluru"))
            db.executemany("INSERT OR IGNORE INTO vouches (id,society_id,category_key,source,session_id) VALUES (?,?,?,'sample',?)",
                           [(str(uuid.uuid4()), DEMO_ID, key, f"sample-{key}-{i}")
                            for key, count in DEMO_COUNTS.items() for i in range(1, count + 1)])

    @contextmanager
    def connection(self):
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            with db:
                yield db
        finally:
            db.close()

    def society(self, society_id):
        with self.connection() as db:
            row = db.execute("SELECT * FROM societies WHERE id = ?", (society_id,)).fetchone()
            return dict(row) if row else None

    def societies(self, pincode):
        with self.connection() as db:
            return [dict(r) for r in db.execute("SELECT * FROM societies WHERE pincode = ?", (pincode,))]

    def join(self, name, pincode, locality):
        with self.connection() as db:
            db.execute("INSERT OR IGNORE INTO societies (id,name,pincode,locality,is_demo) VALUES (?,?,?,?,0)",
                       (str(uuid.uuid4()), name, pincode, locality))
        return match_name(name, self.societies(pincode))

    def counts(self, society_id):
        sql = """
          SELECT category_key, 'building' AS scope, source, COUNT(*) AS count
          FROM vouches WHERE society_id = ? GROUP BY category_key, source
          UNION ALL
          SELECT v.category_key, 'locality', v.source, COUNT(DISTINCT v.session_id)
          FROM societies s JOIN societies n ON lower(n.locality) = lower(s.locality)
          AND n.pincode = s.pincode AND n.is_demo = s.is_demo
          JOIN vouches v ON v.society_id = n.id
          WHERE s.id = ? GROUP BY v.category_key, v.source
        """
        with self.connection() as db:
            return [dict(r) for r in db.execute(sql, (society_id, society_id))]

    def professionals(self, society_id, category_key):
        return recommend_professionals(demo_rows(DEMO_ID), society_id, category_key)

    def vouch(self, society_id, category_key, session_id):
        with self.connection() as db:
            return db.execute(
                "INSERT INTO vouches (id,society_id,category_key,source,session_id) VALUES (?,?,?,'user',?) "
                "ON CONFLICT (session_id,society_id,category_key,source) DO NOTHING",
                (str(uuid.uuid4()), society_id, category_key, session_id)).rowcount == 1

    def event(self, session_id, event_type, category_key=None):
        with self.connection() as db:
            db.execute("INSERT INTO events (id,session_id,event_type,category_key) VALUES (?,?,?,?)",
                       (str(uuid.uuid4()), session_id, event_type, category_key))


SHEET_HEADERS = {
    "societies": ("id", "name", "pincode", "locality", "is_demo", "created_at"),
    "vouches": ("id", "society_id", "category_key", "source", "session_id", "created_at", "count"),
    "events": ("id", "session_id", "event_type", "category_key", "created_at"),
    "professionals": (
        "id", "society_id", "category_key", "first_name", "building_jobs", "neighbour_rating",
        "open_slots_next_48h", "source", "created_at",
    ),
}
SHEETS_WRITE_LOCK = RLock()


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def open_spreadsheet(sheet_id, credentials):
    scope = ["https://www.googleapis.com/auth/spreadsheets"]
    return gspread.service_account_from_dict(credentials, scopes=scope).open_by_key(sheet_id)


def uncached_rows(worksheet):
    values = worksheet.get_all_values()
    if not values:
        return []
    headers = values[0]
    return [dict(zip(headers, row)) for row in values[1:] if any(row)]


@st.cache_data(ttl=30, show_spinner=False)
def cached_rows(spreadsheet_id, name, _worksheet):
    return uncached_rows(_worksheet)


def is_demo(row):
    return str(row.get("is_demo", "")).strip().lower() == "true"


class SheetsStore:
    def __init__(self, sheet_id, credentials):
        from seed import seed_sheet

        sheet = open_spreadsheet(sheet_id, credentials)
        self.sheet_id = sheet_id
        self.worksheets = seed_sheet(sheet)

    def _read(self, name):
        return cached_rows(self.sheet_id, name, self.worksheets[name])

    def _append(self, name, row):
        worksheet = self.worksheets[name]
        try:
            worksheet.append_row([row.get(key) if row.get(key) is not None else "" for key in SHEET_HEADERS[name]],
                                 value_input_option="RAW")
        finally:
            if name != "events":
                cached_rows.clear(self.sheet_id, name, worksheet)

    def society(self, society_id):
        return next((row | {"is_demo": is_demo(row)} for row in self._read("societies")
                     if row["id"] == society_id), None)

    def societies(self, pincode):
        return [row | {"is_demo": is_demo(row)} for row in self._read("societies")
                if row["pincode"] == pincode]

    def join(self, name, pincode, locality):
        with SHEETS_WRITE_LOCK:
            fresh = uncached_rows(self.worksheets["societies"])
            match = match_name(name, (r for r in fresh if r["pincode"] == pincode))
            if match:
                return match | {"is_demo": is_demo(match)}
            row = {"id": str(uuid.uuid4()), "name": name, "pincode": pincode,
                   "locality": locality, "is_demo": False, "created_at": timestamp()}
            self._append("societies", row)
            return row

    def counts(self, society_id):
        societies = self._read("societies")
        home = next((r for r in societies if r["id"] == society_id), None)
        if home is None:
            return []
        nearby = {r["id"] for r in societies if r["pincode"] == home["pincode"]
                  and r["locality"].casefold() == home["locality"].casefold()
                  and is_demo(r) == is_demo(home)}
        totals = defaultdict(int)
        seen = set()
        for vote in self._read("vouches"):
            location, category, source, session = (
                vote["society_id"], vote["category_key"], vote["source"], vote["session_id"],
            )
            if location not in nearby or source not in {"user", "sample"}:
                continue
            weight = int(vote["count"]) if source == "sample" else 1
            for scope in (("building", "locality") if location == society_id else ("locality",)):
                marker = (scope, category, source, session)
                if marker not in seen:
                    totals[(scope, category, source)] += weight
                    seen.add(marker)
        return [{"scope": scope, "category_key": category, "source": source, "count": count}
                for (scope, category, source), count in totals.items()]

    def professionals(self, society_id, category_key):
        return recommend_professionals(self._read("professionals"), society_id, category_key)

    def vouch(self, society_id, category_key, session_id):
        with SHEETS_WRITE_LOCK:
            rows = uncached_rows(self.worksheets["vouches"])
            if any(r["source"] == "user" and
                   (r["society_id"], r["category_key"], r["session_id"]) ==
                   (society_id, category_key, session_id) for r in rows):
                return False
            self._append("vouches", {
                "id": str(uuid.uuid4()), "society_id": society_id, "category_key": category_key,
                "source": "user", "session_id": session_id, "created_at": timestamp(), "count": 1,
            })
            return True

    def event(self, session_id, event_type, category_key=None):
        self._append("events", {"id": str(uuid.uuid4()), "session_id": session_id, "event_type": event_type,
                                "category_key": category_key, "created_at": timestamp()})
