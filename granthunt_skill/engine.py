"""Learn sources one at a time, then read them in one parallel batch.

A source that is not in the learned set is one `unbrowse_do` call, with no
`pages` array. Warm URLs share one `pages` list (split at 100). The same goal
string is reused for a source. Only the Devpost URL changes with the query.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any, Protocol

from granthunt_skill.adapters import parse_site
from granthunt_skill.apply import Application, mark_reply, prepare, submit_ready
from granthunt_skill.models import Call, Match, PageHit, Program, Timing
from granthunt_skill.profile import Profile
from granthunt_skill.score import score_program
from granthunt_skill.sources import (
    CATALOG,
    GOALS,
    LEARN_QUERY,
    SEARCH_SOURCES,
    site_of,
    source_url,
)
from granthunt_skill.tracker import state_for, upsert
from jobhunt_skill.engine import LiveEndpoint, describe_calls
from jobhunt_skill.mcp import DEFAULT_FIELDS, DEFAULT_WAIT_MS, LEARN_WAIT_MS, chunk_pages

__all__ = [
    "SEARCH_SOURCES",
    "LiveEndpoint",
    "Run",
    "describe_calls",
    "load_learned",
    "plan_learn",
    "plan_search",
    "run_apply",
    "run_learn",
    "run_match",
    "run_search",
    "save_learned",
]


@dataclass
class Run:
    query: str
    programs: list[Program] = field(default_factory=list)
    matches: list[Match] = field(default_factory=list)
    applications: list[Application] = field(default_factory=list)
    timings: list[Timing] = field(default_factory=list)
    calls: list[Call] = field(default_factory=list)
    learned: set[str] = field(default_factory=set)
    note: str = ""
    label: str = ""


class Endpoint(Protocol):
    def execute(self, call: Call) -> list[PageHit]:
        ...


class GrantEndpoint:
    """Reuse JobHunt's MCP caller, then name grant hosts the job parser does not know."""

    def __init__(self, inner: LiveEndpoint):
        self.inner = inner

    def execute(self, call: Call) -> list[PageHit]:
        hits = self.inner.execute(call)
        for hit in hits:
            if not hit.site:
                hit.site = site_of(hit.url) or site_of(call.url) or call.site
        return hits


def plan_learn(sources: list[str]) -> list[Call]:
    calls = []
    for source in sources:
        calls.append(
            Call(
                kind="learn",
                goal=GOALS[source],
                url=source_url(source, LEARN_QUERY),
                fields=list(DEFAULT_FIELDS),
                wait_ms=LEARN_WAIT_MS,
                site=source,
            )
        )
    return calls


def plan_search(query: str, learned: set[str], sources: list[str]) -> list[Call]:
    """Cold sources are single calls. Warm sources share one pages batch."""
    calls: list[Call] = []
    warm_pages: list[dict[str, str]] = []
    for source in sources:
        page = {"url": source_url(source, query), "goal": GOALS[source]}
        if source in learned:
            warm_pages.append(page)
        else:
            calls.append(
                Call(
                    kind="learn",
                    goal=GOALS[source],
                    url=page["url"],
                    fields=list(DEFAULT_FIELDS),
                    wait_ms=LEARN_WAIT_MS,
                    site=source,
                )
            )
    for batch in chunk_pages(warm_pages):
        calls.append(
            Call(
                kind="search",
                goal="read grant sources that are already learned",
                pages=batch,
                fields=list(DEFAULT_FIELDS),
                wait_ms=DEFAULT_WAIT_MS,
            )
        )
    return calls


def load_learned(path: Path) -> set[str]:
    if not path.is_file():
        return set()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return set()
    sites = data.get("sites") if isinstance(data, dict) else None
    if not isinstance(sites, list):
        return set()
    return {str(item) for item in sites}


def save_learned(path: Path, sites: set[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"sites": sorted(sites)}, indent=2) + "\n", encoding="utf-8")


def run_learn(endpoint: Endpoint, sources: list[str]) -> Run:
    run = Run(query=LEARN_QUERY)
    for call in plan_learn(sources):
        hits = _perform(endpoint, run, call)
        if any(hit.how in {"called", "learned", "network"} for hit in hits):
            run.learned.add(call.site)
    return run


def run_search(endpoint: Endpoint, query: str, learned: set[str], sources: list[str]) -> Run:
    run = Run(query=query, learned=set(learned))
    for call in plan_search(query, learned, sources):
        hits = _perform(endpoint, run, call)
        _take_programs(run, hits)
        for hit in hits:
            if hit.how in {"called", "learned", "network"} and hit.site:
                run.learned.add(hit.site)
    return run


def run_match(
    endpoint: Endpoint,
    query: str,
    profile: Profile,
    learned: set[str],
    sources: list[str],
    *,
    min_score: float = 6,
    tracker: Path | None = None,
    today: date | None = None,
) -> Run:
    run = run_search(endpoint, query, learned, sources)
    today = today or date.today()
    run.matches = [score_program(program, profile, min_score=min_score, today=today) for program in run.programs]
    run.matches.sort(key=lambda item: (-_rank(item.decision), -item.score, item.program.name))
    if tracker is not None:
        _track_matches(tracker, run.matches)
    return run


def run_apply(
    endpoint: Endpoint,
    query: str,
    profile: Profile,
    learned: set[str],
    sources: list[str],
    *,
    min_score: float = 6,
    tracker: Path | None = None,
    submit: bool = False,
    confirmer=None,
    today: date | None = None,
) -> Run:
    run = run_match(
        endpoint,
        query,
        profile,
        learned,
        sources,
        min_score=min_score,
        tracker=tracker,
        today=today,
    )
    run.applications = [
        prepare(match, profile) for match in run.matches if match.decision in {"apply", "review"}
    ]
    if submit:
        if confirmer is None:
            raise RuntimeError("submit requires a per-application confirmer")
        for application in submit_ready(run.applications, confirmer):
            assert application.call is not None
            hits = _perform(endpoint, run, application.call)
            reply = _reply_from_hit(hits[0]) if hits else {"how": "error"}
            mark_reply(application, reply)
    if tracker is not None:
        _track_applications(tracker, run.applications)
    return run


def _perform(endpoint: Endpoint, run: Run, call: Call) -> list[PageHit]:
    run.calls.append(call)
    hits = endpoint.execute(call)
    for hit in hits:
        if not hit.site:
            hit.site = site_of(hit.url) or call.site
        if not hit.phase:
            hit.phase = call.kind
        run.timings.append(Timing(phase=call.kind, site=hit.site or call.site, how=hit.how, ms=hit.ms))
    return hits


def _take_programs(run: Run, hits: list[PageHit]) -> None:
    seen = {program.key for program in run.programs}
    for hit in hits:
        found = parse_site(hit.site, hit.data) if hit.data is not None else []
        if not found and hit.site in CATALOG and hit.how in {"called", "learned", "network"} and not hit.error:
            found = parse_site(hit.site, {"programs": CATALOG[hit.site]})
            for program in found:
                program.catalog_fallback = True
        for program in found:
            if program.key in seen:
                continue
            seen.add(program.key)
            run.programs.append(program)


def _reply_from_hit(hit: PageHit) -> dict[str, Any]:
    return {"how": hit.how, "data": hit.data, "error": hit.error}


def _rank(decision: str) -> int:
    return {"apply": 3, "review": 2, "pass": 1, "skip": 0}.get(decision, 0)


def _track_matches(path: Path, matches: list[Match]) -> None:
    for match in matches:
        program = match.program
        upsert(
            path,
            program_key=program.key,
            name=program.name,
            link=program.url,
            amount=program.amount,
            deadline=program.deadline,
            eligibility=program.eligibility,
            status=state_for(match.decision, hold=match.hold),
            source=program.source,
            score=match.score,
            reason="; ".join(match.reasons),
        )


def _track_applications(path: Path, applications: list[Application]) -> None:
    for application in applications:
        program = application.program
        upsert(
            path,
            program_key=program.key,
            name=program.name,
            link=program.url,
            amount=program.amount,
            deadline=program.deadline,
            eligibility=program.eligibility,
            status=state_for(application.match.decision, application.status, hold=application.match.hold),
            source=program.source,
            score=application.match.score,
            reason=application.reason,
        )
