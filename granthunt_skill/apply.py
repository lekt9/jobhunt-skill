"""Draft answers from the answer bank, and refuse to send the ones that are blocked.

`apply` prints the payload and stops. A send happens only when the caller passes
`submit=True` and a confirmer returns true for that one program. There is no
"yes to all". Fees, equity, government ID, CAPTCHA, 2FA, and a sign-in are
never sent. A required answer that is not in the bank is the words Needs you.
"""

from __future__ import annotations

import re
from typing import Any, Callable

from granthunt_skill.models import Application, Call, Match
from granthunt_skill.profile import Profile

NEEDS_YOU = "Needs you"

BLOCK_TEXT = {
    "fee": "Charges a fee. The harness will not submit.",
    "equity": "Takes equity. The harness will not submit.",
    "captcha": "Uses a CAPTCHA. The harness will not submit.",
    "two_factor": "Sign-in uses a code or 2FA. The harness will not submit.",
    "government_id": "Asks for government ID or Singpass. The harness will not submit.",
    "sign_in": "Needs the person's own sign-in. The harness will not submit.",
    "no_form": "No web form. The draft is for the person to send.",
    "ai_written": "Rejects AI-written applications. Rewrite this draft yourself. The harness will not submit.",
    "scam": "Scam flag. The harness will not submit.",
}

# Specific labels first. A required question that matches nothing stays Needs you.
TOPIC_PATTERNS = (
    ("billing_account", r"billing account"),
    ("aws_account", r"builder id|aws account|\borg id\b"),
    ("nvidia_use", r"\bnvidia\b"),
    ("second_contact", r"second contact"),
    ("mainstream_view", r"mainstream|consensus view"),
    ("personal_story", r"personal story|about you"),
    ("use_of_funds", r"budget|use of funds"),
    ("amount_sought", r"how much|amount requested|grant amount"),
    ("traction", r"revenue|traction|\bmrr\b|\busers\b"),
    ("one_liner", r"tagline|tweet|one[- ]liner|\bpitch\b"),
    ("mvp", r"\bmvp\b"),
    ("age", r"\bage\b|at least 13"),
    ("description", r"description|what (?:are you|is your|do you)|proposal|going to make|product"),
    ("website", r"\burl\b|website|\blink\b"),
    ("email", r"e-?mail"),
    ("phone", r"\bphone\b"),
    ("product_name", r"product name|company name"),
    ("name", r"\bname\b|contact"),
    ("location", r"located|location|where (?:are|do) you"),
    ("stage", r"\bstage\b"),
    ("funding", r"funding|raised"),
    ("incorporation", r"incorporat"),
    ("founded", r"founded|what year"),
    ("team", r"\bteam\b|founders"),
    ("audience", r"who is it for|audience"),
)

_SECRET = re.compile(
    r"password|passwd|\bsecret\b|\btoken\b|cookie|api[_-]?key|singpass|\botp\b|\bcvv\b|seed phrase|private key",
    re.I,
)
_CONFIRMATION = re.compile(
    r"application submitted|application received|submission received|thank you for applying|"
    r"we have received your (?:application|submission)|we've received your (?:application|submission)",
    re.I,
)

SUBMIT_GOAL = "submit this grant application"
Confirm = Callable[[Match, Application], bool]


def topic_of(question: dict[str, Any]) -> str:
    explicit = str(question.get("topic") or "").strip()
    if explicit:
        return explicit
    label = str(question.get("label") or "")
    for topic, pattern in TOPIC_PATTERNS:
        if re.search(pattern, label, re.I):
            return topic
    return ""


def fill(program, profile: Profile) -> tuple[dict[str, str], list[str]]:
    """Copy approved answers. A missing required answer is the words Needs you."""
    payload: dict[str, str] = {}
    gaps: list[str] = []
    for question in program.questions:
        label = str(question.get("label") or "").strip() or "Question"
        required = bool(question.get("required", True))
        topic = topic_of(question)
        if _SECRET.search(label) or (topic and _SECRET.search(topic)):
            payload[label] = NEEDS_YOU
            gaps.append(f"Refusing to answer {label}.")
            continue
        value = profile.answer(topic) if topic else ""
        if value:
            payload[label] = value
            continue
        if required:
            payload[label] = NEEDS_YOU
            gaps.append(f"Required answer is not an approved fact: {label}.")
    if profile.summary:
        payload["summary"] = profile.summary
    if profile.entity:
        payload["entity"] = profile.entity
    if program.send_via:
        payload["send_via"] = program.send_via
    return payload, gaps


def prepare(match: Match, profile: Profile) -> Application:
    """Build the payload. Does not send it."""
    program = match.program
    if match.decision not in {"apply", "review"}:
        return Application(match, "skipped", "The fit check did not select this program.")
    if program.scam_reasons or "scam" in program.blocks:
        reason = "Scam flag: " + "; ".join(program.scam_reasons or ["the page looks like a scam"]) + "."
        return Application(match, "needs_you", reason + " Nothing was sent.")

    payload, gaps = fill(program, profile)
    if match.decision == "review" and program.alternate_path:
        payload["note_on_eligibility"] = program.alternate_path
    if any(_SECRET.search(key) for key in payload):
        return Application(match, "needs_you", "Refusing to put a secret in an application payload.", payload)

    blocks = [BLOCK_TEXT[block] for block in program.blocks if block in BLOCK_TEXT]
    if gaps or blocks or program.apply_via != "form":
        reason_parts = blocks + gaps
        if program.apply_via != "form" and not blocks:
            reason_parts.append("This program has no submit route the harness will call.")
        if not reason_parts:
            reason_parts.append("Nothing was sent.")
        return Application(match, "needs_you", " ".join(reason_parts), payload)

    call = Call(
        kind="submit",
        goal=SUBMIT_GOAL,
        url=program.url,
        inputs=payload,
        fields=["*"],
        wait_ms=45_000,
        site=program.source,
    )
    return Application(
        match,
        "dry_run",
        "Dry run. Nothing was sent. Pass --submit and confirm this one application to send it.",
        payload,
        call,
    )


def submit_ready(applications: list[Application], confirmer: Confirm) -> list[Application]:
    """Confirm one application at a time. A refusal leaves that one unsent."""
    chosen: list[Application] = []
    for application in applications:
        if application.call is None or application.status != "dry_run":
            continue
        if confirmer(application.match, application):
            chosen.append(application)
        else:
            application.status = "declined"
            application.reason = "Not sent. Confirmation for this application was declined."
    return chosen


def mark_reply(application: Application, reply: dict[str, Any]) -> None:
    application.reply_how = str(reply.get("how") or "")
    if application.reply_how == "browse":
        application.status = "needs_you"
        application.reason = "The submit route needs clicks in a browser. Nothing was marked applied."
        application.submitted = False
        return
    if _confirmed(reply):
        application.status = "applied"
        application.reason = "The submit reply contained a confirmation. Marked applied."
        application.submitted = True
        return
    application.status = "needs_you"
    application.reason = "The submit call returned without a confirmation message. Not marked applied."
    application.submitted = False


def _confirmed(reply: dict[str, Any]) -> bool:
    import json

    return _CONFIRMATION.search(json.dumps(reply, default=str)) is not None
