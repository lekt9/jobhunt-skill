"""Programs, fit decisions, and the unbrowse_do calls shared with JobHunt."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from jobhunt_skill.models import Call, PageHit, Timing

__all__ = ["Application", "Call", "Match", "PageHit", "Program", "Timing"]


@dataclass
class Program:
    source: str
    name: str
    url: str
    kind: str
    program_id: str = ""
    amount: str = ""
    deadline: str = ""
    eligibility: str = ""
    text: str = ""
    questions: list[dict[str, Any]] = field(default_factory=list)
    # form is the only route the harness can send. human is never sent.
    apply_via: str = "human"
    blocks: list[str] = field(default_factory=list)
    scam_reasons: list[str] = field(default_factory=list)
    alternate_path: str = ""
    excludes: list[str] = field(default_factory=list)
    invite_only: bool = False
    open_state: str = ""
    send_via: str = ""
    catalog_fallback: bool = False

    def blob(self) -> str:
        return "\n".join(
            part
            for part in (self.name, self.kind, self.amount, self.deadline, self.eligibility, self.text, self.send_via)
            if part
        )

    @property
    def key(self) -> str:
        return f"{self.source}:{self.program_id or self.url}"


@dataclass
class Match:
    program: Program
    decision: str
    score: float
    reasons: list[str] = field(default_factory=list)
    gaps: list[str] = field(default_factory=list)

    @property
    def hold(self) -> bool:
        return bool(self.program.blocks or self.program.scam_reasons or self.gaps)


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
    def program(self) -> Program:
        return self.match.program
