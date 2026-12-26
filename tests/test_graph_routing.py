"""Integration tests for LangGraph routing, HITL interrupt/resume, and retry caps."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from langgraph.store.memory import InMemoryStore
from langgraph.types import Command

from talent_scout.graph import create_scout_app
from talent_scout.schemas import (
    BatchAnalysisResult,
    BriefSynthesisLLM,
    ClarificationAssessment,
    HiringOutlook,
    HiringRequest,
    Insight,
    Recommendations,
    SearchPlan,
)


def _fake_postings_payload(count: int = 18) -> dict:
    return {
        "postings": [
            {
                "id": f"adzuna:{i}",
                "title": "Data Analyst" if i % 2 == 0 else "Business Data Analyst",
                "company": f"Company {i}",
                "location": "Bangalore",
                "created_at": "2026-12-08T10:00:00Z",
                "salary_min": 1000000 + i * 20000,
                "salary_max": 1400000 + i * 20000,
                "salary_currency": "INR",
                "salary_period": "annual",
                "annual_salary_target": 1200000.0 + i * 20000,
                "description_snippet": "Looking for SQL, Python, PostgreSQL, and Power BI.",
                "url": f"https://example.com/job/{i}",
                "source": "adzuna",
            }
            for i in range(count)
        ],
        "raw_count": count,
        "deduped_count": count,
        "sources_used": ["adzuna"],
        "errors": [],
        "assumptions": [],
    }


def _mock_structured(schema, messages, **kwargs):
    name = schema.__name__
    if name == "HiringRequest":
        text = messages[-1].content
        if "Texas" in text and "Austin" not in text:
            return HiringRequest(role="Engineer", location="Texas", currency="USD", raw_input=text)
        if "Austin" in text:
            return HiringRequest(role="Software Engineer", location="Austin, TX", currency="USD", raw_input=text)
        return HiringRequest(role="Data Analyst", location="Bangalore", currency="INR", raw_input=text)

    if name == "ClarificationAssessment":
        text = messages[-1].content
        if "Role: Engineer" in text and "Location: Texas" in text:
            return ClarificationAssessment(
                is_clear=False,
                reasoning="Both 'Engineer' and 'Texas' are too broad.",
                questions=[
                    "What engineering discipline (e.g., Software, Civil, Mechanical)?",
                    "Which city in Texas, or statewide?",
                ],
            )
        return ClarificationAssessment(
            is_clear=True,
            reasoning="Role and city are specific.",
            questions=[],
        )

    if name == "SearchPlan":
        return SearchPlan(
            title_variants=["Data Analyst", "BI Analyst"],
            location="Bangalore",
            country_code="in",
            date_days=30,
            target_postings=40,
        )

    if name == "BatchAnalysisResult":
        return BatchAnalysisResult(
            batch_index=0,
            posting_count=18,
            skill_counts={"SQL": 16, "Python": 14, "Postgres": 10, "Power BI": 9},
        )

    if name == "BriefSynthesisLLM":
        return BriefSynthesisLLM(
            summary="Strong demand for Data Analysts in Bangalore with SQL and Python leading requirements.",
            insights=[
                Insight(
                    dimension="Demand",
                    claim="18 active postings across multiple employers.",
                    confidence="High",
                    evidence_count=18,
                    rationale=">= 15 postings",
                ),
                Insight(
                    dimension="Compensation",
                    claim="Pay disclosure is high in this sample.",
                    confidence="High",
                    evidence_count=18,
                    rationale=">= 15 postings",
                ),
                Insight(
                    dimension="Skills",
                    claim="SQL is the most requested skill.",
                    confidence="High",
                    evidence_count=16,
                    rationale=">= 15 postings",
                ),
            ],
            recommendations=Recommendations(
                suggested_title="Data Analyst",
                salary_band="INR 1,280,000 - 1,460,000",
                top_skills_to_lead=["SQL", "Python", "PostgreSQL"],
                job_description_notes="Highlight SQL and BI dashboarding upfront.",
            ),
            hiring_outlook=HiringOutlook(
                rating="Competitive",
                reason="Steady employer demand requires clear pay bands and SQL/Python emphasis.",
            ),
        )
    raise AssertionError(f"Unexpected schema {name}")


def test_clear_request_skips_hitl():
    fake_llm = MagicMock()
    fake_ai_msg = MagicMock()
    fake_ai_msg.tool_calls = [
        {"id": "1", "name": "fetch_job_postings", "args": {"query": "Data Analyst", "location": "Bangalore"}}
    ]
    fake_llm.bind_tools.return_value.invoke.return_value = fake_ai_msg

    fake_tool = MagicMock()
    fake_tool.invoke.return_value = _fake_postings_payload(18)

    with (
        patch("talent_scout.nodes.invoke_structured_with_fallback", side_effect=_mock_structured),
        patch("talent_scout.nodes.get_llm", return_value=fake_llm),
        patch("talent_scout.nodes.fetch_job_postings", fake_tool),
    ):
        app = create_scout_app()
        cfg = {"configurable": {"thread_id": "test-clear"}}
        result = app.invoke({"raw_query": "Data Analyst, Bangalore"}, config=cfg)

    assert "__interrupt__" not in result
    brief = result["brief"]
    assert brief.demand.total_relevant_postings == 18
    assert brief.run_notes.questions_asked == []
    assert brief.top_skills[0].posting_count == 18
    assert any(s.skill == "SQL" and s.posting_count == 18 for s in brief.top_skills)
    assert any(s.skill == "PostgreSQL" for s in brief.top_skills)


def test_ambiguous_request_pauses_and_resumes():
    fake_llm = MagicMock()
    fake_ai_msg = MagicMock()
    fake_ai_msg.tool_calls = [
        {"id": "1", "name": "fetch_job_postings", "args": {"query": "Software Engineer", "location": "Austin, TX"}}
    ]
    fake_llm.bind_tools.return_value.invoke.return_value = fake_ai_msg

    fake_tool = MagicMock()
    fake_tool.invoke.return_value = _fake_postings_payload(18)

    with (
        patch("talent_scout.nodes.invoke_structured_with_fallback", side_effect=_mock_structured),
        patch("talent_scout.nodes.get_llm", return_value=fake_llm),
        patch("talent_scout.nodes.fetch_job_postings", fake_tool),
    ):
        app = create_scout_app()
        cfg = {"configurable": {"thread_id": "test-ambiguous"}}

        paused = app.invoke({"raw_query": "Engineer, Texas"}, config=cfg)
        assert "__interrupt__" in paused
        questions = paused["__interrupt__"][0].value["questions"]
        assert len(questions) == 2

        resumed = app.invoke(
            Command(resume={"answers": ["Software Engineer", "Austin, TX"]}),
            config=cfg,
        )

    assert "__interrupt__" not in resumed
    brief = resumed["brief"]
    assert brief.role == "Software Engineer"
    assert brief.location == "Austin, TX"
    assert len(brief.run_notes.questions_asked) == 2
    assert brief.run_notes.answers_given == ["Software Engineer", "Austin, TX"]


def test_retry_loop_caps_at_two_and_continues():
    fake_llm = MagicMock()
    fake_ai_msg = MagicMock()
    fake_ai_msg.tool_calls = [
        {"id": "1", "name": "fetch_job_postings", "args": {"query": "Niche Role", "location": "Small Town"}}
    ]
    fake_llm.bind_tools.return_value.invoke.return_value = fake_ai_msg

    # Always return only 3 postings (< 15 threshold) so retries trigger and cap at 2
    fake_tool_low = MagicMock()
    fake_tool_low.invoke.return_value = _fake_postings_payload(3)

    with (
        patch("talent_scout.nodes.invoke_structured_with_fallback", side_effect=_mock_structured),
        patch("talent_scout.nodes.get_llm", return_value=fake_llm),
        patch("talent_scout.nodes.fetch_job_postings", fake_tool_low),
    ):
        app = create_scout_app()
        cfg = {"configurable": {"thread_id": "test-retry-cap"}}
        result = app.invoke({"raw_query": "Data Analyst, Bangalore"}, config=cfg)

    brief = result["brief"]
    assert brief.run_notes.retries_used == 2
    assert brief.demand.total_relevant_postings == 3
    assert any("small sample" in a.lower() for a in brief.run_notes.assumptions)


def test_plan_edit_and_langgraph_store_memory():
    fake_llm = MagicMock()
    fake_ai_msg = MagicMock()
    fake_ai_msg.tool_calls = [
        {"id": "1", "name": "fetch_job_postings", "args": {"query": "Analytics Engineer", "location": "London"}}
    ]
    fake_llm.bind_tools.return_value.invoke.return_value = fake_ai_msg

    fake_tool = MagicMock()
    fake_tool.invoke.return_value = _fake_postings_payload(18)
    shared_store = InMemoryStore()

    with (
        patch("talent_scout.nodes.invoke_structured_with_fallback", side_effect=_mock_structured),
        patch("talent_scout.nodes.get_llm", return_value=fake_llm),
        patch("talent_scout.nodes.fetch_job_postings", fake_tool),
    ):
        app = create_scout_app(store=shared_store)
        cfg1 = {"configurable": {"thread_id": "thread-1", "user_id": "recruiter_1"}}

        # Run 1: Explicit GBP currency + opt-in edit search plan at second pause
        req1 = HiringRequest(role="Data Analyst", location="London", currency="GBP", work_mode="remote")
        paused = app.invoke(
            {"request": req1, "raw_query": "Data Analyst, London", "require_plan_approval": True},
            config=cfg1,
        )
        assert paused["__interrupt__"][0].value["type"] == "plan_approval"

        with patch("talent_scout.nodes.research", return_value=([], "Exa test")) as lookup:
            res1 = app.invoke(
                Command(resume={"approved": False, "title_variants": "Analytics Engineer, BI Analyst", "date_days": 45}),
                config=cfg1,
            )
        lookup.assert_called_once()
        assert lookup.call_args.args[0] == res1["reviewed_plan"]
        assert res1["reviewed_plan"].title_variants == ["Analytics Engineer", "BI Analyst"]
        assert any("customized search plan" in a.lower() for a in res1["brief"].run_notes.assumptions)

        # Verify Store saved GBP preference for recruiter_1
        saved = shared_store.get(("preferences", "recruiter_1"), "profile")
        assert saved is not None
        assert saved.value["currency"] == "GBP"
        assert saved.value["work_mode"] == "remote"

        # Run 2 on a brand-new thread_id with empty currency: should load GBP from Store
        cfg2 = {"configurable": {"thread_id": "thread-2", "user_id": "recruiter_1"}}
        req2 = HiringRequest(role="Data Analyst", location="Manchester", currency="")
        res2 = app.invoke({"request": req2, "raw_query": "Data Analyst, Manchester"}, config=cfg2)
        assert res2["brief"].currency == "GBP"
