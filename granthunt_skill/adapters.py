"""Turn a page payload into programs, and flag fees, equity, ID checks, and scams.

A negated phrase ("no application fee", "doesn't have ... equity") does not add
that block. Source policy in sources.SOURCE_BLOCKS is still applied.
"""

from __future__ import annotations

import re
from typing import Any

from granthunt_skill.models import Program
from granthunt_skill.sources import SOURCE_BLOCKS

_NEG = re.compile(r"\b(no|not|without|don't|doesn't|does not|never|free of)\b", re.I)

_BLOCK_PATTERNS = (
    ("fee", re.compile(r"processing fee|application fee|listing fee|review fee|pick a plan|review and pay|pay to (?:submit|apply|receive)", re.I)),
    ("equity", re.compile(r"\bequity\b|\bSAFE\b|\bwe invest\b|\d+(?:\.\d+)?%\s+of your company", re.I)),
    ("captcha", re.compile(r"\bcaptcha\b", re.I)),
    ("two_factor", re.compile(r"\b2fa\b|two-factor|one-time code|e-?mails? you a code|authenticator app", re.I)),
    ("government_id", re.compile(r"\bsingpass\b|\bnric\b|\bpassport\b|social security|government id|driver'?s licen[cs]e", re.I)),
    ("sign_in", re.compile(r"\bsign[\s-]?in\b|\blog[\s-]?in\b|builder id|create an account", re.I)),
)

_SCAM_PATTERNS = (
    ("asks for a seed phrase or private key", re.compile(r"seed phrase|private key", re.I)),
    ("asks for a wire transfer", re.compile(r"wire transfer", re.I)),
    ("promises a guaranteed grant", re.compile(r"guaranteed (?:approval|grant|funding)", re.I)),
    ("says the applicant has already been selected", re.compile(r"you(?:'ve| have) been selected", re.I)),
    ("asks for a gift card", re.compile(r"gift cards?", re.I)),
    ("moves the conversation to WhatsApp or Telegram only", re.compile(r"whatsapp only|telegram only", re.I)),
    ("asks for cryptocurrency up front", re.compile(r"send (?:bitcoin|crypto|usdt)|pay .{0,40} to release", re.I)),
)


def clean_html(value: str) -> str:
    text = re.sub(r"<[^>]+>", "", value or "")
    return re.sub(r"\s+", " ", text).strip()


def scan_text(text: str) -> tuple[list[str], list[str]]:
    """Return block ids and scam reasons found in text. Negated hits are ignored."""
    blocks: list[str] = []
    scams: list[str] = []
    for block, pattern in _BLOCK_PATTERNS:
        for match in pattern.finditer(text or ""):
            if _negated(text, match.start()):
                continue
            if block not in blocks:
                blocks.append(block)
            break
    for reason, pattern in _SCAM_PATTERNS:
        if pattern.search(text or "") and reason not in scams:
            scams.append(reason)
    return blocks, scams


def _negated(text: str, start: int) -> bool:
    window = text[max(0, start - 80) : start]
    return _NEG.search(window) is not None


def parse_site(source: str, data: Any) -> list[Program]:
    if not isinstance(data, dict):
        return []
    if isinstance(data.get("hackathons"), list):
        programs = [_hackathon(item, source or "devpost") for item in data["hackathons"] if isinstance(item, dict)]
    elif isinstance(data.get("bounties"), list):
        programs = [_bounty(item, source or "bounty") for item in data["bounties"] if isinstance(item, dict)]
    elif isinstance(data.get("programs"), list):
        programs = [program_from_dict(item, source) for item in data["programs"] if isinstance(item, dict)]
    elif data.get("name") and data.get("url"):
        programs = [program_from_dict(data, source)]
    else:
        return []
    return [program for program in programs if program.name and program.url]


def program_from_dict(item: dict[str, Any], source: str) -> Program:
    name = str(item.get("name") or "").strip()
    questions = [dict(question) for question in item.get("questions") or [] if isinstance(question, dict)]
    excludes = [str(part).strip() for part in item.get("excludes") or [] if str(part).strip()]
    blocks = [str(part) for part in item.get("blocks") or [] if str(part).strip()]
    program = Program(
        source=source,
        name=name,
        url=str(item.get("url") or "").strip(),
        kind=str(item.get("kind") or "grant"),
        program_id=str(item.get("id") or _slug(name)),
        amount=clean_html(str(item.get("amount") or "")),
        deadline=str(item.get("deadline") or "").strip(),
        eligibility=str(item.get("eligibility") or "").strip(),
        text=str(item.get("text") or "").strip(),
        questions=questions,
        apply_via=str(item.get("apply_via") or "human"),
        blocks=blocks,
        alternate_path=str(item.get("alternate_path") or "").strip(),
        excludes=excludes,
        invite_only=bool(item.get("invite_only")),
        open_state=str(item.get("open_state") or "").strip(),
        send_via=str(item.get("send_via") or "").strip(),
    )
    _apply_policy(program)
    return program


def _hackathon(item: dict[str, Any], source: str) -> Program:
    themes = [str(theme.get("name")) for theme in item.get("themes") or [] if isinstance(theme, dict) and theme.get("name")]
    location = ""
    displayed = item.get("displayed_location")
    if isinstance(displayed, dict):
        location = str(displayed.get("location") or "")
    prize = clean_html(str(item.get("prize_amount") or ""))
    dates = str(item.get("submission_period_dates") or "").strip()
    state = str(item.get("open_state") or "").strip()
    org = str(item.get("organization_name") or "").strip()
    title = str(item.get("title") or "").strip()
    eligibility = f"{location or 'Online'} hackathon. Open state: {state or 'unknown'}."
    if themes:
        eligibility += " Themes: " + ", ".join(themes) + "."
    if item.get("invite_only"):
        eligibility += " Invite only."
    eligibility += " Submitting a project needs a Devpost account. The submission form was not read."
    text = f"{title} by {org}. Prize: {prize or 'not stated'}. Window: {dates or 'not stated'}."
    return program_from_dict(
        {
            "id": str(item.get("id") or _slug(title)),
            "name": title,
            "url": str(item.get("url") or "").strip(),
            "kind": "hackathon",
            "amount": prize,
            "deadline": dates,
            "eligibility": eligibility,
            "text": text,
            "invite_only": bool(item.get("invite_only")),
            "open_state": state,
            "questions": [
                {"topic": "description", "label": "Project description", "required": True},
                {"topic": "website", "label": "Project URL", "required": True},
                {"topic": "name", "label": "Submitter name", "required": True},
                {"topic": "email", "label": "Email", "required": True},
            ],
        },
        source or "devpost",
    )


def _bounty(item: dict[str, Any], source: str) -> Program:
    payload = dict(item)
    payload["kind"] = str(item.get("kind") or "bounty")
    payload.setdefault(
        "questions",
        [
            {"topic": "description", "label": "How you would do the work", "required": True},
            {"topic": "website", "label": "Link to prior work", "required": False},
            {"topic": "name", "label": "Name", "required": True},
        ],
    )
    return program_from_dict(payload, source)


def _apply_policy(program: Program) -> None:
    found, scams = scan_text(program.blob())
    for block in [*SOURCE_BLOCKS.get(program.source, []), *found]:
        if block not in program.blocks:
            program.blocks.append(block)
    for reason in scams:
        if reason not in program.scam_reasons:
            program.scam_reasons.append(reason)
    if program.scam_reasons and "scam" not in program.blocks:
        program.blocks.append("scam")
    if program.blocks and program.apply_via == "form":
        program.apply_via = "human"


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.casefold()).strip("-")
