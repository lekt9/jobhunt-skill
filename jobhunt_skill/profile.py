"""Profile, contact, screening answers, and scope. Same fields JobHunt saved on disk.

Nothing here is fetched from the network. Missing screening answers stay empty:
apply will not invent them.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from jobhunt_skill.salary import parse_salary_floor

CONTACT_FIELDS = ("name", "email", "phone", "location", "links")
SCREENING_FIELDS = (
    "work_auth",
    "sponsorship",
    "notice_period",
    "expected_salary",
    "current_salary",
    "years_experience",
    "relocate",
)
_SKILL_STOP = {
    "and", "or", "the", "for", "with", "from", "your", "you", "our", "basic", "used",
    "not", "soft", "skills", "languages", "frameworks", "cloud", "infra", "native",
    "conversational", "associate", "honours", "tools", "including", "plus",
}


@dataclass
class Profile:
    text: str
    summary: str
    skills: list[str]
    contact: dict
    screening: dict
    salary_floor: float
    avoid: list[str] = field(default_factory=list)
    keywords: list[str] = field(default_factory=list)
    path: str = ""

    def screening_value(self, topic: str) -> str:
        return str(self.screening.get(topic) or "").strip()


def load_profile(
    path: Path,
    *,
    contact_path: Path | None = None,
    screening_path: Path | None = None,
    scope_path: Path | None = None,
) -> Profile:
    text = path.read_text(encoding="utf-8")
    folder = path.parent
    contact = _read_json(contact_path or folder / "contact.json")
    screening = _read_json(screening_path or folder / "screening.json")
    contact = {key: contact.get(key, "" if key != "links" else []) for key in CONTACT_FIELDS}
    if isinstance(contact["links"], str):
        contact["links"] = [line.strip() for line in contact["links"].splitlines() if line.strip()]
    screening = {key: str(screening.get(key) or "").strip() for key in SCREENING_FIELDS}
    avoid, keywords = _scope(scope_path) if scope_path else ([], [])
    floor_text = screening["expected_salary"] or _salary_line(text)
    return Profile(
        text=text,
        summary=_section(text, "Summary"),
        skills=_skills(_section(text, "Skills")),
        contact=contact,
        screening=screening,
        salary_floor=parse_salary_floor(floor_text),
        avoid=avoid,
        keywords=keywords,
        path=str(path),
    )


def _read_json(path: Path) -> dict:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"{path} is not JSON") from exc
    if not isinstance(data, dict):
        raise ValueError(f"{path} must be a JSON object")
    return data


def _section(text: str, heading: str) -> str:
    pattern = re.compile(rf"^##\s+{re.escape(heading)}\s*$", re.I | re.M)
    match = pattern.search(text)
    if not match:
        return ""
    rest = text[match.end() :]
    nxt = re.search(r"^##\s+", rest, re.M)
    body = rest[: nxt.start()] if nxt else rest
    return body.strip()


def _skills(section: str) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()
    for token in re.findall(r"[A-Za-z][A-Za-z0-9+#.]{1,}", section):
        if token.casefold() in _SKILL_STOP:
            continue
        if token.islower():
            continue
        if len(token) < 2:
            continue
        key = token.casefold()
        if key in seen:
            continue
        seen.add(key)
        found.append(token)
    return found


def _salary_line(text: str) -> str:
    match = re.search(r"salary expectation:\s*(.+)", text, re.I)
    return match.group(1).strip() if match else ""


def _scope(path: Path | None) -> tuple[list[str], list[str]]:
    if path is None or not path.is_file():
        return [], []
    text = path.read_text(encoding="utf-8")
    return _lines(_section(text, "Avoid")), _lines(_section(text, "Keywords"))


def _lines(section: str) -> list[str]:
    out = []
    for line in section.splitlines():
        item = line.strip().lstrip("-").strip()
        if item:
            out.append(item)
    return out
