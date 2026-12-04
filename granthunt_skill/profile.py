"""Project profile and the answer bank. Missing facts stay empty.

Nothing here is fetched. Apply copies an answer only when this bank has it.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

CONTACT_FIELDS = ("name", "email", "phone", "location", "links")

# Heading in answers.md → topic id. Eligibility bullets are parsed separately.
ANSWER_HEADINGS = {
    "one liner": "one_liner",
    "description": "description",
    "audience": "audience",
    "personal story": "personal_story",
    "mainstream view": "mainstream_view",
    "stage": "stage",
    "incorporation": "incorporation",
    "founded": "founded",
    "funding": "funding",
    "traction": "traction",
    "location": "location",
    "amount sought": "amount_sought",
    "use of funds": "use_of_funds",
    "team": "team",
    "website": "website",
    "nvidia use": "nvidia_use",
    "billing account": "billing_account",
    "aws account": "aws_account",
    "product name": "product_name",
    "age": "age",
    "mvp": "mvp",
    "second contact": "second_contact",
}

ELIGIBILITY_KEYS = {
    "entity": "entity",
    "incorporated": "incorporated",
    "founded": "founded",
    "stage": "stage",
    "funding": "funding",
    "location": "location",
    "min amount": "min_amount",
    "equity": "equity",
    "fees": "fees",
    "invited": "invited",
    "age": "age",
}


@dataclass
class Profile:
    text: str
    product: str
    summary: str
    skills: list[str]
    answers: dict[str, str]
    eligibility: dict[str, str]
    contact: dict
    avoid: list[str] = field(default_factory=list)
    path: str = ""

    def answer(self, topic: str) -> str:
        if topic == "name":
            return str(self.contact.get("name") or "").strip()
        if topic == "email":
            return str(self.contact.get("email") or "").strip()
        if topic == "phone":
            return str(self.contact.get("phone") or "").strip()
        if topic == "product_name":
            return self.answers.get("product_name") or self.product
        if topic == "website":
            return self.answers.get("website") or _first_link(self.contact.get("links"))
        saved = self.answers.get(topic, "").strip()
        if saved:
            return saved
        if topic in {"location", "stage", "funding"}:
            return self.eligibility.get(topic, "").strip()
        if topic == "founded" and self.founded:
            return str(self.founded)
        if topic == "age" and self.age is not None:
            return str(self.age)
        return ""

    @property
    def entity(self) -> str:
        return self.eligibility.get("entity", "").strip().casefold()

    @property
    def incorporated(self) -> str:
        return _yes_no(self.eligibility.get("incorporated", ""))

    @property
    def invited(self) -> str:
        return _yes_no(self.eligibility.get("invited", ""))

    @property
    def founded(self) -> int | None:
        return _year(self.eligibility.get("founded") or self.answers.get("founded", ""))

    @property
    def age(self) -> int | None:
        return _int(self.eligibility.get("age") or self.answers.get("age", ""))

    @property
    def stage(self) -> str:
        return (self.answers.get("stage") or self.eligibility.get("stage") or "").strip()

    @property
    def min_amount(self) -> int | None:
        return _int(self.eligibility.get("min_amount", ""))

    @property
    def location(self) -> str:
        return self.answer("location") or str(self.contact.get("location") or "").strip()


def load_profile(path: Path) -> Profile:
    text = path.read_text(encoding="utf-8")
    folder = path.parent
    contact = _read_json(folder / "contact.json")
    contact = {key: contact.get(key, "" if key != "links" else []) for key in CONTACT_FIELDS}
    if isinstance(contact["links"], str):
        contact["links"] = [line.strip() for line in contact["links"].splitlines() if line.strip()]
    answers = _answers(folder / "answers.md")
    eligibility = _eligibility(answers.pop("_eligibility", ""))
    return Profile(
        text=text,
        product=_title(text) or answers.get("product_name", ""),
        summary=_section(text, "Summary"),
        skills=_focus(_section(text, "Focus")),
        answers=answers,
        eligibility=eligibility,
        contact=contact,
        avoid=_lines(_section(text, "Avoid")),
        path=str(path),
    )


def _answers(path: Path) -> dict[str, str]:
    if not path.is_file():
        return {}
    text = path.read_text(encoding="utf-8")
    found: dict[str, str] = {}
    for heading, topic in ANSWER_HEADINGS.items():
        body = _section(text, heading)
        if body:
            found[topic] = body
    eligibility = _section(text, "Eligibility")
    if eligibility:
        found["_eligibility"] = eligibility
    return found


def _eligibility(section: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in _lines(section):
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        mapped = ELIGIBILITY_KEYS.get(key.strip().casefold())
        if mapped and value.strip():
            out[mapped] = value.strip()
    return out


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


def _title(text: str) -> str:
    for line in text.splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return ""


def _section(text: str, heading: str) -> str:
    pattern = re.compile(rf"^##\s+{re.escape(heading)}\s*$", re.I | re.M)
    match = pattern.search(text)
    if not match:
        return ""
    rest = text[match.end() :]
    nxt = re.search(r"^##\s+", rest, re.M)
    body = rest[: nxt.start()] if nxt else rest
    return body.strip()


def _focus(section: str) -> list[str]:
    lines = _lines(section)
    if lines:
        return lines
    found: list[str] = []
    seen: set[str] = set()
    for token in re.findall(r"[A-Za-z][A-Za-z0-9+#.]{1,}", section):
        if token.islower() or len(token) < 2:
            continue
        key = token.casefold()
        if key in seen:
            continue
        seen.add(key)
        found.append(token)
    return found


def _lines(section: str) -> list[str]:
    out = []
    for line in section.splitlines():
        item = line.strip().lstrip("-").strip()
        if item:
            out.append(item)
    return out


def _first_link(links: object) -> str:
    if isinstance(links, list) and links:
        return str(links[0]).strip()
    return ""


def _yes_no(value: str) -> str:
    text = value.strip().casefold()
    if text in {"yes", "true", "y"}:
        return "yes"
    if text in {"no", "false", "n"}:
        return "no"
    return ""


def _year(value: str) -> int | None:
    match = re.search(r"\b(19|20)\d{2}\b", value or "")
    return int(match.group(0)) if match else None


def _int(value: str) -> int | None:
    digits = re.sub(r"[^0-9]", "", value or "")
    return int(digits) if digits else None
