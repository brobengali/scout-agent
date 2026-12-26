"""Pydantic v2 schemas for structured inputs, intermediate outputs, and the final MarketBrief."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class HiringRequest(BaseModel):
    """Structured representation of a client's hiring request."""

    role: str = Field(..., description="Target job role or title, e.g. 'Data Analyst'")
    location: str = Field(..., description="Target city, state, country, or 'Remote'")
    seniority: str | None = Field(
        default=None, description="Optional seniority level, e.g. 'Junior', 'Mid', 'Senior', 'Lead'"
    )
    work_mode: Literal["remote", "hybrid", "onsite", "any"] = Field(
        default="any", description="Preferred work arrangement"
    )
    currency: str = Field(
        default="USD", description="Target currency code for compensation reporting (e.g. USD, INR, GBP)"
    )
    raw_input: str = Field(default="", description="Original free-text hiring request if provided")


class ClarificationAssessment(BaseModel):
    """LLM decision on whether the hiring request is clear enough to search or needs HITL clarification."""

    is_clear: bool = Field(
        ...,
        description="True if role and location are specific enough to run a targeted job search; False if ambiguous.",
    )
    reasoning: str = Field(
        ..., description="Brief explanation of why the request is clear or what is ambiguous."
    )
    questions: list[str] = Field(
        default_factory=list,
        max_length=3,
        description="1 to 3 targeted clarifying questions if is_clear is False; empty if True.",
    )


class SearchPlan(BaseModel):
    """Search parameters drafted before calling the jobs API."""

    title_variants: list[str] = Field(
        ...,
        min_length=1,
        max_length=5,
        description="Primary job title and 1-4 realistic variants to search.",
    )
    location: str = Field(..., description="Normalized location query string.")
    country_code: str = Field(
        default="us",
        description="2-letter ISO country code for Adzuna (e.g. us, in, gb, ca, au, de, sg).",
    )
    date_days: int = Field(
        default=30,
        ge=1,
        le=180,
        description="Recency window in days for postings.",
    )
    target_postings: int = Field(
        default=40,
        ge=10,
        le=250,
        description="Target number of postings to gather.",
    )
    broaden_notes: str = Field(
        default="",
        description="Notes explaining any broadening applied on retry.",
    )


class NormalizedPosting(BaseModel):
    """Canonical representation of a single job posting across any jobs API source."""

    id: str
    title: str
    company: str = "Unknown"
    location: str = "Unknown"
    created_at: str = ""
    salary_min: float | None = None
    salary_max: float | None = None
    salary_currency: str = "USD"
    salary_period: Literal["annual", "monthly", "hourly", "unknown"] = "unknown"
    salary_is_predicted: bool = Field(
        default=False,
        description="True when salary is an Adzuna estimate (salary_is_predicted == 1) rather than employer-disclosed.",
    )
    annual_salary_target: float | None = Field(
        default=None,
        description="Midpoint salary normalized to annual in the target currency.",
    )
    description_snippet: str = ""
    url: str = ""
    source: str = "adzuna"


class BatchAnalysisResult(BaseModel):
    """Structured analysis output for a single batch of postings (fan-out via LangGraph Send)."""

    batch_index: int = Field(..., description="Zero-based index of this batch.")
    posting_count: int = Field(..., ge=0, description="Number of relevant postings in this batch.")
    recent_count_7d: int = Field(default=0, ge=0, description="Postings published within last 7 days.")
    recent_count_30d: int = Field(default=0, ge=0, description="Postings published within last 30 days.")
    employers: dict[str, int] = Field(
        default_factory=dict, description="Mapping of employer name -> posting count in this batch."
    )
    normalized_annual_salaries: list[float] = Field(
        default_factory=list,
        description="Annualized salary midpoints in target currency from this batch.",
    )
    disclosed_salary_count: int = Field(
        default=0, ge=0, description="Number of postings in this batch that disclose pay."
    )
    skill_counts: dict[str, int] = Field(
        default_factory=dict,
        description="Canonical skill name -> number of postings in this batch mentioning it (max 1 per posting).",
    )
    batch_notes: str = Field(default="", description="Any anomalies or observations in this batch.")


class DemandMetrics(BaseModel):
    """Aggregated demand & volume metrics across all analysed postings."""

    total_relevant_postings: int
    recent_7d: int
    recent_30d: int
    top_employers: list[dict[str, int | str]] = Field(
        default_factory=list, description="List of {'company': str, 'count': int}"
    )


class CompensationMetrics(BaseModel):
    """Aggregated compensation statistics in one currency and annual period."""

    currency: str
    period: Literal["annual"] = "annual"
    disclosed_count: int
    disclosed_share_pct: float
    min_salary: float | None = None
    p25_salary: float | None = None
    median_salary: float | None = None
    p75_salary: float | None = None
    max_salary: float | None = None


class SkillCount(BaseModel):
    """A canonical skill and the number of postings requesting it."""

    skill: str
    posting_count: int
    share_pct: float


class Insight(BaseModel):
    """An evidence-backed market finding with explicit confidence tag."""

    dimension: Literal["Demand", "Compensation", "Skills"]
    claim: str
    confidence: Literal["High", "Medium", "Low"]
    evidence_count: int = Field(..., ge=0, description="Exact number of postings supporting this insight.")
    rationale: str = Field(..., description="Why this confidence tag was assigned.")


class Recommendations(BaseModel):
    """Actionable client recommendations for the job campaign."""

    suggested_title: str
    salary_band: str
    top_skills_to_lead: list[str] = Field(..., min_length=1, max_length=8)
    job_description_notes: str


class HiringOutlook(BaseModel):
    """Single overall hiring difficulty rating with a one-line justification."""

    rating: Literal["Favourable", "Competitive", "Hard to fill"]
    reason: str = Field(..., description="Concise one-line justification grounded in the data.")


class RunNotes(BaseModel):
    """Audit trail of the agent run: HITL questions/answers, counts, sources, and assumptions."""

    questions_asked: list[str] = Field(default_factory=list)
    answers_given: list[str] = Field(default_factory=list)
    postings_fetched_raw: int = 0
    postings_analysed: int = 0
    retries_used: int = 0
    data_sources: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)


class BriefSynthesisLLM(BaseModel):
    """LLM-generated narrative sections grounded in pre-computed deterministic stats."""

    summary: str = Field(..., description="2-3 sentences summarizing the market for this role and location.")
    insights: list[Insight] = Field(
        ..., min_length=3, max_length=6, description="3-6 insights covering Demand, Compensation, and Skills."
    )
    recommendations: Recommendations
    hiring_outlook: HiringOutlook
    additional_assumptions: list[str] = Field(default_factory=list)


class CareerPage(BaseModel):
    title: str
    url: str
    excerpt: str
    matches: list[str]
    related_url: str | None = None
    company_url: str | None = None
    company_context: str | None = None


class MarketBrief(BaseModel):
    """Final structured Talent Market Brief deliverable (JSON + Markdown)."""

    career_pages: list[CareerPage] = Field(default_factory=list)
    role: str
    location: str
    currency: str
    summary: str
    demand: DemandMetrics
    compensation: CompensationMetrics
    top_skills: list[SkillCount]
    insights: list[Insight]
    recommendations: Recommendations
    hiring_outlook: HiringOutlook
    run_notes: RunNotes
