"""Monthly SGD salary reads, carried over from JobHunt's extract.py.

The hunt used these to skip a posting whose stated top is under the candidate's
floor. Hourly, daily, weekly, and foreign-currency figures are not compared.
"""

from __future__ import annotations

import re

_PER_YEAR_RE = re.compile(r"year|annum|annual|yearly|\bp\.?\s?a\b|\byr\b", re.I)
_PER_MONTH_RE = re.compile(r"month|\bmth|\bp\.?\s?m\b", re.I)
_PER_HOUR_RE = re.compile(r"hour|\bhr\b", re.I)
_PER_DAY_OR_WEEK_RE = re.compile(r"\bday\b|daily|\bweek|per diem", re.I)
_FOREIGN_CURRENCY_RE = re.compile(
    r"\b(usd|eur|gbp|myr|rm|hkd|aud|inr|idr|php|thb|cny|rmb|jpy|vnd)\b|"
    r"\b(us|hk|a)\$|[€£₹¥]",
    re.I,
)
_AMOUNT_RE = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(k\b)?", re.I)
_K_RANGE_RE = re.compile(r"(\d+(?:\.\d+)?)(\s*(?:-|–|to)\s*\d+(?:\.\d+)?\s*k\b)", re.I)
_LOWEST_YEARLY_PAY = 20_000


def monthly(amount: float, period: str) -> float:
    """An amount per `period` as a monthly figure. Uncomparable periods return 0."""
    if _PER_MONTH_RE.search(period or ""):
        return amount
    if _PER_YEAR_RE.search(period or ""):
        return amount / 12
    if _PER_HOUR_RE.search(period or "") or _PER_DAY_OR_WEEK_RE.search(period or ""):
        return 0.0
    return amount


def _spread_k(text: str) -> str:
    """'5-6k' means 5k-6k."""
    return _K_RANGE_RE.sub(r"\1k\2", text or "")


def salary_top_monthly(text: str) -> float:
    """Top of a stated range in SGD a month. 0 means not stated or not comparable.

    '$5,500 – $8,000 per month' -> 8000. '$84,000 – $120,000 per year' -> 10000.
    Doubt reads high when a month and a year are both named, so a floor does not
    skip a job the figure might still clear.
    """
    if not text or _FOREIGN_CURRENCY_RE.search(text):
        return 0.0
    amounts = [float(n.replace(",", "")) * (1000 if k else 1) for n, k in _AMOUNT_RE.findall(_spread_k(text))]
    amounts = [a for a in amounts if a >= 100]
    if not amounts:
        return 0.0
    top = max(amounts)
    if _PER_YEAR_RE.search(text):
        if _PER_MONTH_RE.search(text):
            return top
        return top / 12 if top >= _LOWEST_YEARLY_PAY else top
    return monthly(top, text)


def parse_salary_floor(text: str) -> float:
    """'SGD 8,500 per month' or '180k a year' -> monthly SGD. 0 if no number."""
    text = _spread_k(text or "")
    match = _AMOUNT_RE.search(text)
    if not match:
        return 0.0
    amount = float(match.group(1).replace(",", "")) * (1000 if match.group(2) else 1)
    window = text[max(0, match.start() - 20) : match.end() + 25]
    return monthly(amount, window)
