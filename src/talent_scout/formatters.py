"""Formatters to render MarketBrief into client-ready Markdown and JSON."""

from __future__ import annotations

from talent_scout.schemas import MarketBrief


def _fmt_money(amount: float | None, currency: str) -> str:
    if amount is None:
        return "N/A"
    return f"{currency} {amount:,.0f}"


def render_brief_markdown(brief: MarketBrief) -> str:
    """Render a MarketBrief Pydantic model into a clean, client-ready Markdown report."""
    comp = brief.compensation
    demand = brief.demand
    outlook = brief.hiring_outlook
    rec = brief.recommendations
    notes = brief.run_notes

    lines: list[str] = [
        f"# Talent Market Brief: {brief.role} — {brief.location}",
        "",
        f"**Hiring Outlook:** `{outlook.rating}` — {outlook.reason}",
        "",
        "## Executive Summary",
        brief.summary,
        "",
        "## Market Snapshot",
        f"- **Relevant Postings Analysed:** {demand.total_relevant_postings} "
        f"(Last 7d: {demand.recent_7d} | Last 30d: {demand.recent_30d})",
        f"- **Pay Disclosure Rate:** {comp.disclosed_share_pct:.1f}% "
        f"({comp.disclosed_count} of {demand.total_relevant_postings} postings)",
        f"- **Annual Compensation ({comp.currency}):** "
        f"Median {_fmt_money(comp.median_salary, comp.currency)} | "
        f"Middle 50% (IQR): {_fmt_money(comp.p25_salary, comp.currency)} – {_fmt_money(comp.p75_salary, comp.currency)} | "
        f"Range: {_fmt_money(comp.min_salary, comp.currency)} – {_fmt_money(comp.max_salary, comp.currency)}",
        "",
    ]

    if demand.top_employers:
        lines.append("### Top Hiring Employers")
        for emp in demand.top_employers[:8]:
            lines.append(f"- **{emp['company']}**: {emp['count']} postings")
        lines.append("")

    if brief.top_skills:
        lines.append("### Most-Requested Skills")
        lines.append("| Skill | Postings | Share |")
        lines.append("|---|---:|---:|")
        for sk in brief.top_skills[:12]:
            lines.append(f"| {sk.skill} | {sk.posting_count} | {sk.share_pct:.1f}% |")
        lines.append("")

    lines.append("## Key Insights")
    for ins in brief.insights:
        lines.append(
            f"- **[{ins.confidence} Confidence | {ins.evidence_count} postings]** "
            f"*{ins.dimension}*: {ins.claim} ({ins.rationale})"
        )
    lines.append("")

    lines.extend(
        [
            "## Recommendations for Job Campaign",
            f"- **Suggested Job Title:** {rec.suggested_title}",
            f"- **Recommended Salary Band:** {rec.salary_band}",
            f"- **Top Skills to Lead With:** {', '.join(rec.top_skills_to_lead)}",
            f"- **Job Description Guidance:** {rec.job_description_notes}",
            "",
            "## Run Notes & Methodology",
            f"- **Raw Postings Fetched:** {notes.postings_fetched_raw} | "
            f"**Deduplicated & Analysed:** {notes.postings_analysed} | "
            f"**Search Retries Used:** {notes.retries_used}",
            f"- **Data Sources:** {', '.join(notes.data_sources) if notes.data_sources else 'None'}",
        ]
    )

    if notes.questions_asked:
        lines.append("- **Clarifying Q&A:**")
        for idx, q in enumerate(notes.questions_asked):
            ans = notes.answers_given[idx] if idx < len(notes.answers_given) else "(no answer)"
            lines.append(f"  - *Q:* {q} → *A:* {ans}")
    else:
        lines.append("- **Clarifying Q&A:** Skipped (request was sufficiently specific).")

    if notes.assumptions:
        lines.append("- **Assumptions & Caveats:**")
        for a in notes.assumptions:
            lines.append(f"  - {a}")

    lines.append("")
    if brief.career_pages:
        lines.extend(["", "## Career pages found with Exa", "",
                      "Ranked by matching terms. Confirm availability before applying.", ""])
        for page in brief.career_pages:
            lines.append(f"- <{page.url}>")
            if page.company_url:
                lines.append(f"  - Company source: <{page.company_url}>")
            if page.related_url:
                lines.append(f"  - Possible job board match: <{page.related_url}>")

    return "\n".join(lines)
