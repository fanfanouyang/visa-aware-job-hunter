"""SQLite ledger: job history, dedup fingerprints, statuses, discard log. Single file data/jobhunter.db."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from .models import Job

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    fingerprint TEXT PRIMARY KEY,
    title TEXT, company TEXT, country TEXT, city TEXT,
    salary_min REAL, salary_max REAL,
    url TEXT, source TEXT, posted_date TEXT, description TEXT,
    visa_evidence TEXT, visa_detail TEXT, salary_flag TEXT,
    score INTEGER, grade TEXT, breakdown TEXT,
    status TEXT DEFAULT 'new', found_date TEXT
);
CREATE TABLE IF NOT EXISTS jd_cache (
    fingerprint TEXT PRIMARY KEY, text TEXT, fetched_at TEXT
);
CREATE TABLE IF NOT EXISTS discards (
    fingerprint TEXT, title TEXT, company TEXT, country TEXT, city TEXT,
    salary_min REAL, salary_max REAL, url TEXT, source TEXT, posted_date TEXT,
    description TEXT, reason TEXT, rule TEXT, date TEXT,
    PRIMARY KEY (fingerprint, date)
);
"""


class Store:
    def __init__(self, path: str = "data/jobhunter.db"):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(path)
        self.conn.executescript(SCHEMA)

    def known(self, fingerprint: str) -> bool:
        cur = self.conn.execute("SELECT 1 FROM jobs WHERE fingerprint=?", (fingerprint,))
        return cur.fetchone() is not None

    def insert_job(self, j: Job) -> None:
        self.conn.execute(
            """INSERT OR IGNORE INTO jobs VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (j.fingerprint, j.title, j.company, j.country, j.city,
             j.salary_min, j.salary_max, j.url, j.source, j.posted_date,
             j.description, j.visa_evidence, j.visa_detail, j.salary_flag,
             j.score, j.grade, json.dumps(j.breakdown, ensure_ascii=False),
             j.status, j.found_date),
        )
        self.conn.commit()

    def log_discard(self, j: Job, rule: str, reason: str, date: str) -> None:
        self.conn.execute(
            "INSERT OR IGNORE INTO discards VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (j.fingerprint, j.title, j.company, j.country, j.city,
             j.salary_min, j.salary_max, j.url, j.source, j.posted_date,
             j.description, reason, rule, date),
        )
        self.conn.commit()

    def discards_on(self, date: str) -> list[dict]:
        cur = self.conn.execute(
            """SELECT title, company, country, city, salary_min, salary_max,
                      url, source, posted_date, rule, reason
               FROM discards WHERE date=?""", (date,))
        cols = ["title", "company", "country", "city", "salary_min", "salary_max",
                "url", "source", "posted_date", "rule", "reason"]
        return [dict(zip(cols, r)) for r in cur.fetchall()]

    def jobs_on(self, date: str) -> list[Job]:
        """All jobs found on a given date (including earlier runs that day), for the cumulative daily report."""
        cur = self.conn.execute(
            """SELECT title, company, country, city, salary_min, salary_max, url, source,
                      posted_date, description, visa_evidence, visa_detail, salary_flag,
                      score, grade, breakdown, status, found_date
               FROM jobs WHERE found_date=?""", (date,))
        out = []
        for r in cur.fetchall():
            j = Job(title=r[0], company=r[1], country=r[2], city=r[3],
                    salary_min=r[4], salary_max=r[5], url=r[6], source=r[7],
                    posted_date=r[8], description=r[9], visa_evidence=r[10],
                    visa_detail=r[11], salary_flag=r[12], score=r[13], grade=r[14],
                    breakdown=json.loads(r[15] or "{}"), status=r[16], found_date=r[17])
            out.append(j)
        return out

    def get_jd(self, fingerprint: str) -> str | None:
        cur = self.conn.execute("SELECT text FROM jd_cache WHERE fingerprint=?", (fingerprint,))
        row = cur.fetchone()
        return row[0] if row else None

    def put_jd(self, fingerprint: str, text: str, fetched_at: str) -> None:
        self.conn.execute("INSERT OR REPLACE INTO jd_cache VALUES (?,?,?)",
                          (fingerprint, text, fetched_at))
        self.conn.commit()

    def purge_mock(self) -> int:
        cur = self.conn.execute("DELETE FROM jobs WHERE source='mock'")
        self.conn.commit()
        return cur.rowcount

    def close(self):
        self.conn.close()
