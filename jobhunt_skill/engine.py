"""Learn sites one at a time, then search and read postings in parallel batches.

A site that is not in the learned set is one `unbrowse_do` call, with no `pages`
array. Warm search URLs go in one `pages` list (split at 100). Detail routes
are a second route per site: the first time they are also one call each, and
after that they share one batch. The same goal string is reused for a site.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import urlparse

from jobhunt_skill.adapters import parse_site
from jobhunt_skill.apply import Application, mark_reply, prepare, submit_ready
from jobhunt_skill.mcp import DEFAULT_FIELDS, LEARN_WAIT_MS, DEFAULT_WAIT_MS, UnbrowseClient
from jobhunt_skill.models import Call, Job, Match, PageHit, Timing
from jobhunt_skill.profile import Profile
from jobhunt_skill.score import score_job
from jobhunt_skill.tracker import state_for, upsert
from jobhunt_skill import urls

SEARCH_SITES = (
    "mycareersfuture",
    "linkedin",
    "indeed",
    "jobstreet",
    "greenhouse",
    "lever",
    "ashby",
)
BOARD_SITES = {"greenhouse", "lever", "ashby"}
LEARN_QUERY = "software engineer"

GOALS = {
    "mycareersfuture": "search MyCareersFuture jobs in Singapore",
    "linkedin": "search LinkedIn public guest jobs in Singapore",
    "indeed": "search Indeed Singapore jobs",
    "jobstreet": "search JobStreet Singapore jobs",
    "greenhouse": "list jobs on this Greenhouse board",
    "lever": "list jobs on this Lever board",
    "ashby": "list jobs on this Ashby board",
}
DETAIL_GOALS = {
    "mycareersfuture": "read a MyCareersFuture job",
    "linkedin": "read a LinkedIn public guest job posting",
    "indeed": "read an Indeed Singapore job",
    "jobstreet": "read a JobStreet Singapore job",
    "greenhouse": "read a Greenhouse job",
    "lever": "read a Lever job",
    "ashby": "read an Ashby job",
}


@dataclass
class Boards:
    greenhouse: str = "example-sg"
    lever: str = "example-sg"
    ashby: str = "example-sg"
    location: str = "Singapore"

    def slug(self, site: str) -> str:
        if site == "greenhouse":
            return urls.board_slug(self.greenhouse, "Greenhouse")
        if site == "lever":
            return urls.board_slug(self.lever, "Lever")
        if site == "ashby":
            return urls.board_slug(self.ashby, "Ashby")
        return ""


@dataclass
class Run:
    query: str
    jobs: list[Job] = field(default_factory=list)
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


class LiveEndpoint:
    def __init__(self, client: UnbrowseClient):
        self.client = client

    def execute(self, call: Call) -> list[PageHit]:
        reply = self.client.do(
            goal=call.goal,
            url=call.url or None,
            pages=call.pages,
            fields=call.fields,
            wait_ms=call.wait_ms,
            inputs=call.inputs,
        )
        return hits_from_reply(reply, call)


def hits_from_reply(reply: dict[str, Any], call: Call) -> list[PageHit]:
    if not isinstance(reply, dict):
        return [PageHit(site=call.site, url=call.url, how="error", ms=None, data=None, error="empty reply", phase=call.kind)]
    if reply.get("how") == "pages" and isinstance(reply.get("pages"), list):
        hits: list[PageHit] = []
        for item in reply["pages"]:
            if not isinstance(item, dict):
                continue
            url = str(item.get("url") or "")
            ms = item.get("ms")
            hits.append(
                PageHit(
                    site=site_of(url) or call.site,
                    url=url,
                    how=str(item.get("how") or "called"),
                    ms=int(ms) if isinstance(ms, int) else None,
                    data=item.get("data"),
                    error=str(item.get("error") or ""),
                    phase=call.kind,
                )
            )
        return hits
    result = reply.get("result")
    data = result.get("data") if isinstance(result, dict) and "data" in result else reply.get("data")
    ms = reply.get("ms")
    return [
        PageHit(
            site=call.site or site_of(call.url),
            url=call.url,
            how=str(reply.get("how") or "called"),
            ms=int(ms) if isinstance(ms, int) else None,
            data=data,
            error=str(reply.get("error") or ""),
            phase=call.kind,
        )
    ]


def site_of(url: str) -> str:
    host = (urlparse(url).hostname or "").lower()
    if "mycareersfuture" in host:
        return "mycareersfuture"
    if "linkedin" in host:
        return "linkedin"
    if "indeed" in host:
        return "indeed"
    if "jobstreet" in host:
        return "jobstreet"
    if "greenhouse" in host:
        return "greenhouse"
    if host.endswith("lever.co"):
        return "lever"
    if "ashbyhq" in host:
        return "ashby"
    return ""


def search_url(site: str, query: str, boards: Boards) -> str:
    if site == "mycareersfuture":
        return urls.mcf_search(query)
    if site == "linkedin":
        return urls.linkedin_search(query, boards.location)
    if site == "indeed":
        return urls.indeed_search(query, boards.location)
    if site == "jobstreet":
        return urls.jobstreet_search(query, boards.location)
    if site == "greenhouse":
        return urls.greenhouse_board(boards.greenhouse)
    if site == "lever":
        return urls.lever_board(boards.lever)
    if site == "ashby":
        return urls.ashby_board(boards.ashby)
    raise KeyError(site)


def plan_learn(sites: list[str], boards: Boards) -> list[Call]:
    calls = []
    for site in sites:
        calls.append(
            Call(
                kind="learn",
                goal=GOALS[site],
                url=search_url(site, LEARN_QUERY, boards),
                fields=list(DEFAULT_FIELDS),
                wait_ms=LEARN_WAIT_MS,
                site=site,
            )
        )
    return calls


def plan_search(query: str, learned: set[str], sites: list[str], boards: Boards) -> list[Call]:
    """Cold sites are single calls. Warm sites share one pages batch."""
    calls: list[Call] = []
    warm_pages: list[dict[str, str]] = []
    for site in sites:
        page = {"url": search_url(site, query, boards), "goal": GOALS[site]}
        if site in learned:
            warm_pages.append(page)
        else:
            calls.append(
                Call(
                    kind="learn",
                    goal=GOALS[site],
                    url=page["url"],
                    fields=list(DEFAULT_FIELDS),
                    wait_ms=LEARN_WAIT_MS,
                    site=site,
                )
            )
    for batch in _chunks(warm_pages):
        calls.append(
            Call(
                kind="search",
                goal="search jobs across learned sources",
                pages=batch,
                fields=list(DEFAULT_FIELDS),
                wait_ms=DEFAULT_WAIT_MS,
            )
        )
    return calls


def plan_details(jobs: list[Job], learned: set[str]) -> list[Call]:
    by_site: dict[str, list[str]] = {}
    for job in jobs:
        if job.detail_url:
            by_site.setdefault(job.source, [])
            if job.detail_url not in by_site[job.source]:
                by_site[job.source].append(job.detail_url)
    calls: list[Call] = []
    warm_pages: list[dict[str, str]] = []
    for site, addresses in by_site.items():
        goal = DETAIL_GOALS.get(site, "read a job posting")
        key = f"{site}:detail"
        if key in learned:
            warm_pages.extend({"url": url, "goal": goal} for url in addresses)
        else:
            for url in addresses:
                calls.append(
                    Call(
                        kind="detail",
                        goal=goal,
                        url=url,
                        fields=list(DEFAULT_FIELDS),
                        wait_ms=LEARN_WAIT_MS,
                        site=site,
                    )
                )
    for batch in _chunks(warm_pages):
        calls.append(
            Call(
                kind="detail",
                goal="read learned job postings",
                pages=batch,
                fields=list(DEFAULT_FIELDS),
                wait_ms=DEFAULT_WAIT_MS,
            )
        )
    return calls


def _chunks(pages: list[dict[str, str]], size: int = 100) -> list[list[dict[str, str]]]:
    return [pages[i : i + size] for i in range(0, len(pages), size)]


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


def describe_calls(calls: list[Call]) -> list[dict[str, Any]]:
    return [{"tool": "unbrowse_do", "arguments": call.arguments()} for call in calls]


def run_learn(endpoint: Endpoint, sites: list[str], boards: Boards) -> Run:
    run = Run(query=LEARN_QUERY)
    for call in plan_learn(sites, boards):
        hits = _perform(endpoint, run, call)
        if any(hit.how in {"called", "learned", "network"} for hit in hits):
            run.learned.add(call.site)
    return run


def run_search(
    endpoint: Endpoint,
    query: str,
    learned: set[str],
    sites: list[str],
    boards: Boards,
    *,
    details: bool = True,
) -> Run:
    run = Run(query=query, learned=set(learned))
    for call in plan_search(query, learned, sites, boards):
        hits = _perform(endpoint, run, call)
        _take_jobs(run, hits, boards, query)
        for hit in hits:
            if hit.how in {"called", "learned", "network"} and hit.site:
                run.learned.add(hit.site)
    if details and run.jobs:
        for call in plan_details(run.jobs, run.learned):
            hits = _perform(endpoint, run, call)
            _merge_details(run.jobs, hits, boards)
            for hit in hits:
                if hit.how in {"called", "learned", "network"} and hit.site:
                    run.learned.add(f"{hit.site}:detail")
    return run


def run_match(
    endpoint: Endpoint,
    query: str,
    profile: Profile,
    learned: set[str],
    sites: list[str],
    boards: Boards,
    *,
    min_score: float = 6,
    tracker: Path | None = None,
    details: bool = True,
) -> Run:
    run = run_search(endpoint, query, learned, sites, boards, details=details)
    run.matches = [score_job(job, profile, query=query, min_score=min_score) for job in run.jobs]
    run.matches.sort(key=lambda item: (-item.score, item.job.source, item.job.title))
    if tracker is not None:
        _track_matches(tracker, run.matches)
    return run


def run_apply(
    endpoint: Endpoint,
    query: str,
    profile: Profile,
    learned: set[str],
    sites: list[str],
    boards: Boards,
    *,
    min_score: float = 6,
    tracker: Path | None = None,
    submit: bool = False,
    confirmer=None,
    details: bool = True,
) -> Run:
    run = run_match(
        endpoint,
        query,
        profile,
        learned,
        sites,
        boards,
        min_score=min_score,
        tracker=tracker,
        details=details,
    )
    run.applications = [prepare(match, profile) for match in run.matches if match.decision == "apply"]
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


def _take_jobs(run: Run, hits: list[PageHit], boards: Boards, query: str) -> None:
    seen = {(job.source, job.job_id or job.url) for job in run.jobs}
    for hit in hits:
        if hit.how == "error" or hit.data is None:
            continue
        for job in parse_site(hit.site, hit.data, board=boards.slug(hit.site)):
            if hit.site in BOARD_SITES and not _relevant(job, query):
                continue
            key = (job.source, job.job_id or job.url)
            if key in seen:
                continue
            seen.add(key)
            run.jobs.append(job)


def _relevant(job: Job, query: str) -> bool:
    tokens = [token.casefold() for token in re.findall(r"[A-Za-z][A-Za-z0-9+#.]{2,}", query)]
    if not tokens:
        return True
    blob = f"{job.title}\n{job.text}".casefold()
    return any(token in blob for token in tokens)


def _merge_details(jobs: list[Job], hits: list[PageHit], boards: Boards) -> None:
    index = {(job.source, job.job_id): job for job in jobs if job.job_id}
    for hit in hits:
        if hit.data is None:
            continue
        for extra in parse_site(hit.site, hit.data, board=boards.slug(hit.site)):
            current = index.get((extra.source, extra.job_id))
            if current is None:
                continue
            if extra.text:
                current.text = extra.text
            if extra.salary:
                current.salary = extra.salary
            if extra.questions:
                current.questions = extra.questions
            if extra.company:
                current.company = extra.company
            if extra.location:
                current.location = extra.location


def _reply_from_hit(hit: PageHit) -> dict[str, Any]:
    return {"how": hit.how, "data": hit.data, "error": hit.error}


def _track_matches(path: Path, matches: list[Match]) -> None:
    for match in matches:
        job = match.job
        upsert(
            path,
            url=job.url,
            source=job.source,
            company=job.company,
            role=job.title,
            location=job.location,
            apply_url=job.apply_url,
            state=state_for(match.decision),
            score=match.score,
            reason="; ".join(match.reasons),
            salary=job.salary,
        )


def _track_applications(path: Path, applications: list[Application]) -> None:
    for application in applications:
        job = application.job
        upsert(
            path,
            url=job.url,
            source=job.source,
            company=job.company,
            role=job.title,
            location=job.location,
            apply_url=job.apply_url,
            state=state_for(application.match.decision, application.status),
            score=application.match.score,
            reason=application.reason,
            salary=job.salary,
        )
