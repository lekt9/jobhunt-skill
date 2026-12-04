"""Score a program against the answer bank. No model, and no invented facts.

Hard stops: a scam flag, an avoid word, a closed or past deadline, invite-only,
a stated age or entity limit the profile fails, a cash grant under the minimum,
and a company that is too old or not incorporated when the page requires it.
An unstated amount is not treated as clearing a minimum. Credits, prizes, and
investments are not compared to a cash-grant minimum.
"""

from __future__ import annotations

import re
from datetime import date

from granthunt_skill.adapters import scan_text
from granthunt_skill.apply import BLOCK_TEXT, fill
from granthunt_skill.models import Match, Program
from granthunt_skill.profile import Profile

_LATE = re.compile(r"late applications?", re.I)
_AVOID = re.compile(r"\b{word}\w*", re.I)
_MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}
_DATE = re.compile(
    r"\b(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|"
    r"Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
    r"\.?\s+(\d{1,2})(?:st|nd|rd|th)?(?:,)?\s+(\d{4})\b",
    re.I,
)
_LESS_THAN = re.compile(r"less than (\d+) years", re.I)
_LAST = re.compile(r"(?:founded in the last|within the last) (\d+) years", re.I)
_PLACE = re.compile(r"must be (?:based|located|resident) in ([A-Z][A-Za-z]+(?: [A-Z][A-Za-z]+)?)", re.I)
_LATE_STAGE = {"series b", "series c", "series d", "series e", "public", "ipo"}
_VERY_LATE = {"series d", "series e", "public", "ipo"}


def score_program(
    program: Program,
    profile: Profile,
    *,
    min_score: float = 6,
    today: date | None = None,
) -> Match:
    today = today or date.today()
    gaps = fill(program, profile)[1]
    safety = [BLOCK_TEXT[block] for block in program.blocks if block in BLOCK_TEXT]
    scam_reasons = list(program.scam_reasons)
    for reason in scan_text(program.blob())[1]:
        if reason not in scam_reasons:
            scam_reasons.append(reason)

    if scam_reasons:
        return _skip(program, gaps, [f"Scam flag: {reason}." for reason in scam_reasons] + safety)

    avoid = _avoid_hit(program.blob(), profile.avoid)
    if avoid:
        return _skip(program, gaps, [f"Matches an avoid word ({avoid})."] + safety)

    if program.open_state.casefold() in {"ended", "closed"}:
        return _skip(program, gaps, ["The listing is closed."] + safety)

    end = deadline_end(program.deadline)
    if end and end < today and not _LATE.search(f"{program.deadline}\n{program.eligibility}\n{program.text}"):
        return _skip(program, gaps, [f"Deadline {end.isoformat()} is in the past."] + safety)

    if program.invite_only and profile.invited != "yes":
        return _skip(program, gaps, ["Invite only, and the answer bank does not say you were invited."] + safety)

    age_limit = _age_limit(program, profile, today)
    if age_limit:
        return _skip(program, gaps, [age_limit] + safety)

    if _incorporated_block(program, profile):
        return _skip(program, gaps, ["The program requires an incorporated company, and the answer bank says no."] + safety)

    stage_block = _stage_block(program, profile)
    if stage_block:
        return _skip(program, gaps, [stage_block] + safety)

    place = _PLACE.search(program.eligibility)
    if place and place.group(1).casefold() not in profile.location.casefold():
        return _skip(program, gaps, [f"Requires being based in {place.group(1)}."] + safety)

    amount_block = _amount_block(program, profile)
    if amount_block:
        return _skip(program, gaps, [amount_block] + safety)

    entity_block = _entity_block(program, profile)
    hits = _hits(profile.skills, program.blob())
    score = round(10 * len(hits) / len(profile.skills)) if profile.skills else 0
    focus = f"Focus words on the page: {', '.join(hits) if hits else 'none'}."
    extra = [focus]
    if program.catalog_fallback:
        extra.append(f"Standing catalog checked { _checked() }. The reply had no structured programs.")

    if entity_block:
        decision = "review" if program.alternate_path or not profile.entity else "skip"
        if decision == "skip":
            return _skip(program, gaps, [entity_block] + safety)
        reasons = [entity_block, *safety, *extra]
        return Match(program, "review", score, reasons, gaps)

    if _age_unknown(program, profile):
        gaps = [*gaps, "Age is not an approved fact. The program requires applicants to be at least 13."]
    if "working mvp" in program.eligibility.casefold() and not profile.answer("mvp"):
        gaps = [*gaps, "Working MVP is not an approved fact, so it was not claimed."]

    decision = "apply" if score >= min_score else "pass"
    return Match(program, decision, score, [*safety, *extra], gaps)


def deadline_end(text: str) -> date | None:
    found = list(_DATE.finditer(text or ""))
    if not found:
        return None
    token, day, year = found[-1].group(1), int(found[-1].group(2)), int(found[-1].group(3))
    month = _MONTHS.get(token.lower()[:3])
    if month is None:
        return None
    try:
        return date(year, month, day)
    except ValueError:
        return None


def money_max(amount: str) -> int | None:
    nums = [int(item.replace(",", "")) for item in re.findall(r"\$\s*([0-9][0-9,]*)", amount or "")]
    return max(nums) if nums else None


def _hits(skills: list[str], blob: str) -> list[str]:
    found = []
    for skill in skills:
        root = re.escape(skill.casefold().rstrip("s"))
        if len(skill) < 2:
            continue
        if re.search(rf"\b{root}s?\b(?!-)", blob, re.I):
            found.append(skill)
    return found


def _avoid_hit(blob: str, avoid: list[str]) -> str:
    for word in avoid:
        if len(word) < 4:
            if re.search(rf"\b{re.escape(word)}\b", blob, re.I):
                return word
            continue
        if re.search(rf"\b{re.escape(word)}\w*", blob, re.I):
            return word
    return ""


def _age_limit(program: Program, profile: Profile, today: date) -> str:
    if profile.age is not None and re.search(r"at least 13|13 years of age|13 or older", program.eligibility, re.I):
        if profile.age < 13:
            return "The program requires applicants to be at least 13."
    if not profile.founded:
        return ""
    age = today.year - profile.founded
    less = _LESS_THAN.search(program.eligibility)
    if less and age >= int(less.group(1)):
        return f"The program wants a company less than {less.group(1)} years old. Founded year {profile.founded} does not fit."
    last = _LAST.search(program.eligibility)
    if last and age > int(last.group(1)):
        return f"The program wants a company founded in the last {last.group(1)} years. Founded year {profile.founded} does not fit."
    return ""


def _age_unknown(program: Program, profile: Profile) -> bool:
    if profile.age is not None:
        return False
    return re.search(r"at least 13|13 years of age|13 or older", program.eligibility, re.I) is not None


def _incorporated_block(program: Program, profile: Profile) -> bool:
    if profile.incorporated != "no":
        return False
    return re.search(r"officially incorporated|must be incorporated", program.eligibility, re.I) is not None


def _stage_block(program: Program, profile: Profile) -> str:
    stage = profile.stage.casefold()
    eligibility = program.eligibility.casefold()
    if not stage:
        return ""
    if "pre-series b" in eligibility and stage in _LATE_STAGE:
        return "The program is for pre-Series B companies."
    if ("series d or later" in eligibility or "not received series d" in eligibility) and stage in _VERY_LATE:
        return "The program excludes Series D and later."
    return ""


def _entity_block(program: Program, profile: Profile) -> str:
    excluded = {item.casefold() for item in program.excludes}
    if not excluded:
        return ""
    if not profile.entity:
        listed = ", ".join(sorted(excluded))
        return f"Entity is not an approved fact, and this program excludes: {listed}."
    if profile.entity in excluded:
        if program.alternate_path:
            return program.alternate_path
        return f"The answer bank says {profile.entity}, and this program excludes that."
    return ""


def _amount_block(program: Program, profile: Profile) -> str:
    if program.kind != "grant" or profile.min_amount is None:
        return ""
    top = money_max(program.amount)
    if top is None:
        return ""
    if top < profile.min_amount:
        return f"Stated grant tops out at ${top:,}, under the ${profile.min_amount:,} minimum."
    return ""


def _skip(program: Program, gaps: list[str], reasons: list[str]) -> Match:
    return Match(program, "skip", 0, reasons, gaps)


def _checked() -> str:
    from granthunt_skill.sources import CHECKED

    return CHECKED
