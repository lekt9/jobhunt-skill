"""Records the harness passes between search, scoring, and apply."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class Job:
    source: str
    title: str
    company: str
    location: str = ""
    url: str = ""
    salary: str = ""
    text: str = ""
    apply_url: str = ""
    detail_url: str = ""
    questions: list[dict[str, Any]] = field(default_factory=list)
    # greenhouse, lever, ashby, or human. Human routes are never submitted.
    apply_via: str = "human"
    human_reason: str = ""
    job_id: str = ""
    board: str = ""

    def blob(self) -> str:
        return "\n".join(
            part
            for part in (self.title, self.company, self.location, self.salary, self.text)
            if part
        )


@dataclass
class Match:
    job: Job
    decision: str
    score: float
    reasons: list[str] = field(default_factory=list)
    gaps: list[str] = field(default_factory=list)

    @property
    def wants_application(self) -> bool:
        return self.decision == "apply"


@dataclass
class Call:
    """One unbrowse_do invocation. `pages` is omitted on a learn."""

    kind: str
    goal: str
    url: str = ""
    pages: list[dict[str, Any]] | None = None
    inputs: dict[str, str] | None = None
    fields: list[str] = field(default_factory=lambda: ["*"])
    wait_ms: int = 45_000
    site: str = ""

    def arguments(self) -> dict[str, Any]:
        payload: dict[str, Any] = {"goal": self.goal, "fields": list(self.fields), "wait_ms": self.wait_ms}
        if self.url:
            payload["url"] = self.url
        if self.pages is not None:
            payload["pages"] = self.pages
        if self.inputs:
            payload["inputs"] = self.inputs
        return payload


@dataclass
class PageHit:
    site: str
    url: str
    how: str
    ms: int | None
    data: Any
    error: str = ""
    phase: str = ""


@dataclass
class Timing:
    phase: str
    site: str
    how: str
    ms: int | None
