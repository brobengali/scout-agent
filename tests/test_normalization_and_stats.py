"""Tests for salary normalization, deduplication, skill canonicalization, and >200 batching."""

from __future__ import annotations

from talent_scout.config import DEFAULT_BATCH_SIZE, confidence_for_count
from talent_scout.graph import route_batches
from talent_scout.nodes import _compute_batch_deterministic_stats, canonicalize_skill
from talent_scout.schemas import HiringRequest, NormalizedPosting
from talent_scout.tools.jobs_api import deduplicate_postings, normalize_salary_to_annual


def test_normalize_salary_hourly_monthly_annual():
    hourly_annual, period_h = normalize_salary_to_annual(50, 60, "hourly", "USD", "USD")
    assert period_h == "hourly"
    assert hourly_annual == 55.0 * 2080

    monthly_annual, period_m = normalize_salary_to_annual(8000, None, "unknown", "USD", "USD")
    assert period_m == "monthly"
    assert monthly_annual == 8000.0 * 12

    annual_val, period_a = normalize_salary_to_annual(120000, 140000, "annual", "USD", "USD")
    assert period_a == "annual"
    assert annual_val == 130000.0


def test_deduplicate_postings():
    p1 = NormalizedPosting(id="1", title="Data Analyst", company="Acme Corp", location="Bangalore")
    p2 = NormalizedPosting(id="1", title="Data Analyst", company="Acme Corp", location="Bangalore")
    p3 = NormalizedPosting(id="2", title="  Data   Analyst ", company="acme corp", location="bangalore")
    p4 = NormalizedPosting(id="3", title="Senior Data Analyst", company="Acme Corp", location="Bangalore")

    deduped = deduplicate_postings([p1, p2, p3, p4])
    assert len(deduped) == 2
    assert [p.id for p in deduped] == ["1", "3"]


def test_canonicalize_skill_merges_variants():
    assert canonicalize_skill("Postgres") == "PostgreSQL"
    assert canonicalize_skill("postgresql") == "PostgreSQL"
    assert canonicalize_skill("k8s") == "Kubernetes"
    assert canonicalize_skill("Amazon Web Services") == "AWS"


def test_confidence_thresholds():
    assert confidence_for_count(20) == "High"
    assert confidence_for_count(15) == "High"
    assert confidence_for_count(10) == "Medium"
    assert confidence_for_count(5) == "Medium"
    assert confidence_for_count(4) == "Low"
    assert confidence_for_count(0) == "Low"


def test_route_batches_splits_over_200_postings():
    postings = [
        NormalizedPosting(id=str(i), title=f"Engineer {i}", company="Co", location="Austin")
        for i in range(210)
    ]
    state = {
        "request": HiringRequest(role="Engineer", location="Austin", currency="USD"),
        "postings": postings,
    }
    sends = route_batches(state)
    expected_batches = (210 + DEFAULT_BATCH_SIZE - 1) // DEFAULT_BATCH_SIZE
    assert len(sends) == expected_batches
    assert sum(len(s.arg["postings"]) for s in sends) == 210


def test_predicted_salaries_excluded_from_disclosed_stats():
    postings = [
        NormalizedPosting(
            id="1",
            title="Data Analyst",
            company="Disclosed Co",
            location="Austin",
            salary_is_predicted=False,
            annual_salary_target=100000.0,
        ),
        NormalizedPosting(
            id="2",
            title="Data Analyst",
            company="Predicted Co",
            location="Austin",
            salary_is_predicted=True,
            annual_salary_target=150000.0,
        ),
    ]
    _, _, _, salaries, disclosed_count = _compute_batch_deterministic_stats(postings)
    assert disclosed_count == 1
    assert salaries == [100000.0]
