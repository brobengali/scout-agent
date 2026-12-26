"""Typed LangGraph StateGraph schema for Talent Market Scout."""

from __future__ import annotations

import operator
from typing import Annotated, Any, TypedDict

from talent_scout.schemas import (
    BatchAnalysisResult,
    HiringRequest,
    MarketBrief,
    NormalizedPosting,
    SearchPlan,
)


class ScoutState(TypedDict, total=False):
    """Explicit typed state passed between LangGraph nodes.

    Every field is documented for transparent debugging and interview walkthroughs:
    - raw_query: Original user hiring request text.
    - request: Parsed HiringRequest (role, location, seniority, work_mode, currency).
    - is_clear: Routing flag set by assess_clarity_node.
    - clarity_reasoning: Why the request was deemed clear or ambiguous.
    - clarifying_questions: 1-3 questions generated for the HITL pause.
    - clarifying_answers: Answers supplied via Command(resume=...) after interrupt().
    - search_plan: Current SearchPlan (title_variants, location, country_code, date_days).
    - retry_count: Number of search-broadening retries used so far (max 2).
    - postings: Deduplicated list of NormalizedPosting records gathered from tools.
    - raw_fetched_count: Total raw postings returned before deduplication.
    - data_sources: Distinct API sources used (e.g. ['adzuna'] or ['arbeitnow', 'remotive']).
    - assumptions: Running list of explicit assumptions (e.g., vague answers, fallback APIs, FX).
    - batch_analyses: Reducer-backed list of BatchAnalysisResult objects from parallel Send workers.
    - brief: Final structured MarketBrief Pydantic object.
    - brief_markdown: Rendered Markdown version of MarketBrief.
    - error_log: Non-fatal API/LLM warnings recorded during the run.
    """

    raw_query: str
    request: HiringRequest
    require_plan_approval: bool
    is_clear: bool
    clarity_reasoning: str
    clarifying_questions: list[str]
    clarifying_answers: list[str]
    search_plan: SearchPlan
    reviewed_plan: SearchPlan | None
    retry_count: int
    postings: list[NormalizedPosting]
    raw_fetched_count: int
    data_sources: list[str]
    assumptions: list[str]
    batch_analyses: Annotated[list[BatchAnalysisResult], operator.add]
    brief: MarketBrief
    brief_markdown: str
    error_log: list[str]


class BatchWorkerState(TypedDict):
    """Payload sent to each parallel analyze_batch worker via LangGraph's Send API."""

    batch_index: int
    postings: list[NormalizedPosting]
    target_currency: str
    role: str
