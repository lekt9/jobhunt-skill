"""Local tracker. Code writes it. It is not a place for passwords or bank facts.

Columns the commands print: name, link, amount, deadline, eligibility, status.
Applied is written only after a confirmed submit reply. The file lives under
`.granthunt/` and is gitignored.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS programs (
    program_key TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    link TEXT NOT NULL,
    amount TEXT NOT NULL DEFAULT '',
    deadline TEXT NOT NULL DEFAULT '',
    eligibility TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT '',
    score REAL,
    reason TEXT NOT NULL DEFAULT '',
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
    program_key: str,
    name: str,
    link: str,
    amount: str,
    deadline: str,
    eligibility: str,
    status: str,
    source: str,
    score: float | None,
    reason: str,
) -> None:
    if not program_key:
        return
    stamp = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    with connect(path) as con:
        con.execute(
            """
            INSERT INTO programs (
                program_key, name, link, amount, deadline, eligibility, status, source, score, reason, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(program_key) DO UPDATE SET
                name=excluded.name,
                link=excluded.link,
                amount=excluded.amount,
                deadline=excluded.deadline,
                eligibility=excluded.eligibility,
                status=excluded.status,
                source=excluded.source,
                score=excluded.score,
                reason=excluded.reason,
                updated_at=excluded.updated_at
            """,
            (program_key, name, link, amount, deadline, eligibility, status, source, score, reason, stamp),
        )


def rows(path: Path) -> list[dict[str, str]]:
    with connect(path) as con:
        found = con.execute(
            "SELECT name, link, amount, deadline, eligibility, status FROM programs ORDER BY name"
        ).fetchall()
    return [dict(row) for row in found]


def state_for(decision: str, application_status: str = "", *, hold: bool = False) -> str:
    if application_status == "applied":
        return "Applied"
    if decision == "skip":
        return "Skipped"
    # A fee, equity stake, ID check, CAPTCHA, or sign-in stays with the person.
    if application_status == "needs_you" or decision == "review" or hold:
        return "Needs you"
    if application_status == "declined":
        return "Ready"
    if application_status == "dry_run" or decision == "apply":
        return "Ready"
    return "Skipped"
