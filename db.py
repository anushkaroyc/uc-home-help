import re
import sqlite3
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from difflib import SequenceMatcher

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


class SupabaseStore:
    def __init__(self, url, key):
        from supabase import ClientOptions, create_client
        self.client = create_client(url, key, options=ClientOptions(
            auto_refresh_token=False, persist_session=False, postgrest_client_timeout=2.5,
        ))

    def society(self, society_id):
        rows = self.client.table("societies").select("*").eq("id", society_id).limit(1).execute().data
        return next(iter(rows), None)

    def societies(self, pincode):
        return self.client.table("societies").select("*").eq("pincode", pincode).execute().data

    def join(self, name, pincode, locality):
        from postgrest.exceptions import APIError
        try:
            row = {"name": name, "pincode": pincode, "locality": locality}
            return self.client.table("societies").insert(row).execute().data[0]
        except APIError as exc:
            if exc.code != "23505":
                raise
            return match_name(name, self.societies(pincode))

    def counts(self, society_id):
        return self.client.rpc("uc_vouch_counts", {"p_society_id": society_id}).execute().data

    def vouch(self, society_id, category_key, session_id):
        row = {"society_id": society_id, "category_key": category_key,
               "session_id": session_id, "source": "user"}
        result = self.client.table("vouches").upsert(
            row, on_conflict="session_id,society_id,category_key,source", ignore_duplicates=True
        ).execute()
        return bool(result.data)

    def event(self, session_id, event_type, category_key=None):
        self.client.table("events").insert({"session_id": session_id, "event_type": event_type,
                                             "category_key": category_key}).execute()
