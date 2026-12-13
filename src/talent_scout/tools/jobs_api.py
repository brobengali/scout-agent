"""Real Jobs API integration (Adzuna primary + Arbeitnow/Remotive public fallback) exposed as a LangChain @tool."""

from __future__ import annotations

import os
import re
from datetime import datetime, timezone
from typing import Any, Literal

from urllib.parse import urlparse

import httpx
from langchain_core.tools import tool
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from talent_scout.config import convert_currency
from talent_scout.guardrails import redact_secrets, sanitize_external_posting_text
from talent_scout.schemas import NormalizedPosting

ADZUNA_BASE_URL = "https://api.adzuna.com/v1/api/jobs"
JSEARCH_URL = "https://jsearch.p.rapidapi.com/search"
THEMUSE_URL = "https://www.themuse.com/api/public/jobs"
ARBEITNOW_URL = "https://www.arbeitnow.com/api/job-board-api"
REMOTIVE_URL = "https://remotive.com/api/remote-jobs"

ALLOWED_API_HOSTS: frozenset[str] = frozenset(
    {
        "api.adzuna.com",
        "jsearch.p.rapidapi.com",
        "www.themuse.com",
        "remotive.com",
        "www.arbeitnow.com",
    }
)

COUNTRY_CURRENCY_MAP: dict[str, str] = {
    "us": "USD",
    "gb": "GBP",
    "in": "INR",
    "ca": "CAD",
    "au": "AUD",
    "de": "EUR",
    "fr": "EUR",
    "nl": "EUR",
    "sg": "SGD",
}

LOCATION_TO_COUNTRY: dict[str, str] = {
    "india": "in",
    "bangalore": "in",
    "bengaluru": "in",
    "mumbai": "in",
    "delhi": "in",
    "hyderabad": "in",
    "pune": "in",
    "chennai": "in",
    "uk": "gb",
    "united kingdom": "gb",
    "london": "gb",
    "manchester": "gb",
    "usa": "us",
    "united states": "us",
    "austin": "us",
    "texas": "us",
    "new york": "us",
    "san francisco": "us",
    "seattle": "us",
    "chicago": "us",
    "canada": "ca",
    "toronto": "ca",
    "vancouver": "ca",
    "australia": "au",
    "sydney": "au",
    "melbourne": "au",
    "germany": "de",
    "berlin": "de",
    "munich": "de",
    "singapore": "sg",
}


def infer_country_code(location: str) -> str:
    """Infer a 2-letter Adzuna country code from a location string (defaults to 'us')."""
    loc_lower = (location or "").lower()
    for keyword, code in LOCATION_TO_COUNTRY.items():
        if keyword in loc_lower:
            return code
    return "us"


def normalize_salary_to_annual(
    salary_min: float | None,
    salary_max: float | None,
    period: Literal["annual", "monthly", "hourly", "unknown"] = "unknown",
    from_currency: str = "USD",
    target_currency: str = "USD",
) -> tuple[float | None, Literal["annual", "monthly", "hourly", "unknown"]]:
    """Convert raw min/max salary to a single annual midpoint in target_currency."""
    values = [v for v in (salary_min, salary_max) if v is not None and v > 0]
    if not values:
        return None, "unknown"

    midpoint = sum(values) / len(values)

    inferred_period = period
    if inferred_period == "unknown":
        if midpoint < 300:
            inferred_period = "hourly"
        elif midpoint < 25000 and from_currency.upper() in {"USD", "GBP", "EUR", "CAD", "AUD", "SGD"}:
            inferred_period = "monthly"
        else:
            inferred_period = "annual"

    multiplier = {"hourly": 2080.0, "monthly": 12.0, "annual": 1.0}.get(inferred_period, 1.0)
    annual_in_src = midpoint * multiplier
    annual_in_target = convert_currency(annual_in_src, from_currency, target_currency)
    return round(annual_in_target, 2), inferred_period


def _parse_salary_from_text(text: str, default_currency: str = "USD") -> tuple[float | None, float | None, str, Literal["annual", "monthly", "hourly", "unknown"]]:
    """Extract simple salary figures from free-text snippets when API fields are missing."""
    if not text:
        return None, None, default_currency, "unknown"
    # Match patterns like $120,000 - $150,000 or $50/hr or £60k-£80k
    hourly_match = re.search(r"([$£€])\s*(\d{2,3}(?:\.\d+)?)\s*(?:-|to)?\s*(?:[$£€]\s*(\d{2,3}(?:\.\d+)?))?\s*(?:/|\s*per\s*)(?:hr|hour)", text, re.I)
    if hourly_match:
        sym, low, high = hourly_match.group(1), float(hourly_match.group(2)), hourly_match.group(3)
        cur = {"$": "USD", "£": "GBP", "€": "EUR"}.get(sym, default_currency)
        return low, float(high) if high else low, cur, "hourly"

    annual_match = re.search(r"([$£€])\s*(\d{2,3}),(\d{3})\s*(?:-|to|–)?\s*(?:[$£€]\s*(\d{2,3}),(\d{3}))?", text)
    if annual_match:
        sym = annual_match.group(1)
        low = float(f"{annual_match.group(2)}{annual_match.group(3)}")
        high = float(f"{annual_match.group(4)}{annual_match.group(5)}") if annual_match.group(4) else low
        cur = {"$": "USD", "£": "GBP", "€": "EUR"}.get(sym, default_currency)
        return low, high, cur, "annual"

    return None, None, default_currency, "unknown"


def deduplicate_postings(postings: list[NormalizedPosting]) -> list[NormalizedPosting]:
    """Remove duplicate postings by ID/URL and normalized (title, company, location) key."""
    seen_ids: set[str] = set()
    seen_keys: set[tuple[str, str, str]] = set()
    unique: list[NormalizedPosting] = []

    for p in postings:
        pid = (p.id or "").strip().lower()
        key = (
            re.sub(r"\s+", " ", p.title.strip().lower()),
            re.sub(r"\s+", " ", p.company.strip().lower()),
            re.sub(r"\s+", " ", p.location.strip().lower()),
        )
        if pid and pid in seen_ids:
            continue
        if key in seen_keys:
            continue
        if pid:
            seen_ids.add(pid)
        seen_keys.add(key)
        unique.append(p)
    return unique


class TransientAPIError(Exception):
    """Raised on HTTP 429 or 5xx responses to trigger exponential backoff."""


@retry(
    retry=retry_if_exception_type((TransientAPIError, httpx.TimeoutException, httpx.ConnectError)),
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=1, max=6),
    reraise=True,
)
def _http_get_json(
    url: str,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    timeout: float = 12.0,
) -> dict[str, Any]:
    """Perform an allowlisted HTTPS GET with retry on rate-limits and transient network errors."""
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.netloc.lower() not in ALLOWED_API_HOSTS:
        raise ValueError(f"Blocked disallowed API URL host: {parsed.netloc}")
    with httpx.Client(timeout=timeout, follow_redirects=False) as client:
        resp = client.get(url, params=params, headers=headers)
        if resp.status_code == 429 or resp.status_code >= 500:
            raise TransientAPIError(f"HTTP {resp.status_code} from {parsed.netloc}")
        resp.raise_for_status()
        return resp.json()


def _fetch_from_adzuna(
    query: str,
    location: str,
    country_code: str,
    max_days_old: int,
    target_count: int,
    target_currency: str,
) -> tuple[list[NormalizedPosting], int, list[str]]:
    """Fetch postings from Adzuna API with pagination."""
    app_id = os.getenv("ADZUNA_APP_ID", "").strip()
    app_key = os.getenv("ADZUNA_APP_KEY", "").strip()
    if not app_id or not app_key:
        return [], 0, ["Adzuna credentials (ADZUNA_APP_ID / ADZUNA_APP_KEY) not configured."]

    results_per_page = 50
    max_pages = min(5, max(1, (target_count + results_per_page - 1) // results_per_page))
    src_currency = COUNTRY_CURRENCY_MAP.get(country_code.lower(), "USD")

    postings: list[NormalizedPosting] = []
    raw_total = 0
    errors: list[str] = []

    for page in range(1, max_pages + 1):
        url = f"{ADZUNA_BASE_URL}/{country_code.lower()}/search/{page}"
        params: dict[str, Any] = {
            "app_id": app_id,
            "app_key": app_key,
            "results_per_page": results_per_page,
            "what": query,
            "max_days_old": max_days_old,
            "content-type": "application/json",
        }
        if location and location.lower() not in {"remote", "anywhere", "any"}:
            params["where"] = location

        try:
            data = _http_get_json(
                url,
                params=params,
                headers={"Accept": "application/json"},
            )
        except Exception as exc:
            errors.append(f"Adzuna page {page} error: {redact_secrets(str(exc))}")
            break

        items = data.get("results", [])
        raw_total += len(items)
        if not items:
            break

        for item in items:
            s_min = item.get("salary_min")
            s_max = item.get("salary_max")
            is_predicted = str(item.get("salary_is_predicted", "0")).strip() == "1"
            annual_target, inferred_period = normalize_salary_to_annual(
                s_min, s_max, "unknown", src_currency, target_currency
            )
            loc_obj = item.get("location") or {}
            comp_obj = item.get("company") or {}
            postings.append(
                NormalizedPosting(
                    id=f"adzuna:{item.get('id', '')}",
                    title=sanitize_external_posting_text(item.get("title") or "Untitled", 160),
                    company=sanitize_external_posting_text(comp_obj.get("display_name") or "Unknown", 120),
                    location=sanitize_external_posting_text(loc_obj.get("display_name") or location or "Unknown", 120),
                    created_at=item.get("created") or "",
                    salary_min=s_min,
                    salary_max=s_max,
                    salary_currency=src_currency,
                    salary_period=inferred_period,
                    salary_is_predicted=is_predicted,
                    annual_salary_target=annual_target,
                    description_snippet=sanitize_external_posting_text(item.get("description") or "", 500),
                    url=item.get("redirect_url") or "",
                    source="adzuna",
                )
            )
        if len(postings) >= target_count:
            break

    return postings, raw_total, errors


def _fetch_from_jsearch(
    query: str,
    location: str,
    max_days_old: int,
    target_count: int,
    target_currency: str,
) -> tuple[list[NormalizedPosting], int, list[str]]:
    """Fetch worldwide postings from JSearch (RapidAPI) when RAPIDAPI_KEY is configured."""
    rapid_key = os.getenv("RAPIDAPI_KEY", "").strip()
    if not rapid_key:
        return [], 0, []

    date_posted = "week" if max_days_old <= 7 else ("month" if max_days_old <= 30 else "all")
    search_q = f"{query} in {location}" if location and location.lower() not in {"any", "anywhere"} else query
    headers = {
        "x-rapidapi-key": rapid_key,
        "x-rapidapi-host": "jsearch.p.rapidapi.com",
    }
    try:
        data = _http_get_json(
            JSEARCH_URL,
            params={"query": search_q, "page": "1", "num_pages": "2", "date_posted": date_posted},
            headers=headers,
        )
    except Exception as exc:
        return [], 0, [f"JSearch API error: {redact_secrets(str(exc))}"]

    items = data.get("data", [])
    postings: list[NormalizedPosting] = []
    for item in items:
        s_min = item.get("job_min_salary")
        s_max = item.get("job_max_salary")
        s_cur = item.get("job_salary_currency") or "USD"
        raw_period = (item.get("job_salary_period") or "unknown").lower()
        period_map: dict[str, Literal["annual", "monthly", "hourly", "unknown"]] = {
            "year": "annual",
            "annual": "annual",
            "month": "monthly",
            "hour": "hourly",
        }
        period = period_map.get(raw_period, "unknown")
        annual_target, inferred_period = normalize_salary_to_annual(
            s_min, s_max, period, s_cur, target_currency
        )
        loc_parts = [p for p in (item.get("job_city"), item.get("job_state"), item.get("job_country")) if p]
        postings.append(
            NormalizedPosting(
                id=f"jsearch:{item.get('job_id', '')}",
                title=sanitize_external_posting_text(item.get("job_title") or "Untitled", 160),
                company=sanitize_external_posting_text(item.get("employer_name") or "Unknown", 120),
                location=sanitize_external_posting_text(", ".join(loc_parts) or location or "Unknown", 120),
                created_at=item.get("job_posted_at_datetime_utc") or "",
                salary_min=s_min,
                salary_max=s_max,
                salary_currency=s_cur,
                salary_period=inferred_period,
                annual_salary_target=annual_target,
                description_snippet=sanitize_external_posting_text(item.get("job_description") or "", 500),
                url=item.get("job_apply_link") or "",
                source="jsearch",
            )
        )
        if len(postings) >= target_count:
            break
    return postings, len(items), []


def _fetch_from_themuse(
    query: str,
    location: str,
    target_count: int,
    target_currency: str,
) -> tuple[list[NormalizedPosting], int, list[str]]:
    """Fetch postings from The Muse public API (free, no key required, global companies)."""
    try:
        data = _http_get_json(THEMUSE_URL, params={"page": 1})
    except Exception as exc:
        return [], 0, [f"The Muse API error: {redact_secrets(str(exc))}"]

    items = data.get("results", [])
    postings: list[NormalizedPosting] = []
    loc_lower = (location or "").lower()

    for item in items:
        title = sanitize_external_posting_text(item.get("name") or "Untitled", 160)
        desc = sanitize_external_posting_text(item.get("contents") or "", 500)
        if not _matches_query(title, desc, query):
            continue
        locs = [loc.get("name", "") for loc in (item.get("locations") or []) if loc.get("name")]
        loc_str = ", ".join(locs) or "Flexible"
        if loc_lower and loc_lower not in {"remote", "anywhere", "any"}:
            if loc_lower not in loc_str.lower() and "flexible" not in loc_str.lower() and "remote" not in loc_str.lower():
                continue
        comp_obj = item.get("company") or {}
        refs = item.get("refs") or {}
        postings.append(
            NormalizedPosting(
                id=f"themuse:{item.get('id', '')}",
                title=title,
                company=sanitize_external_posting_text(comp_obj.get("name") or "Unknown", 120),
                location=sanitize_external_posting_text(loc_str, 120),
                created_at=item.get("publication_date") or "",
                description_snippet=desc,
                url=refs.get("landing_page") or "",
                source="themuse",
            )
        )
        if len(postings) >= target_count:
            break
    return postings, len(items), []


def _matches_query(title: str, description: str, query: str) -> bool:
    """Check if a posting matches at least one meaningful token from the query."""
    tokens = [t for t in re.split(r"\W+", query.lower()) if len(t) > 2]
    if not tokens:
        return True
    haystack = f"{title} {description}".lower()
    return any(tok in haystack for tok in tokens)


def _fetch_from_remotive(
    query: str,
    location: str,
    target_count: int,
    target_currency: str,
) -> tuple[list[NormalizedPosting], int, list[str]]:
    """Fetch postings from Remotive public API (no key required)."""
    errors: list[str] = []
    try:
        data = _http_get_json(REMOTIVE_URL, params={"search": query, "limit": min(100, target_count * 2)})
    except Exception as exc:
        return [], 0, [f"Remotive API error: {exc}"]

    jobs = data.get("jobs", [])
    postings: list[NormalizedPosting] = []
    loc_lower = (location or "").lower()

    for job in jobs:
        title = job.get("title") or "Untitled"
        desc = re.sub(r"<[^>]+>", " ", job.get("description") or "")
        cand_loc = job.get("candidate_required_location") or "Worldwide"

        if loc_lower and loc_lower not in {"remote", "anywhere", "any"}:
            # Allow worldwide/anywhere postings or matching region
            if loc_lower not in cand_loc.lower() and "worldwide" not in cand_loc.lower() and "anywhere" not in cand_loc.lower():
                continue

        s_min, s_max, s_cur, s_period = _parse_salary_from_text(job.get("salary") or "", "USD")
        annual_target, inferred_period = normalize_salary_to_annual(
            s_min, s_max, s_period, s_cur, target_currency
        )
        postings.append(
            NormalizedPosting(
                id=f"remotive:{job.get('id', '')}",
                title=title,
                company=job.get("company_name") or "Unknown",
                location=cand_loc,
                created_at=job.get("publication_date") or "",
                salary_min=s_min,
                salary_max=s_max,
                salary_currency=s_cur,
                salary_period=inferred_period,
                annual_salary_target=annual_target,
                description_snippet=desc[:600],
                url=job.get("url") or "",
                source="remotive",
            )
        )
        if len(postings) >= target_count:
            break

    return postings, len(jobs), errors


def _fetch_from_arbeitnow(
    query: str,
    location: str,
    target_count: int,
    target_currency: str,
) -> tuple[list[NormalizedPosting], int, list[str]]:
    """Fetch postings from Arbeitnow public API (no key required)."""
    errors: list[str] = []
    postings: list[NormalizedPosting] = []
    raw_total = 0
    loc_lower = (location or "").lower()

    for page in (1, 2):
        try:
            data = _http_get_json(ARBEITNOW_URL, params={"page": page})
        except Exception as exc:
            errors.append(f"Arbeitnow page {page} error: {exc}")
            break

        jobs = data.get("data", [])
        raw_total += len(jobs)
        if not jobs:
            break

        for job in jobs:
            title = job.get("title") or "Untitled"
            desc = re.sub(r"<[^>]+>", " ", job.get("description") or "")
            if not _matches_query(title, desc, query):
                continue

            job_loc = job.get("location") or ("Remote" if job.get("remote") else "Unknown")
            if loc_lower and loc_lower not in {"remote", "anywhere", "any"}:
                if loc_lower not in job_loc.lower() and not job.get("remote"):
                    continue

            s_min, s_max, s_cur, s_period = _parse_salary_from_text(desc, "EUR")
            annual_target, inferred_period = normalize_salary_to_annual(
                s_min, s_max, s_period, s_cur, target_currency
            )
            created_ts = job.get("created_at")
            created_iso = (
                datetime.fromtimestamp(created_ts, tz=timezone.utc).isoformat()
                if isinstance(created_ts, (int, float))
                else str(created_ts or "")
            )
            postings.append(
                NormalizedPosting(
                    id=f"arbeitnow:{job.get('slug', '')}",
                    title=title,
                    company=job.get("company_name") or "Unknown",
                    location=job_loc,
                    created_at=created_iso,
                    salary_min=s_min,
                    salary_max=s_max,
                    salary_currency=s_cur,
                    salary_period=inferred_period,
                    annual_salary_target=annual_target,
                    description_snippet=desc[:600],
                    url=job.get("url") or "",
                    source="arbeitnow",
                )
            )
            if len(postings) >= target_count:
                break
        if len(postings) >= target_count:
            break

    return postings, raw_total, errors


@tool
def fetch_job_postings(
    query: str,
    location: str,
    country_code: str = "us",
    max_days_old: int = 30,
    target_count: int = 40,
    target_currency: str = "USD",
) -> dict[str, Any]:
    """Fetch real job postings from Adzuna (primary) with automatic fallback to public APIs (Remotive, Arbeitnow).

    Args:
        query: Job title or search keywords, e.g. 'Data Analyst' or 'Software Engineer'.
        location: City, state, country, or 'Remote'.
        country_code: 2-letter ISO country code for Adzuna (e.g. 'us', 'in', 'gb').
        max_days_old: Maximum age of postings in days (1 to 180).
        target_count: Desired number of postings to retrieve.
        target_currency: Target currency code for normalizing salaries (e.g. 'USD', 'INR').

    Returns:
        Dictionary with normalized postings, raw_count, sources_used, errors, and assumptions.
    """
    all_postings: list[NormalizedPosting] = []
    sources_used: list[str] = []
    errors: list[str] = []
    assumptions: list[str] = []
    raw_total = 0

    adzuna_posts, adzuna_raw, adzuna_errs = _fetch_from_adzuna(
        query=query,
        location=location,
        country_code=country_code,
        max_days_old=max_days_old,
        target_count=target_count,
        target_currency=target_currency,
    )
    errors.extend(adzuna_errs)
    raw_total += adzuna_raw
    if adzuna_posts:
        all_postings.extend(adzuna_posts)
        sources_used.append("adzuna")

    # Try JSearch (RapidAPI) if RAPIDAPI_KEY is configured and more postings are needed
    if len(all_postings) < target_count:
        js_posts, js_raw, js_errs = _fetch_from_jsearch(
            query=query,
            location=location,
            max_days_old=max_days_old,
            target_count=target_count - len(all_postings),
            target_currency=target_currency,
        )
        errors.extend(js_errs)
        raw_total += js_raw
        if js_posts:
            all_postings.extend(js_posts)
            sources_used.append("jsearch")

    # Fallback to free no-key public APIs in parallel if Adzuna/JSearch returned < 5 postings
    if len(all_postings) < min(5, target_count):
        if not all_postings:
            assumptions.append(
                "Primary keyed Jobs APIs returned no results or were unconfigured; used free no-key public APIs (Remotive, Arbeitnow, The Muse)."
            )
        from concurrent.futures import ThreadPoolExecutor

        remaining = max(5, target_count - len(all_postings))
        with ThreadPoolExecutor(max_workers=3) as pool:
            f_rem = pool.submit(_fetch_from_remotive, query, location, remaining, target_currency)
            f_arb = pool.submit(_fetch_from_arbeitnow, query, location, remaining, target_currency)
            f_muse = pool.submit(_fetch_from_themuse, query, location, remaining, target_currency)
            for src_name, fut in (("remotive", f_rem), ("arbeitnow", f_arb), ("themuse", f_muse)):
                p_list, r_cnt, errs = fut.result()
                errors.extend(errs)
                raw_total += r_cnt
                if p_list:
                    all_postings.extend(p_list)
                    sources_used.append(src_name)

    deduped = deduplicate_postings(all_postings)
    return {
        "postings": [p.model_dump() for p in deduped],
        "raw_count": raw_total,
        "deduped_count": len(deduped),
        "sources_used": sources_used,
        "errors": errors,
        "assumptions": assumptions,
    }
