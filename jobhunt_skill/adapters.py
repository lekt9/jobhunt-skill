"""Turn a site's own payload into jobs. HTML is only the guest markup a route already returned.

Parsers accept the JSON a learned route returns, and the guest HTML JobHunt already
knew how to read (LinkedIn job cards, Indeed mosaic data, JobStreet cards). They
do not fetch anything.
"""

from __future__ import annotations

import re
from html import unescape
from typing import Any

from jobhunt_skill.models import Job

_DECOY_RUN = "0123456789abcdef" * 2
_DECOY_RE = re.compile(r"a1b2c3d4e5f6")


def indeed_job_key(jk: object) -> str:
    """A real Indeed job key: 16 hex digits, and not one of the trap-card keys."""
    text = str(jk or "")
    if not re.fullmatch(r"[0-9a-f]{16}", text) or text in _DECOY_RUN or _DECOY_RE.match(text):
        return ""
    return text


def parse_site(site: str, data: Any, *, board: str = "") -> list[Job]:
    parser = PARSERS.get(site)
    if parser is None:
        return []
    if site in {"greenhouse", "lever", "ashby"}:
        return parser(data, board=board)
    return parser(data)


def parse_linkedin(data: Any, *, board: str = "") -> list[Job]:
    del board
    jobs = _from_records(data, _linkedin_record, source="linkedin")
    if jobs:
        return jobs
    html = _as_text(data)
    if not html:
        return []
    out: list[Job] = []
    parts = re.split(r'data-entity-urn="urn:li:jobPosting:', html)
    for chunk in parts[1:]:
        match = re.match(r"(\d+)", chunk)
        if not match:
            continue
        job_id = match.group(1)
        title = _class_text(chunk, "base-search-card__title") or _class_text(chunk, "top-card-layout__title")
        company = _class_text(chunk, "base-search-card__subtitle") or _class_text(chunk, "topcard__org-name-link")
        location = _class_text(chunk, "job-search-card__location") or _class_text(chunk, "topcard__flavor--bullet")
        description = _class_text(chunk, "show-more-less-html__markup") or _class_text(chunk, "description__text")
        if not title:
            continue
        out.append(
            Job(
                source="linkedin",
                title=title,
                company=company,
                location=location,
                url=f"https://www.linkedin.com/jobs/view/{job_id}/",
                text=description,
                detail_url=f"https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{job_id}",
                apply_url=f"https://www.linkedin.com/jobs/view/{job_id}/",
                apply_via="human",
                human_reason="LinkedIn apply uses the person's own LinkedIn session. This harness does not submit it.",
                job_id=job_id,
            )
        )
    return out


def _linkedin_record(item: dict[str, Any]) -> Job | None:
    job_id = str(item.get("job_id") or item.get("id") or "")
    if not job_id and isinstance(item.get("entityUrn"), str):
        found = re.search(r"(\d{6,})", item["entityUrn"])
        job_id = found.group(1) if found else ""
    title = str(item.get("title") or "").strip()
    if not title or not job_id:
        return None
    return Job(
        source="linkedin",
        title=title,
        company=str(item.get("company") or item.get("companyName") or "").strip(),
        location=str(item.get("location") or "").strip(),
        url=str(item.get("url") or f"https://www.linkedin.com/jobs/view/{job_id}/"),
        salary=str(item.get("salary") or ""),
        text=str(item.get("description") or item.get("text") or ""),
        detail_url=f"https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{job_id}",
        apply_url=str(item.get("url") or f"https://www.linkedin.com/jobs/view/{job_id}/"),
        apply_via="human",
        human_reason="LinkedIn apply uses the person's own LinkedIn session. This harness does not submit it.",
        job_id=job_id,
    )


def parse_mcf(data: Any, *, board: str = "") -> list[Job]:
    del board
    records = _records(data, "results")
    if not records and isinstance(data, dict) and data.get("uuid"):
        records = [data]
    out: list[Job] = []
    for item in records:
        uuid = str(item.get("uuid") or "")
        title = str(item.get("title") or "").strip()
        if not uuid or not title:
            continue
        company = _mcf_company(item)
        districts = ((item.get("address") or {}).get("districts") or []) if isinstance(item.get("address"), dict) else []
        location = ", ".join(str(d.get("location") or "") for d in districts if isinstance(d, dict)) or "Singapore"
        salary, _salary_max = _mcf_salary(item.get("salary") or {})
        text = _html_to_text(str(item.get("description") or ""))
        skills = [str(s.get("skill")) for s in item.get("skills") or [] if isinstance(s, dict) and s.get("skill")]
        if skills:
            text = (text + "\n\nSkills listed: " + ", ".join(skills)).strip()
        if salary:
            text = (text + "\n\nSalary: " + salary).strip()
        meta = item.get("metadata") or {}
        url = str(meta.get("jobDetailsUrl") or f"https://www.mycareersfuture.gov.sg/job/{uuid}")
        out.append(
            Job(
                source="mycareersfuture",
                title=title,
                company=company,
                location=location,
                url=url,
                salary=salary,
                text=text,
                detail_url=f"https://api.mycareersfuture.gov.sg/v2/jobs/{uuid}",
                apply_url=url,
                apply_via="human",
                human_reason="MyCareersFuture applications need Singpass. The harness will not submit them.",
                job_id=uuid,
            )
        )
    return out


def _mcf_company(item: dict[str, Any]) -> str:
    hiring = item.get("hiringCompany") or {}
    posted = item.get("postedCompany") or {}
    if isinstance(hiring, dict) and hiring.get("name"):
        return str(hiring["name"])
    if isinstance(posted, dict):
        return str(posted.get("name") or "")
    return ""


def _mcf_salary(sal: dict[str, Any]) -> tuple[str, float]:
    if not isinstance(sal, dict) or not sal.get("minimum"):
        return "", 0.0
    period = ""
    kind = sal.get("type")
    if isinstance(kind, dict):
        period = str(kind.get("salaryType") or "")
    top = sal.get("maximum") or sal["minimum"]
    return f"SGD {sal['minimum']:,}-{top:,} {period}".strip(), float(top)


def parse_indeed(data: Any, *, board: str = "") -> list[Job]:
    del board
    records = _indeed_results(data)
    out: list[Job] = []
    for item in records:
        key = indeed_job_key(item.get("jobkey") or item.get("jobKey") or item.get("key"))
        if not key:
            continue
        title = str(item.get("displayTitle") or item.get("title") or "").strip()
        if not title:
            continue
        salary = ""
        snippet = item.get("salarySnippet")
        if isinstance(snippet, dict):
            salary = str(snippet.get("text") or "")
        salary = salary or str(item.get("salary") or "")
        description = str(item.get("description") or item.get("sanitizedJobDescription") or "")
        out.append(
            Job(
                source="indeed",
                title=_clean(title),
                company=_clean(str(item.get("company") or item.get("companyName") or "")),
                location=_clean(str(item.get("formattedLocation") or item.get("location") or "")),
                url=f"https://sg.indeed.com/viewjob?jk={key}",
                salary=_clean(salary),
                text=_html_to_text(description) if "<" in description else description,
                detail_url=f"https://sg.indeed.com/viewjob?jk={key}",
                apply_url=f"https://sg.indeed.com/viewjob?jk={key}",
                apply_via="human",
                human_reason="Indeed apply uses the person's own Indeed session. This harness does not submit it.",
                job_id=key,
            )
        )
    return out


def _indeed_results(data: Any) -> list[dict[str, Any]]:
    if isinstance(data, list):
        return [item for item in data if isinstance(item, dict)]
    if not isinstance(data, dict):
        return []
    if isinstance(data.get("results"), list):
        return [item for item in data["results"] if isinstance(item, dict)]
    mosaic = data.get("mosaicProviderJobCardsModel")
    if isinstance(mosaic, dict) and isinstance(mosaic.get("results"), list):
        return [item for item in mosaic["results"] if isinstance(item, dict)]
    meta = data.get("metaData")
    if isinstance(meta, dict):
        return _indeed_results(meta)
    return []


def parse_jobstreet(data: Any, *, board: str = "") -> list[Job]:
    del board
    records = _records(data, "jobs", "data")
    if records:
        out = []
        for item in records:
            title = str(item.get("title") or "").strip()
            job_id = str(item.get("id") or "")
            if not title:
                continue
            url = str(item.get("url") or (f"https://sg.jobstreet.com/job/{job_id}" if job_id else ""))
            out.append(
                Job(
                    source="jobstreet",
                    title=title,
                    company=str(item.get("company") or "").strip(),
                    location=str(item.get("location") or "").strip(),
                    url=url,
                    salary=str(item.get("salary") or ""),
                    text=str(item.get("description") or item.get("text") or ""),
                    detail_url=url,
                    apply_url=url,
                    apply_via="human",
                    human_reason="JobStreet apply stays on JobStreet unless the posting names another board. This harness does not submit it.",
                    job_id=job_id,
                )
            )
        return out
    html = _as_text(data)
    if not html or "data-automation" not in html:
        return []
    out = []
    for chunk in re.split(r"<article\b", html)[1:]:
        title = _attr_text(chunk, "jobTitle") or _attr_text(chunk, "job-detail-title")
        if not title:
            continue
        href = _attr_href(chunk, "jobTitle")
        found = re.search(r"/job/(\d+)", href)
        job_id = found.group(1) if found else ""
        url = f"https://sg.jobstreet.com/job/{job_id}" if job_id else href
        description = _attr_text(chunk, "jobAdDetails")
        out.append(
            Job(
                source="jobstreet",
                title=title,
                company=_attr_text(chunk, "jobCompany") or _attr_text(chunk, "advertiser-name"),
                location=_attr_text(chunk, "jobLocation") or _attr_text(chunk, "job-detail-location"),
                url=url,
                salary=_attr_text(chunk, "jobSalary") or _attr_text(chunk, "job-detail-salary"),
                text=description,
                detail_url=url,
                apply_url=url,
                apply_via="human",
                human_reason="JobStreet apply stays on JobStreet unless the posting names another board. This harness does not submit it.",
                job_id=job_id,
            )
        )
    return out


def parse_greenhouse(data: Any, *, board: str = "") -> list[Job]:
    records = _records(data, "jobs")
    if not records and isinstance(data, dict) and data.get("id") and data.get("title"):
        records = [data]
    out: list[Job] = []
    for item in records:
        title = str(item.get("title") or "").strip()
        job_id = str(item.get("id") or "")
        if not title or not job_id:
            continue
        location = item.get("location")
        if isinstance(location, dict):
            location = str(location.get("name") or "")
        content = _html_to_text(str(item.get("content") or item.get("description") or ""))
        questions = _questions(item.get("questions") or [])
        absolute = str(item.get("absolute_url") or "")
        out.append(
            Job(
                source="greenhouse",
                title=title,
                company=str(item.get("company_name") or item.get("company") or board),
                location=str(location or ""),
                url=absolute or f"https://boards.greenhouse.io/{board}/jobs/{job_id}",
                salary=str(item.get("salary") or ""),
                text=content,
                detail_url=f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs/{job_id}",
                apply_url=f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs/{job_id}",
                apply_via="greenhouse",
                job_id=job_id,
                board=board,
                questions=questions,
            )
        )
    return out


def parse_lever(data: Any, *, board: str = "") -> list[Job]:
    records = data if isinstance(data, list) else _records(data, "postings", "data")
    if not records and isinstance(data, dict) and data.get("id") and (data.get("text") or data.get("title")):
        records = [data]
    out: list[Job] = []
    for item in records:
        title = str(item.get("text") or item.get("title") or "").strip()
        job_id = str(item.get("id") or "")
        if not title or not job_id:
            continue
        categories = item.get("categories") or {}
        location = str(categories.get("location") or item.get("location") or "") if isinstance(categories, dict) else ""
        text = str(item.get("descriptionPlain") or item.get("description") or "")
        hosted = str(item.get("hostedUrl") or f"https://jobs.lever.co/{board}/{job_id}")
        out.append(
            Job(
                source="lever",
                title=title,
                company=str(item.get("company") or board),
                location=location,
                url=hosted,
                salary=str(item.get("salary") or ""),
                text=_html_to_text(text) if "<" in text else text,
                detail_url=hosted,
                apply_url=f"https://jobs.lever.co/{board}/{job_id}",
                apply_via="lever",
                job_id=job_id,
                board=board,
                questions=_questions(item.get("questions") or []),
            )
        )
    return out


def parse_ashby(data: Any, *, board: str = "") -> list[Job]:
    records = _records(data, "jobs")
    if not records and isinstance(data, dict) and data.get("id") and data.get("title"):
        records = [data]
    out: list[Job] = []
    for item in records:
        title = str(item.get("title") or "").strip()
        job_id = str(item.get("id") or "")
        if not title or not job_id:
            continue
        compensation = item.get("compensation") or {}
        salary = ""
        if isinstance(compensation, dict):
            salary = str(compensation.get("compensationTierSummary") or compensation.get("summary") or "")
        salary = salary or str(item.get("salary") or "")
        text = str(item.get("descriptionPlain") or item.get("descriptionHtml") or item.get("description") or "")
        url = str(item.get("jobUrl") or f"https://jobs.ashbyhq.com/{board}/{job_id}")
        out.append(
            Job(
                source="ashby",
                title=title,
                company=str(item.get("company") or board),
                location=str(item.get("location") or ""),
                url=url,
                salary=salary,
                text=_html_to_text(text) if "<" in text else text,
                detail_url=url,
                apply_url=f"https://jobs.ashbyhq.com/{board}/{job_id}/application",
                apply_via="ashby",
                job_id=job_id,
                board=board,
                questions=_questions(item.get("questions") or []),
            )
        )
    return out


PARSERS = {
    "linkedin": parse_linkedin,
    "mycareersfuture": parse_mcf,
    "indeed": parse_indeed,
    "jobstreet": parse_jobstreet,
    "greenhouse": parse_greenhouse,
    "lever": parse_lever,
    "ashby": parse_ashby,
}


def _questions(raw: Any) -> list[dict[str, Any]]:
    out = []
    if not isinstance(raw, list):
        return out
    for item in raw:
        if isinstance(item, str):
            out.append({"label": item, "required": True})
            continue
        if not isinstance(item, dict):
            continue
        label = str(item.get("label") or item.get("question") or item.get("text") or "").strip()
        if not label:
            continue
        required = item.get("required")
        out.append({"label": label, "required": True if required is None else bool(required)})
    return out


def _records(data: Any, *keys: str) -> list[dict[str, Any]]:
    if isinstance(data, list):
        return [item for item in data if isinstance(item, dict)]
    if not isinstance(data, dict):
        return []
    for key in keys:
        value = data.get(key)
        if isinstance(value, list):
            return [item for item in value if isinstance(item, dict)]
    inner = data.get("data")
    if isinstance(inner, dict):
        return _records(inner, *keys)
    return []


def _from_records(data: Any, build, *, source: str) -> list[Job]:
    del source
    records = _records(data, "jobs", "results", "data")
    if not records and isinstance(data, dict) and (data.get("title") or data.get("job_id")):
        records = [data]
    out = []
    for item in records:
        job = build(item)
        if job is not None:
            out.append(job)
    return out


def _as_text(data: Any) -> str:
    if isinstance(data, str):
        return data
    if isinstance(data, dict):
        for key in ("html", "text", "body", "content"):
            value = data.get(key)
            if isinstance(value, str) and value.strip():
                return value
    return ""


def _class_text(chunk: str, class_name: str) -> str:
    match = re.search(rf'class="[^"]*{re.escape(class_name)}[^"]*"[^>]*>(.*?)</', chunk, re.S)
    if not match:
        return ""
    return _clean(re.sub(r"<[^>]+>", " ", match.group(1)))


def _attr_text(chunk: str, automation: str) -> str:
    match = re.search(
        rf'data-automation="{re.escape(automation)}"[^>]*>(.*?)</',
        chunk,
        re.S,
    )
    if not match:
        return ""
    return _clean(re.sub(r"<[^>]+>", " ", match.group(1)))


def _attr_href(chunk: str, automation: str) -> str:
    match = re.search(rf'data-automation="{re.escape(automation)}"[^>]*href="([^"]+)"', chunk)
    if match:
        return unescape(match.group(1))
    match = re.search(rf'href="([^"]+)"[^>]*data-automation="{re.escape(automation)}"', chunk)
    return unescape(match.group(1)) if match else ""


def _html_to_text(fragment: str) -> str:
    if not fragment:
        return ""
    text = re.sub(r"<(script|style)\b[^>]*>.*?</\1>", " ", fragment, flags=re.S | re.I)
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.I)
    text = re.sub(r"</p>", "\n", text, flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    return _clean(unescape(text))


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()
