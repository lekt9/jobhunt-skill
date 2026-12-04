"""Recorded page payloads. A fixture replay does not start a node and does not open a socket."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from jobhunt_skill.models import Call, PageHit


class FixtureStore:
    def __init__(self, path: Path):
        self.path = path
        raw = json.loads((path / "responses.json").read_text(encoding="utf-8"))
        if not isinstance(raw, dict) or not isinstance(raw.get("pages"), dict):
            raise ValueError(f"{path / 'responses.json'} needs an object with a pages map")
        self.meta = raw.get("meta") if isinstance(raw.get("meta"), dict) else {}
        self.pages: dict[str, Any] = raw["pages"]

    def example_label(self) -> str:
        return str(self.meta.get("label") or "fixture")

    def example_note(self) -> str:
        return str(self.meta.get("note") or "")

    def query(self) -> str:
        return str(self.meta.get("query") or "python backend")

    def page(self, url: str, phase: str) -> PageHit:
        found = self.pages.get(url)
        if not isinstance(found, dict):
            return PageHit(site="", url=url, how="error", ms=None, data=None, error="not in the fixture", phase=phase)
        ms = found.get("ms")
        return PageHit(
            site=str(found.get("site") or ""),
            url=url,
            how=str(found.get("how") or "called"),
            ms=int(ms) if isinstance(ms, int) else None,
            data=found.get("data"),
            error=str(found.get("error") or ""),
            phase=phase,
        )


class FixtureEndpoint:
    """Replay recorded pages. A submit URL is returned as stored and is not a live POST."""

    def __init__(self, store: FixtureStore):
        self.store = store

    def execute(self, call: Call) -> list[PageHit]:
        if call.pages:
            return [self.store.page(str(page.get("url") or ""), call.kind) for page in call.pages]
        return [self.store.page(call.url, call.kind)]
