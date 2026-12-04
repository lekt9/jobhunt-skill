"""Local tracker. Code writes it. It is not a place for passwords.

States follow JobHunt: a job is Applied only after a confirmation, and Needs you
means a person has to finish it. The file lives under `.jobhunt/` and is gitignored.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    url TEXT PRIMARY KEY,
    source TEXT NOT NULL,
    company TEXT NOT NULL DEFAULT '',
    role TEXT NOT NULL DEFAULT '',
    location TEXT NOT NULL DEFAULT '',
    apply_url TEXT NOT NULL DEFAULT '',
    state TEXT NOT NULL,
    score REAL,
    reason TEXT NOT NULL DEFAULT '',
    salary TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL
);
"""


def connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    return con


def upsert(
    path: Path,
    *,
    url: str,
    source: str,
    company: str,
    role: str,
    location: str,
    apply_url: str,
    state: str,
    score: float | None,
    reason: str,
    salary: str,
) -> None:
    if not url:
        return
    stamp = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    with connect(path) as con:
        con.execute(
            """
            INSERT INTO jobs (url, source, company, role, location, apply_url, state, score, reason, salary, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(url) DO UPDATE SET
                source=excluded.source,
                company=excluded.company,
                role=excluded.role,
                location=excluded.location,
                apply_url=excluded.apply_url,
                state=excluded.state,
                score=excluded.score,
                reason=excluded.reason,
                salary=excluded.salary,
                updated_at=excluded.updated_at
            """,
            (url, source, company, role, location, apply_url, state, score, reason, salary, stamp),
        )


def state_for(decision: str, application_status: str = "") -> str:
    if application_status == "applied":
        return "Applied"
    if application_status in {"needs_you"}:
        return "Needs you"
    if application_status == "declined":
        return "Ready"
    if decision == "apply":
        return "Ready"
    return "Skipped"
