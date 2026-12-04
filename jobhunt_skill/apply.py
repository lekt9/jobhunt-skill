"""Application payloads, and the gate that keeps them from being sent.

`apply` prints the payload and stops. A send happens only when the caller
passes `submit=True` and a confirmer returns true for that one job. There is
no "yes to all". MyCareersFuture, LinkedIn, Indeed, and JobStreet are never
sent: those flows need Singpass or the person's own session.

Screening answers are copied from the profile. An empty answer, or a required
question this list does not recognise, stops that job as Needs you. The
harness does not guess.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Callable

from jobhunt_skill.models import Call, Match
from jobhunt_skill.profile import Profile

# Same topics JobHunt's apply agent matched on a form label. A hit with no
# saved answer is Needs you. The model's judgement was not trusted with these.
SCREENING_PATTERNS = {
    "work_auth": (
        r"\b(legal(ly)?|authori[sz]ed|eligible|entitled|right|permitted|allowed)\W+(\w+\W+){0,4}work\b|"
        r"work\W*(pass|permit|visa|authori[sz]ation|eligibility)|work_?auth|citizen|permanent resident|"
        r"\bPR\b|residency|nationality|immigration|visa status|employment pass"
    ),
    "sponsorship": r"sponsor",
    "notice_period": (
        r"notice\W*period|earliest\W+(\w+\W+){0,2}start|"
        r"(available|able|when can you)\W+(\w+\W+){0,2}(start|join)\b"
    ),
    "current_salary": r"\b(current|present|last|previous)\W+(\w+\W+){0,2}(salary|compensation|pay|ctc|remuneration)",
    "expected_salary": r"salary|compensation|remuneration|\bctc\b|pay expectation|expected\W+(pay|package)",
    "years_experience": r"years?\W+(of\W+)?(\w+\W+){0,2}experience|how many years|years_?exp",
    "relocate": r"relocat",
}

_SECRET_KEY = re.compile(r"password|passwd|secret|token|cookie|api[_-]?key|singpass|otp|cvv", re.I)
_CONFIRMATION = re.compile(
    r"application submitted|application received|thank you for applying|we have received your application",
    re.I,
)

SUBMIT_GOALS = {
    "greenhouse": "submit the Greenhouse application for this job",
    "lever": "submit the Lever application for this job",
    "ashby": "submit the Ashby application for this job",
}

Confirm = Callable[[Match, "Application"], bool]


@dataclass
class Application:
    match: Match
    status: str
    reason: str
    payload: dict[str, str] = field(default_factory=dict)
    call: Call | None = None
    submitted: bool = False
    reply_how: str = ""

    @property
    def job(self):
        return self.match.job


def screening_topic(*texts: str) -> str | None:
    hay = " ".join(t for t in texts if t)
    for topic, pattern in SCREENING_PATTERNS.items():
        if re.search(pattern, hay, re.I):
            return topic
    return None


def prepare(match: Match, profile: Profile) -> Application:
    """Build the payload. Does not send it."""
    job = match.job
    if match.decision != "apply":
        return Application(match, "skipped", "The fit check did not select this job.")
    if job.apply_via == "human" or job.apply_via not in SUBMIT_GOALS:
        payload, gaps = _payload(match, profile)
        reason = job.human_reason or "This site has no submit route the harness will call."
        if gaps:
            reason = reason + " " + " ".join(gaps)
        return Application(match, "needs_you", reason, payload)

    payload, gaps = _payload(match, profile)
    secret = next((key for key in payload if _SECRET_KEY.search(key)), "")
    if secret:
        return Application(match, "needs_you", f"Refusing to put {secret} in an application payload.")
    if gaps:
        return Application(match, "needs_you", " ".join(gaps), payload)
    if not payload.get("email"):
        return Application(match, "needs_you", "Contact email is empty, so the application cannot be prepared.", payload)

    call = Call(
        kind="submit",
        goal=SUBMIT_GOALS[job.apply_via],
        url=job.apply_url,
        inputs=payload,
        fields=["*"],
        wait_ms=45_000,
        site=job.source,
    )
    return Application(
        match,
        "dry_run",
        "Dry run. Nothing was sent. Pass --submit and confirm this job to send it.",
        payload,
        call,
    )


def _payload(match: Match, profile: Profile) -> tuple[dict[str, str], list[str]]:
    contact = profile.contact
    first, last = _split_name(str(contact.get("name") or ""))
    gaps: list[str] = []
    if not first:
        gaps.append("Contact name is empty.")
    payload: dict[str, str] = {
        "first_name": first,
        "last_name": last,
        "email": str(contact.get("email") or "").strip(),
        "phone": str(contact.get("phone") or "").strip(),
        "location": str(contact.get("location") or "").strip(),
    }
    if profile.summary:
        payload["notes"] = profile.summary
    for question in match.job.questions:
        label = str(question.get("label") or "")
        required = bool(question.get("required", True))
        topic = screening_topic(label)
        if topic is None:
            if required:
                gaps.append(f"Required question has no saved answer and will not be guessed: {label}.")
            continue
        value = profile.screening_value(topic)
        if not value:
            gaps.append(f"Required screening answer is empty: {label}.")
            continue
        payload[topic] = value
    return {key: value for key, value in payload.items() if value}, gaps


def _split_name(name: str) -> tuple[str, str]:
    parts = [part for part in name.split() if part]
    if not parts:
        return "", ""
    if len(parts) == 1:
        return parts[0], ""
    return parts[0], " ".join(parts[1:])


def submit_ready(applications: list[Application], confirmer: Confirm) -> list[Application]:
    """Confirm one job at a time. A refusal leaves that job unsent and continues to the next."""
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
