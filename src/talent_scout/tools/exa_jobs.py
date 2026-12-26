"""Read-only career page research. Keep web content outside model prompts."""
import hashlib
import os
import re
from urllib.parse import urlsplit

from talent_scout.guardrails import redact_secrets, sanitize_external_posting_text
from talent_scout.schemas import CareerPage, HiringRequest, NormalizedPosting, SearchPlan


def _host(url: str) -> str:
    try:
        parts = urlsplit(url)
        if (parts.scheme == "https" and not parts.username and parts.hostname
                and re.fullmatch(r"[a-z0-9.-]+", parts.hostname)
                and not re.search(r"[\s<>\\]", url)):
            return parts.hostname.removeprefix("www.")
    except ValueError:
        pass
    return ""


def _contains(text: str, term: str) -> bool:
    return bool(term.strip() and re.search(r"(?<!\w)" + re.escape(term.strip()) + r"(?!\w)", text, re.I))


def _rank(page, plan, req, postings):
    title = sanitize_external_posting_text(page.title or "", 160)
    body = sanitize_external_posting_text(page.text or "", 6000)
    text = title + " " + body
    if not body or re.search(
        r"no longer (accepting applications|available)|position has been filled|"
        r"job (has )?expired|applications (are )?closed", text, re.I
    ):
        return None
    role = next((t for t in plan.title_variants if _contains(text, t)), None)
    if not role:
        return None
    matches = [role]
    for term in (plan.location, req.seniority, req.work_mode if req.work_mode != "any" else None):
        if term and term not in matches and _contains(text, term):
            matches.append(term)
    related = next((p.url for p in postings
                    if _host(p.url) and _host(p.url) != _host(page.url)
                    and p.company.lower() != "unknown" and _contains(text, p.company)
                    and _contains(p.title, role) and _contains(p.location, plan.location)
                    and _contains(text, plan.location)), None)
    start = max(0, body.lower().find(role.lower()) - 60)
    return CareerPage(title=title or role, url=page.url, excerpt=body[start:start+260],
                      matches=matches, related_url=related)


def research(plan: SearchPlan | None, req: HiringRequest, postings: list[NormalizedPosting],
             user_id: str) -> tuple[list[CareerPage], str]:
    key = os.getenv("EXA_API_KEY", "").strip()
    if not key or not plan:
        return [], ""
    try:
        from exa_py import Exa

        client = Exa(api_key=key, timeout=12)
        uid = hashlib.sha256(user_id.encode()).hexdigest()
        mode = "" if req.work_mode == "any" else req.work_mode
        query = f"{req.seniority or ''} {' or '.join(plan.title_variants)} {mode} jobs in {plan.location} last {plan.date_days} days"
        result = client.search(
            redact_secrets(query.strip()), type="auto", contents={"highlights": True},
            objective="Rank current employer career pages first. Find role, location, company "
                      "and work arrangement. Exclude closed vacancies and generic directories.",
            user_location=plan.country_code.upper(), user_identifier=uid,
        )
        urls = list(dict.fromkeys(r.url for r in result.results if _host(r.url)))[:5]
        if not urls:
            return [], "Exa found no eligible career links."
        fetched = client.get_contents(urls, text={"max_characters": 6000}, max_age_hours=0,
                                      livecrawl_timeout=6000, user_identifier=uid)
        live = {s.id for s in fetched.statuses or []
                if s.status == "success" and s.source == "crawled" and s.id in urls}
        pages = {}
        for page in fetched.results:
            if page.url in live and (item := _rank(page, plan, req, postings)):
                pages[item.url] = item
        ranked = sorted(pages.values(), key=lambda item: (len(item.matches), bool(item.related_url)),
                        reverse=True)
        # Limit company research to the highest-ranked cross-source candidate.
        candidate = next((p for p in ranked if p.related_url), None)
        if candidate:
            employer = next(p.company for p in postings if p.url == candidate.related_url)
            try:
                company = redact_secrets(sanitize_external_posting_text(employer, 100))
                info = client.search(
                    f"{company} company overview and careers", type="auto",
                    objective="Prioritize the employer's own company and careers pages. "
                              "Find its products and teams. Exclude unrelated namesakes.",
                    contents={"highlights": True}, user_identifier=uid,
                )
                for hit in info.results:
                    snippet = sanitize_external_posting_text(" ".join(hit.highlights or []), 360)
                    if snippet and _host(hit.url) and _contains(snippet, company):
                        candidate.company_url = hit.url
                        candidate.company_context = snippet
                        break
            except Exception:
                pass  # Optional context must never discard the career pages.
        return ranked, (f"Exa retrieved {len(live)}/{len(urls)} pages live. "
                        f"{len(ranked)} matched. Check availability before applying.")
    except Exception:
        # Provider errors may contain credentials or private request parameters.
        return [], "Exa research unavailable. Job board statistics are unaffected."
