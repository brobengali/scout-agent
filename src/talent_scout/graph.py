"""Explicit LangGraph StateGraph definition with conditional routing, HITL interrupt, and Send fan-out."""

from __future__ import annotations

from typing import Literal

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.store.base import BaseStore
from langgraph.store.memory import InMemoryStore
from langgraph.types import Send

from talent_scout.config import DEFAULT_BATCH_SIZE, DEFAULT_MAX_RETRIES, DEFAULT_MIN_POSTINGS
from talent_scout.nodes import (
    analyze_batch_node,
    assess_clarity_node,
    broaden_search_node,
    clarify_hitl_node,
    fetch_postings_node,
    intake_node,
    plan_search_node,
    prepare_batches_node,
    review_plan_hitl_node,
    synthesize_brief_node,
)
from talent_scout.state import ScoutState


def route_clarity(state: ScoutState) -> Literal["clarify_hitl", "plan_search"]:
    """Routing decision 1: Pause for HITL clarification if ambiguous, else proceed to planning."""
    return "plan_search" if state.get("is_clear", False) else "clarify_hitl"


def route_after_plan(state: ScoutState) -> Literal["review_plan_hitl", "fetch_postings"]:
    """Optional second HITL gate: pause for SearchPlan approval only when require_plan_approval=True."""
    return "review_plan_hitl" if state.get("require_plan_approval", False) else "fetch_postings"


def route_postings(state: ScoutState) -> Literal["broaden_search", "prepare_batches"]:
    """Routing decision 2: Broaden & retry (max 2) if too few postings, else proceed to analysis."""
    postings = state.get("postings") or []
    retries = state.get("retry_count", 0)
    if len(postings) < DEFAULT_MIN_POSTINGS and retries < DEFAULT_MAX_RETRIES:
        return "broaden_search"
    return "prepare_batches"


def route_batches(state: ScoutState) -> list[Send] | Literal["synthesize_brief"]:
    """Fan out postings into parallel batches via LangGraph Send API (handles >200 postings safely)."""
    postings = state.get("postings") or []
    if not postings:
        return "synthesize_brief"

    req = state["request"]
    batch_size = max(1, DEFAULT_BATCH_SIZE)
    sends: list[Send] = []
    for idx, start in enumerate(range(0, len(postings), batch_size)):
        chunk = postings[start : start + batch_size]
        sends.append(
            Send(
                "analyze_batch",
                {
                    "batch_index": idx,
                    "postings": chunk,
                    "target_currency": req.currency,
                    "role": req.role,
                },
            )
        )
    return sends


def build_graph() -> StateGraph:
    """Construct the uncompiled Talent Market Scout StateGraph."""
    builder = StateGraph(ScoutState)

    # Register nodes
    builder.add_node("intake", intake_node)
    builder.add_node("assess_clarity", assess_clarity_node)
    builder.add_node("clarify_hitl", clarify_hitl_node)
    builder.add_node("plan_search", plan_search_node)
    builder.add_node("review_plan_hitl", review_plan_hitl_node)
    builder.add_node("fetch_postings", fetch_postings_node)
    builder.add_node("broaden_search", broaden_search_node)
    builder.add_node("prepare_batches", prepare_batches_node)
    builder.add_node("analyze_batch", analyze_batch_node)
    builder.add_node("synthesize_brief", synthesize_brief_node)

    # Wire edges
    builder.add_edge(START, "intake")
    builder.add_edge("intake", "assess_clarity")
    builder.add_conditional_edges(
        "assess_clarity",
        route_clarity,
        {
            "clarify_hitl": "clarify_hitl",
            "plan_search": "plan_search",
        },
    )
    builder.add_edge("clarify_hitl", "plan_search")
    builder.add_conditional_edges(
        "plan_search",
        route_after_plan,
        {
            "review_plan_hitl": "review_plan_hitl",
            "fetch_postings": "fetch_postings",
        },
    )
    builder.add_edge("review_plan_hitl", "fetch_postings")
    builder.add_conditional_edges(
        "fetch_postings",
        route_postings,
        {
            "broaden_search": "broaden_search",
            "prepare_batches": "prepare_batches",
        },
    )
    builder.add_edge("broaden_search", "fetch_postings")
    builder.add_conditional_edges(
        "prepare_batches",
        route_batches,
        ["analyze_batch", "synthesize_brief"],
    )
    builder.add_edge("analyze_batch", "synthesize_brief")
    builder.add_edge("synthesize_brief", END)

    return builder


def create_scout_app(
    checkpointer: MemorySaver | None = None,
    store: BaseStore | None = None,
):
    """Compile the StateGraph with a checkpointer (MemorySaver) and long-term Store (InMemoryStore)."""
    cp = checkpointer or MemorySaver()
    st = store or InMemoryStore()
    return build_graph().compile(checkpointer=cp, store=st)
