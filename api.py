"""FastAPI SSE backend for the Talent Market Scout Next.js frontend."""

from __future__ import annotations

import json
import os
import sys
import uuid
from pathlib import Path
from typing import Any, Generator

_SRC_DIR = Path(__file__).resolve().parent / "src"
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from langgraph.checkpoint.memory import MemorySaver
from langgraph.store.memory import InMemoryStore
from langgraph.types import Command
from pydantic import BaseModel, Field

from talent_scout.graph import create_scout_app
from talent_scout.guardrails import GuardrailViolation, redact_secrets, validate_user_id

NODE_LABELS: dict[str, str] = {
    "intake": "Parsing hiring request & loading Store preferences",
    "assess_clarity": "Evaluating role & location specificity",
    "clarify_hitl": "Applying your clarifications",
    "plan_search": "Drafting search plan",
    "review_plan_hitl": "Applying search plan review",
    "fetch_postings": "Calling Jobs API tool & deduplicating postings",
    "broaden_search": "Broadening search parameters (retry)",
    "prepare_batches": "Preparing parallel Send analysis batches",
    "analyze_batch": "Analysing posting batch",
    "synthesize_brief": "Computing compensation stats & synthesizing MarketBrief",
}

app = FastAPI(title="Talent Market Scout API", version="0.1.0")

cors_origins = [
    o.strip()
    for o in os.getenv(
        "CORS_ORIGINS",
        "http://localhost:3000,http://127.0.0.1:3000,http://localhost:3001,http://127.0.0.1:3001",
    ).split(",")
    if o.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

checkpointer = MemorySaver()
store = InMemoryStore()
scout_graph = create_scout_app(checkpointer=checkpointer, store=store)


class StartScoutRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=500)
    thread_id: str | None = None
    user_id: str = "default_user"
    require_plan_approval: bool = False


class ResumeScoutRequest(BaseModel):
    thread_id: str = Field(..., min_length=1, max_length=100)
    user_id: str = "default_user"
    resume_payload: dict[str, Any]


def _sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, default=str)}\n\n"


def _stream_graph(payload: Any, thread_id: str, user_id: str) -> Generator[str, None, None]:
    config = {"configurable": {"thread_id": thread_id, "user_id": user_id}}
    try:
        interrupt_val = None
        for chunk in scout_graph.stream(payload, config=config, stream_mode="updates"):
            if "__interrupt__" in chunk and chunk["__interrupt__"]:
                interrupt_val = chunk["__interrupt__"][0].value
                yield _sse("interrupt", {"thread_id": thread_id, "interrupt": interrupt_val})
                return
            for node_name in chunk:
                yield _sse(
                    "step",
                    {
                        "node": node_name,
                        "label": NODE_LABELS.get(node_name, f"Running {node_name}"),
                    },
                )

        snapshot = scout_graph.get_state(config)
        vals = dict(snapshot.values or {})
        brief = vals.get("brief")
        postings = vals.get("postings") or []
        if brief is not None:
            yield _sse(
                "brief",
                {
                    "thread_id": thread_id,
                    "brief": brief.model_dump(),
                    "brief_markdown": vals.get("brief_markdown", ""),
                    "postings": [p.model_dump() for p in postings],
                },
            )
    except GuardrailViolation as exc:
        yield _sse("error", {"message": str(exc)})
    except Exception as exc:
        yield _sse("error", {"message": f"Agent error: {redact_secrets(str(exc))}"})


@app.get("/")
def root() -> dict[str, str]:
    return {
        "service": "Talent Market Scout API",
        "status": "ok",
        "frontend_url": "http://localhost:3001",
        "docs": "/docs",
    }


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/preferences/{user_id}")
def get_preferences(user_id: str) -> dict[str, Any]:
    uid = validate_user_id(user_id)
    item = store.get(("preferences", uid), "profile")
    return {"user_id": uid, "preferences": item.value if item else {}}


@app.post("/api/scout/stream")
def start_scout(req: StartScoutRequest) -> StreamingResponse:
    uid = validate_user_id(req.user_id)
    tid = req.thread_id or f"web-{uuid.uuid4().hex[:8]}"
    payload = {
        "raw_query": req.query,
        "require_plan_approval": req.require_plan_approval,
    }
    return StreamingResponse(
        _stream_graph(payload, tid, uid),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.post("/api/scout/resume")
def resume_scout(req: ResumeScoutRequest) -> StreamingResponse:
    uid = validate_user_id(req.user_id)
    if not req.thread_id:
        raise HTTPException(status_code=400, detail="thread_id is required")
    return StreamingResponse(
        _stream_graph(Command(resume=req.resume_payload), req.thread_id, uid),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
