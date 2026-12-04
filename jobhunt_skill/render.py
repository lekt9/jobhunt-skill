"""Text and JSON output for the commands."""

from __future__ import annotations

import json
from typing import Any

from jobhunt_skill.engine import Run, describe_calls

SOURCE_LABEL = {
    "mycareersfuture": "MyCareersFuture",
    "linkedin": "LinkedIn",
    "indeed": "Indeed SG",
    "jobstreet": "JobStreet",
    "greenhouse": "Greenhouse",
    "lever": "Lever",
    "ashby": "Ashby",
}


def render_learn(run: Run, *, as_json: bool = False) -> str:
    if as_json:
        return _json({"learned": sorted(run.learned), "calls": describe_calls(run.calls), "timings": _timings(run)})
    lines = ["# Learn", "", "One site at a time. No pages batch.", ""]
    for call in run.calls:
        lines.append(f"- {SOURCE_LABEL.get(call.site, call.site)}: {call.url}")
    if run.learned:
        lines.extend(["", "Recorded: " + ", ".join(sorted(run.learned)) + "."])
    lines.append("")
    return "\n".join(lines)


def render_search(run: Run, *, as_json: bool = False) -> str:
    payload = {
        "query": run.query,
        "jobs": [_job(job) for job in run.jobs],
        "timings": _timings(run),
        "slowest_ms": _slowest(run),
    }
    if as_json:
        return _json(payload)
    lines = [f"# Search: {run.query}", ""]
    lines.append(_speed_line(run))
    lines.extend(["", "| Source | Role | Company | Location | Pay |", "| --- | --- | --- | --- | --- |"])
    for job in run.jobs:
        lines.append(
            f"| {SOURCE_LABEL.get(job.source, job.source)} | {_cell(job.title)} | {_cell(job.company)} | "
            f"{_cell(job.location)} | {_cell(job.salary)} |"
        )
    if not run.jobs:
        lines.append("|  | No jobs parsed from the replies. |  |  |  |")
    lines.extend(["", _timing_table(run), ""])
    return "\n".join(lines)


def render_match(run: Run, *, as_json: bool = False) -> str:
    payload = {
        "query": run.query,
        "matches": [_match(match) for match in run.matches],
        "timings": _timings(run),
        "slowest_ms": _slowest(run),
    }
    if as_json:
        return _json(payload)
    lines = [f"# Match: {run.query}", ""]
    lines.append(_speed_line(run))
    lines.extend(
        [
            "",
            "| Score | Decision | Source | Role | Company | Why |",
            "| ---: | --- | --- | --- | --- | --- |",
        ]
    )
    for match in run.matches:
        job = match.job
        why = match.reasons[0] if match.reasons else ""
        lines.append(
            f"| {match.score:.0f} | {match.decision} | {SOURCE_LABEL.get(job.source, job.source)} | "
            f"{_cell(job.title)} | {_cell(job.company)} | {_cell(why)} |"
        )
    lines.extend(["", _timing_table(run), ""])
    return "\n".join(lines)


def render_apply(run: Run, *, as_json: bool = False) -> str:
    payload = {
        "query": run.query,
        "applications": [_application(item) for item in run.applications],
        "note": "Nothing is sent unless this command was started with --submit and each job was confirmed.",
    }
    if as_json:
        return _json(payload)
    lines = [f"# Apply: {run.query}", ""]
    sent = [item for item in run.applications if item.submitted]
    if sent:
        lines.append(f"Sent {len(sent)} confirmed application(s). Each one was confirmed on its own.")
    else:
        lines.append("Dry run. Nothing was sent.")
    lines.append("")
    if not run.applications:
        lines.append("No selected job to prepare.")
        lines.append("")
        return "\n".join(lines)
    for item in run.applications:
        job = item.job
        lines.append(f"## {job.company} — {job.title}")
        lines.append("")
        lines.append(f"Status: {item.status}. {item.reason}")
        lines.append("")
        if item.call is not None:
            lines.append("Exact `unbrowse_do` arguments that would be sent:")
            lines.append("")
            lines.append("```json")
            lines.append(json.dumps({"tool": "unbrowse_do", "arguments": item.call.arguments()}, indent=2))
            lines.append("```")
        elif item.payload:
            lines.append("Fields that would be typed. No submit call is made for this job:")
            lines.append("")
            lines.append("```json")
            lines.append(json.dumps(item.payload, indent=2))
            lines.append("```")
        lines.append("")
    return "\n".join(lines)


def render_demo(run: Run, *, as_json: bool = False) -> str:
    if as_json:
        return _json(
            {
                "label": run.label,
                "note": run.note,
                "query": run.query,
                "matches": [_match(match) for match in run.matches],
                "applications": [_application(item) for item in run.applications],
                "timings": _timings(run),
                "slowest_ms": _slowest(run),
            }
        )
    lines = [f"# {run.label or 'Demo'}", ""]
    if run.note:
        lines.append(run.note)
        lines.append("")
    match_body = render_match(run)
    # Drop the match heading; the demo title is the snapshot name.
    match_lines = match_body.splitlines()
    if match_lines and match_lines[0].startswith("# "):
        match_lines = match_lines[1:]
        if match_lines and match_lines[0] == "":
            match_lines = match_lines[1:]
    lines.extend(match_lines)
    lines.append("")
    apply_body = render_apply(run)
    apply_lines = apply_body.splitlines()
    if apply_lines and apply_lines[0].startswith("# "):
        apply_lines = apply_lines[1:]
    lines.extend(apply_lines)
    lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def _speed_line(run: Run) -> str:
    slowest = _slowest(run, phase="search")
    search_ms = [item.ms for item in run.timings if item.phase == "search" and item.ms is not None]
    count = len([call for call in run.calls if call.kind == "search" and call.pages])
    if slowest is None:
        return "Search timings are on the table below."
    return (
        f"Warm search fan-out: {count or 1} pages batch, {len(run.jobs)} jobs parsed. "
        f"The slowest search page in this run is {slowest:,} ms, which is how long the batch waits. "
        f"The recorded search pages add up to {sum(search_ms):,} ms."
    )


def _slowest(run: Run, phase: str = "") -> int | None:
    values = [item.ms for item in run.timings if item.ms is not None and (not phase or item.phase == phase)]
    if not values:
        values = [item.ms for item in run.timings if item.ms is not None]
    return max(values) if values else None


def _timing_table(run: Run) -> str:
    lines = ["## Timings", "", "| Phase | Source | How | ms |", "| --- | --- | --- | ---: |"]
    for item in run.timings:
        ms = "" if item.ms is None else f"{item.ms:,}"
        lines.append(
            f"| {item.phase} | {SOURCE_LABEL.get(item.site, item.site)} | {item.how} | {ms} |"
        )
    return "\n".join(lines)


def _timings(run: Run) -> list[dict[str, Any]]:
    return [
        {"phase": item.phase, "site": item.site, "how": item.how, "ms": item.ms}
        for item in run.timings
    ]


def _job(job) -> dict[str, Any]:
    return {
        "source": job.source,
        "title": job.title,
        "company": job.company,
        "location": job.location,
        "url": job.url,
        "salary": job.salary,
        "apply_via": job.apply_via,
    }


def _match(match) -> dict[str, Any]:
    return {**_job(match.job), "decision": match.decision, "score": match.score, "reasons": match.reasons, "gaps": match.gaps}


def _application(item) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "status": item.status,
        "reason": item.reason,
        "submitted": item.submitted,
        "payload": item.payload,
    }
    if item.call is not None:
        payload["call"] = {"tool": "unbrowse_do", "arguments": item.call.arguments()}
    return payload


def _cell(text: str) -> str:
    return (text or "").replace("|", "\\|").replace("\n", " ")


def _json(payload: dict[str, Any]) -> str:
    return json.dumps(payload, indent=2) + "\n"
