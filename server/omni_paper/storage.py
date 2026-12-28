"""Private durable journal. Never persist credentials or provider response bodies."""

import hashlib
import json
import sqlite3
import threading
import time
from pathlib import Path

from .paper_source import Paper


def digest(*values):
    return hashlib.sha256(
        json.dumps(values, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()
    ).hexdigest()


def usage():
    return dict(
        requests=0,
        retries=0,
        reportedRequests=0,
        cacheReportedRequests=0,
        reused=0,
        savedTokens=0,
    )


class Store:
    def __init__(self, directory):
        root = Path(directory).expanduser()
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.path = root / "translations.sqlite3"
        self.lock = threading.RLock()
        self.db = sqlite3.connect(self.path, check_same_thread=False)
        self.db.executescript("""
            PRAGMA auto_vacuum=INCREMENTAL;
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, meta TEXT, updated REAL);
            CREATE TABLE IF NOT EXISTS sources(id TEXT PRIMARY KEY, archive BLOB, markdown TEXT);
            CREATE TABLE IF NOT EXISTS cache(key TEXT PRIMARY KEY, text TEXT, tokens INTEGER);
            CREATE TABLE IF NOT EXISTS slots(job TEXT, n INTEGER, key TEXT, text TEXT,
                PRIMARY KEY(job,n));
            CREATE INDEX IF NOT EXISTS used ON slots(key);
            CREATE TABLE IF NOT EXISTS settings(id INTEGER PRIMARY KEY, data TEXT);
        """)

    def get(self, job):
        with self.lock:
            row = self.db.execute("SELECT meta FROM jobs WHERE id=?", (job,)).fetchone()
            if not row:
                raise KeyError(job)
            return json.loads(row[0])

    def recent(self):
        with self.lock:
            return [
                json.loads(row[0])
                for row in self.db.execute(
                    """SELECT meta FROM jobs WHERE id IN (SELECT id FROM sources)
                    OR id IN (SELECT id FROM jobs ORDER BY updated DESC LIMIT 100)
                    ORDER BY updated DESC"""
                )
            ]

    def save(self, state, paper=None, slot=None, cache=None, release=False, slots=None, caches=None):
        job = state["job"]
        with self.lock, self.db:
            if paper:
                self.db.execute(
                    "INSERT INTO sources VALUES (?,?,?)",
                    (job, paper.archive, paper.markdown),
                )
            if slot:
                self.db.execute(
                    "INSERT OR REPLACE INTO slots VALUES (?,?,?,?)", (job, *slot)
                )
            if slots:
                self.db.executemany(
                    "INSERT OR REPLACE INTO slots VALUES (?,?,?,?)",
                    [(job, *item) for item in slots],
                )
            if cache:
                self.db.execute("INSERT OR REPLACE INTO cache VALUES (?,?,?)", cache)
            if caches:
                self.db.executemany("INSERT OR REPLACE INTO cache VALUES (?,?,?)", caches)
            self.db.execute(
                "INSERT OR REPLACE INTO jobs VALUES (?,?,?)",
                (job, json.dumps(state, ensure_ascii=False), time.time()),
            )
            if release:
                self.db.execute("DELETE FROM sources WHERE id=?", (job,))
                self.db.execute("UPDATE slots SET text=NULL WHERE job=?", (job,))

    def paper(self, state):
        with self.lock:
            row = self.db.execute(
                "SELECT archive, markdown FROM sources WHERE id=?", (state["job"],)
            ).fetchone()
            if not row:
                raise ValueError("source")
            return Paper(state["name"], row[1], row[0], state["main"], slot_version=state.get("slotVersion", 1))

    def completed(self, job):
        with self.lock:
            return {
                n: (key, text)
                for n, key, text in self.db.execute(
                    "SELECT n,key,text FROM slots WHERE job=? AND text IS NOT NULL",
                    (job,),
                )
            }

    def lookup(self, key):
        with self.lock:
            return self.db.execute(
                "SELECT text,tokens FROM cache WHERE key=?", (key,)
            ).fetchone()

    def manage(self, job=None):
        with self.lock, self.db:
            if job:
                state = self.get(job)
                if state["state"] not in ("complete", "sample"):
                    raise ValueError("active")
                self.db.execute(
                    "DELETE FROM cache WHERE key IN (SELECT key FROM slots WHERE job=?)",
                    (job,),
                )
            count, size = self.db.execute(
                "SELECT count(*),sum(length(CAST(text AS BLOB))) FROM cache"
            ).fetchone()
            return dict(
                entries=count,
                textBytes=size or 0,
                databaseBytes=self.path.stat().st_size,
            )

    def settings(self, data=None):
        with self.lock, self.db:
            if data is not None:
                self.db.execute(
                    "INSERT OR REPLACE INTO settings VALUES (1,?)", (json.dumps(data),)
                )
            row = self.db.execute("SELECT data FROM settings WHERE id=1").fetchone()
            return json.loads(row[0]) if row else {}
