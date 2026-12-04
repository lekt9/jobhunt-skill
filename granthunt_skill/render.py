"""Text and JSON output for the commands."""

from __future__ import annotations

import json
from typing import Any

from granthunt_skill.engine import Run, describe_calls
from granthunt_skill.tracker import state_for

SOURCE_LABEL = {
    "macrogrants": "macrogrants",
    "emergent": "Emergent Ventures",
    "devpost": "Devpost",
    "google": "Google for Startups",
    "aws": "AWS Activate",
    "nvidia": "NVIDIA Inception",
    "producthunt": "Product Hunt",
    "betalist": "BetaList",
    "yc": "Y Combinator",
}


def render_learn(run: Run, *, as_json: bool = False) -> str:
    if as_json:
        return _json({"learned": sorted(run.learned), "calls": describe_calls(run.calls), "timings": _timings(run)})
    lines = ["# Learn", "", "One source at a time. No pages batch.", ""]
    for call in run.calls:
        lines.append(f"- {SOURCE_LABEL.get(call.site, call.site)}: {call.url}")
    if run.learned:
        lines.extend(["", "Recorded: " + ", ".join(sorted(run.learned)) + "."])
    lines.append("")
    return "\n".join(lines)


def render_search(run: Run, *, as_json: bool = False) -> str:
    payload = {
        "query": run.query,
        "programs": [_program(program) for program in run.programs],
        "timings": _timings(run),
        "slowest_ms": _slowest(run),
    }
    if as_json:
        return _json(payload)
    lines = [f"# Search: {run.query}", ""]
    lines.append(_speed_line(run))
    lines.extend(["", _tracker_header()])
    for program in run.programs:
        lines.append(_tracker_row(program.name, program.url, program.amount, program.deadline, program.eligibility, "", ""))
    if not run.programs:
        lines.append("| No programs parsed from the replies. |  |  |  |  |  |  |")
    lines.extend(["", _timing_table(run), ""])
    return "\n".join(lines)


def render_match(run: Run, *, as_json: bool = False) -> str:
    payload = {
        "query": run.query,
        "matches": [_match(match) for match in run.matches],
        "tracker": [_tracker_dict(match, None) for match in run.matches],
        "timings": _timings(run),
        "slowest_ms": _slowest(run),
    }
    if as_json:
        return _json(payload)
    lines = [f"# Match: {run.query}", ""]
    lines.append(_speed_line(run))
    lines.extend(["", _tracker_header()])
    for match in run.matches:
        program = match.program
        lines.append(
            _tracker_row(
                program.name,
                program.url,
                program.amount,
                program.deadline,
                program.eligibility,
                state_for(match.decision, hold=match.hold),
                _why(match),
            )
        )
    lines.extend(["", _timing_table(run), ""])
    return "\n".join(lines)


def render_apply(run: Run, *, as_json: bool = False) -> str:
    payload = {
        "query": run.query,
        "applications": [_application(item) for item in run.applications],
        "tracker": [_tracker_dict(match, _application_for(run, match)) for match in run.matches],
        "note": "Nothing is sent unless this command was started with --submit and each application was confirmed.",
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
    lines.append(_tracker_header())
    for match in run.matches:
        application = _application_for(run, match)
        status = state_for(
            match.decision,
            application.status if application else "",
            hold=match.hold,
        )
        program = match.program
        lines.append(
            _tracker_row(program.name, program.url, program.amount, program.deadline, program.eligibility, status, _why(match))
        )
    lines.append("")
    if not run.applications:
        lines.append("No selected program to draft.")
        lines.append("")
        return "\n".join(lines)
    for item in run.applications:
        program = item.program
        lines.append(f"## {program.name}")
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
            lines.append("Draft answers. No submit call is made for this program:")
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
                "tracker": [_tracker_dict(match, _application_for(run, match)) for match in run.matches],
                "timings": _timings(run),
                "slowest_ms": _slowest(run),
            }
        )
    lines = [f"# {run.label or 'Demo'}", ""]
    if run.note:
        lines.append(run.note)
        lines.append("")
    body = render_apply(run)
    body_lines = body.splitlines()
    if body_lines and body_lines[0].startswith("# "):
        body_lines = body_lines[1:]
        if body_lines and body_lines[0] == "":
            body_lines = body_lines[1:]
    lines.extend(body_lines)
    lines.append("")
    lines.append(_speed_line(run))
    lines.append("")
    lines.append(_timing_table(run))
    lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def _tracker_header() -> str:
    return "\n".join(
        [
            "| Name | Link | Amount | Deadline | Eligibility | Status | Why |",
            "| --- | --- | --- | --- | --- | --- | --- |",
        ]
    )


def _tracker_row(name: str, link: str, amount: str, deadline: str, eligibility: str, status: str, why: str) -> str:
    return (
        f"| {_cell(name)} | {_cell(link)} | {_short(amount, 80)} | {_short(deadline, 80)} | "
        f"{_short(eligibility, 140)} | {_cell(status)} | {_short(why, 160)} |"
    )


def _tracker_dict(match, application) -> dict[str, Any]:
    program = match.program
    status = state_for(match.decision, application.status if application else "", hold=match.hold)
    return {
        "name": program.name,
        "link": program.url,
        "amount": program.amount,
        "deadline": program.deadline,
        "eligibility": program.eligibility,
        "status": status,
        "score": match.score,
        "decision": match.decision,
    }


def _application_for(run: Run, match):
    for item in run.applications:
        if item.program.key == match.program.key:
            return item
    return None


def _why(match) -> str:
    return match.reasons[0] if match.reasons else ""


def _speed_line(run: Run) -> str:
    slowest = _slowest(run, phase="search")
    search_ms = [item.ms for item in run.timings if item.phase == "search" and item.ms is not None]
    count = len([call for call in run.calls if call.kind == "search" and call.pages])
    if slowest is None:
        return "Search timings are on the table below."
    return (
        f"Warm search fan-out: {count or 1} pages batch, {len(run.programs)} programs parsed. "
        f"The slowest recorded search page is {slowest:,} ms, which is how long that batch would wait. "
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
        lines.append(f"| {item.phase} | {SOURCE_LABEL.get(item.site, item.site)} | {item.how} | {ms} |")
    return "\n".join(lines)


def _timings(run: Run) -> list[dict[str, Any]]:
    return [{"phase": item.phase, "site": item.site, "how": item.how, "ms": item.ms} for item in run.timings]


def _program(program) -> dict[str, Any]:
    return {
        "source": program.source,
        "name": program.name,
        "kind": program.kind,
        "url": program.url,
        "amount": program.amount,
        "deadline": program.deadline,
        "eligibility": program.eligibility,
        "blocks": list(program.blocks),
    }


def _match(match) -> dict[str, Any]:
    return {
        **_program(match.program),
        "decision": match.decision,
        "score": match.score,
        "reasons": match.reasons,
        "gaps": match.gaps,
    }


def _application(item) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "name": item.program.name,
        "link": item.program.url,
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


def _short(text: str, limit: int) -> str:
    cell = _cell(text)
    if len(cell) <= limit:
        return cell
    return cell[: limit - 1].rstrip() + "…"


def _json(payload: dict[str, Any]) -> str:
    return json.dumps(payload, indent=2) + "\n"
