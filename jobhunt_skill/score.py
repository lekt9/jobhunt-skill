"""Deterministic fit check.

JobHunt asked a model for apply/skip plus a 0-10 score. This harness keeps the
rules that were already code: a title on the avoid list is a skip, and a stated
salary whose top is under the candidate's floor is a skip. Skill overlap is
counted from the profile's Skills section. Nothing is invented to fill a gap.
"""

from __future__ import annotations

import re

from jobhunt_skill.models import Job, Match
from jobhunt_skill.profile import Profile
from jobhunt_skill.salary import salary_top_monthly

_SENIOR = re.compile(r"\b(intern(ship)?|vp|vice president|chief|director|head of)\b", re.I)
_SINGAPORE = re.compile(r"singapore|islandwide|hybrid|remote", re.I)


def score_job(job: Job, profile: Profile, *, query: str = "", min_score: float = 6) -> Match:
    title = job.title or ""
    blob = job.blob()
    reasons: list[str] = []
    gaps: list[str] = []

    avoid = _avoid_hit(title, profile.avoid)
    if avoid:
        return Match(job, "skip", 0, [f"Title matches an avoid word ({avoid})."], gaps)

    top = salary_top_monthly(job.salary) or salary_top_monthly(blob)
    floor = profile.salary_floor
    if floor and top and top + 1e-6 < floor:
        return Match(
            job,
            "skip",
            0,
            [f"Stated pay tops out at SGD {top:,.0f} a month, under the SGD {floor:,.0f} floor."],
            gaps,
        )

    hits = [skill for skill in profile.skills if _has_skill(blob, skill)]
    score = 4.0
    if hits:
        score += min(4.0, float(len(hits)))
        reasons.append("Skills in the posting: " + ", ".join(hits[:8]) + ".")
    else:
        gaps.append("None of the profile's listed skills appear in the posting text.")
        reasons.append("No listed skill from the profile showed up in the posting.")

    query_hits = [token for token in _query_tokens(query) if _has_skill(title, token)]
    if query_hits:
        score += 2
        reasons.append("Title matches the search: " + ", ".join(query_hits) + ".")

    if job.location and not _SINGAPORE.search(job.location):
        score -= 3
        gaps.append(f"Location is {job.location}, which does not read as Singapore, hybrid, or remote.")
        reasons.append("Location is outside the Singapore search.")

    senior = _SENIOR.search(title)
    if senior and senior.group(1).casefold().startswith("intern"):
        # Already handled when "intern" is on the avoid list. A title that says
        # intern without that word on the list still loses points.
        score -= 4
        reasons.append("Title reads as an internship.")
    elif senior:
        score -= 3
        reasons.append(f"Title looks more senior than the profile ({senior.group(0)}).")

    if floor and not top:
        gaps.append("The posting does not state comparable monthly pay, so the floor was not applied.")
    elif floor and top:
        reasons.append(f"Stated pay (top SGD {top:,.0f} a month) clears the floor.")

    score = max(0.0, min(10.0, score))
    decision = "apply" if score + 1e-9 >= min_score else "skip"
    if decision == "skip" and not reasons:
        reasons.append(f"Score {score:.0f} is under {min_score:.0f}.")
    if decision == "apply":
        reasons.append(f"Score {score:.0f} meets the {min_score:.0f} line. This is a draft, not an application.")
    return Match(job, decision, score, reasons, gaps)


def _avoid_hit(title: str, avoid: list[str]) -> str:
    folded = title.casefold()
    for word in avoid:
        token = word.strip().casefold()
        if not token:
            continue
        if token == "intern" and re.search(r"\bintern(?:ship)?\b", folded):
            return word.strip()
        if re.search(rf"\b{re.escape(token)}\b", folded):
            return word.strip()
    return ""


def _query_tokens(query: str) -> list[str]:
    return [token for token in re.findall(r"[A-Za-z][A-Za-z0-9+#.]{2,}", query or "")]


def _has_skill(text: str, skill: str) -> bool:
    if not skill:
        return False
    return re.search(rf"(?<![A-Za-z0-9]){re.escape(skill)}(?![A-Za-z0-9])", text or "", re.I) is not None
