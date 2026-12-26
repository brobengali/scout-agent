import json
from unittest.mock import patch

import requests

from talent_scout.schemas import HiringRequest, NormalizedPosting, SearchPlan
from talent_scout.tools.exa_jobs import research

plan = SearchPlan(title_variants=["Data Analyst"], location="London", country_code="gb")
req = HiringRequest(role="Data Analyst", location="London", work_mode="remote")
board = NormalizedPosting(id="1", title=req.role, location=req.location, company="Acme",
                          url="https://board.example/role")


def test_no_key_or_no_review(monkeypatch):
    monkeypatch.delenv("EXA_API_KEY", raising=False)
    assert research(plan, req, [], "abc") == ([], "")
    monkeypatch.setenv("EXA_API_KEY", "unused")
    assert research(None, req, [], "abc") == ([], "")


def test_provider_failure(monkeypatch):
    monkeypatch.setenv("EXA_API_KEY", "private")
    with patch("requests.post", side_effect=RuntimeError("private")):
        pages, note = research(plan, req, [], "abc")
    assert not pages and "unavailable" in note and "private" not in note


def test_real_sdk_with_mock_http(monkeypatch):
    monkeypatch.setenv("EXA_API_KEY", "dummy-key")
    urls = [f"https://jobs.example/{i}" for i in range(5)]
    def response(data):
        r = requests.Response()
        r.status_code = 200
        r._content = json.dumps({"requestId": "mock", **data}).encode()
        return r

    rows = [{"id": u, "url": u, "title": req.role} for u in urls]
    statuses = [{"id": u, "status": "error" if i == 2 else "success",
                 "source": "cached" if i == 1 else "crawled"} for i, u in enumerate(urls)]
    texts = ["London", "London", "London", "Applications closed", "Acme remote London"]
    fetched = [dict(row, text=text) for row, text in zip(rows, texts)]
    with patch("requests.post", side_effect=[
        response({"results": rows + [rows[0], {"url": "javascript:bad", "title": "bad"}]}),
        response({"statuses": statuses, "results": fetched}),
        response({"results": [{"url": "https://acme.example/about",
                               "highlights": ["Acme builds data tools."]}]}),
    ]) as send:
        pages, note = research(plan, req, [board], "example-user")
    assert [p.url for p in pages] == [urls[4], urls[0]], note
    assert pages[0].related_url == board.url and pages[1].related_url is None
    assert pages[0].company_context == "Acme builds data tools."
    search, fetch, company = [json.loads(c.kwargs["data"]) for c in send.call_args_list]
    assert search["objective"] and search["contents"]["highlights"]
    assert search["userLocation"] == "GB" and "example-user" not in str(search)
    assert fetch["maxAgeHours"] == 0 and fetch["urls"] == urls
