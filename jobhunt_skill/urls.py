"""Search and detail URLs. The query lives in the URL so a new search replays one route."""

from __future__ import annotations

import re
from urllib.parse import quote, quote_plus

_BOARD = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,80}$")


def board_slug(value: str, label: str) -> str:
    text = (value or "").strip()
    if not _BOARD.fullmatch(text):
        raise ValueError(f"{label} board slug must be letters, numbers, '_' or '-' (got {value!r})")
    return text


def linkedin_search(query: str, location: str = "Singapore", start: int = 0) -> str:
    return (
        "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search"
        f"?keywords={quote_plus(query)}&location={quote_plus(location)}&start={int(start)}"
    )


def linkedin_detail(job_id: str) -> str:
    return f"https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{quote(job_id)}"


def mcf_search(query: str, page: int = 0) -> str:
    return (
        "https://www.mycareersfuture.gov.sg/search"
        f"?search={quote_plus(query)}&sortBy=new_posting_date&page={int(page)}"
    )


def mcf_detail(uuid: str) -> str:
    return f"https://api.mycareersfuture.gov.sg/v2/jobs/{quote(uuid)}"


def indeed_search(query: str, location: str = "Singapore") -> str:
    return f"https://sg.indeed.com/jobs?q={quote_plus(query)}&l={quote_plus(location)}&sort=date"


def indeed_detail(job_key: str) -> str:
    return f"https://sg.indeed.com/viewjob?jk={quote(job_key)}"


def jobstreet_search(query: str, location: str = "Singapore", page: int = 1) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", query.lower()).strip("-") or "jobs"
    place = re.sub(r"[^A-Za-z0-9]+", "-", location).strip("-") or "Singapore"
    return f"https://sg.jobstreet.com/{quote(slug)}-jobs/in-{quote(place)}?page={int(page)}&sortmode=ListedDate"


def jobstreet_detail(job_id: str) -> str:
    return f"https://sg.jobstreet.com/job/{quote(job_id)}"


def greenhouse_board(board: str) -> str:
    return f"https://boards-api.greenhouse.io/v1/boards/{board_slug(board, 'Greenhouse')}/jobs?content=true"


def greenhouse_detail(board: str, job_id: str) -> str:
    return (
        f"https://boards-api.greenhouse.io/v1/boards/{board_slug(board, 'Greenhouse')}/jobs/{quote(str(job_id))}"
    )


def greenhouse_submit(board: str, job_id: str) -> str:
    """Greenhouse's documented job-board application URL (POST the same path)."""
    return greenhouse_detail(board, job_id)


def lever_board(company: str) -> str:
    return f"https://api.lever.co/v0/postings/{board_slug(company, 'Lever')}?mode=json"


def lever_submit(company: str, posting_id: str) -> str:
    """The hosted posting. No partner key is added; a key would be a credential."""
    return f"https://jobs.lever.co/{board_slug(company, 'Lever')}/{quote(str(posting_id))}"


def ashby_board(board: str) -> str:
    return f"https://api.ashbyhq.com/posting-api/job-board/{board_slug(board, 'Ashby')}"


def ashby_submit(board: str, job_id: str) -> str:
    """Ashby's public posting API is read-only. The application page is the hosted form."""
    return f"https://jobs.ashbyhq.com/{board_slug(board, 'Ashby')}/{quote(str(job_id))}/application"
