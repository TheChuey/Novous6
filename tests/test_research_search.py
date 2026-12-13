import json

from novous_steps import interface_novous_steps as novous_steps
from tools import web_tools


def test_search_output_contract_accepts_preexisting_recorded_results():
    spec = novous_steps.tool_spec("internet_Search_URL_finder", web_tools.internet_Search_URL_finder.__doc__, [])
    assert spec.returns is not None
    output = json.dumps({"phrase": "topic", "search": "general",
                         "results": [{"title": "Source", "url": "https://example.org", "source": "example.org"}]})
    assert novous_steps.check_output(spec, output).ok


def test_search_identifies_web_results(monkeypatch):
    monkeypatch.setattr(web_tools, "_ddgs", lambda: object())
    monkeypatch.setattr(web_tools, "_search", lambda *args: [{"title": "Source", "href": "https://example.org/a"}])
    out = json.loads(web_tools.internet_Search_URL_finder("topic", "general"))
    assert out["result_source"] == "web"
    assert out["primary_search"] == {"status": "results", "errors": [], "budget_exhausted": False}
    assert out["results"][0]["url"] == "https://example.org/a"


def test_search_distinguishes_empty_search_from_failure_with_wikipedia_fallback(monkeypatch):
    monkeypatch.setattr(web_tools, "_ddgs", lambda: object())
    monkeypatch.setattr(web_tools, "_wikipedia_urls",
                        lambda *args: [{"title": "Source", "url": "https://en.wikipedia.org/wiki/Source"}])
    monkeypatch.setattr(web_tools, "_search", lambda *args: [])
    empty = json.loads(web_tools.internet_Search_URL_finder("topic", "general"))
    assert empty["primary_search"]["status"] == "no_results"
    assert empty["result_source"] == "wikipedia"
    assert not empty["primary_search"]["errors"]

    def fail(*args):
        raise RuntimeError("search unavailable")

    monkeypatch.setattr(web_tools, "_search", fail)
    failed = json.loads(web_tools.internet_Search_URL_finder("topic", "general"))
    assert failed["primary_search"]["status"] == "error"
    assert "search unavailable" in failed["primary_search"]["errors"][0]
    assert failed["result_source"] == "wikipedia"
    assert "error" not in failed


def test_search_reports_partial_failure_and_fallback_failure(monkeypatch):
    monkeypatch.setattr(web_tools, "_ddgs", lambda: object())
    calls = iter([[], RuntimeError("engine failed")])

    def search(*args):
        result = next(calls, [])
        if isinstance(result, Exception):
            raise result
        return result

    def fallback(*args):
        raise RuntimeError("fallback failed")

    monkeypatch.setattr(web_tools, "_search", search)
    monkeypatch.setattr(web_tools, "_wikipedia_urls", fallback)
    out = json.loads(web_tools.internet_Search_URL_finder("topic", "reference"))
    assert out["primary_search"]["status"] == "incomplete"
    assert "engine failed" in out["primary_search"]["errors"][0]
    assert "fallback failed" in out["fallback_error"]
    assert out["result_source"] == "none"


def test_search_reports_expired_budget(monkeypatch):
    monkeypatch.setattr(web_tools, "SEARCH_BUDGET_S", -1)
    monkeypatch.setattr(web_tools, "_ddgs", lambda: object())
    monkeypatch.setattr(web_tools, "_wikipedia_urls", lambda *args: [])
    out = json.loads(web_tools.internet_Search_URL_finder("topic", "general"))
    assert out["primary_search"]["status"] == "incomplete"
    assert out["primary_search"]["budget_exhausted"]
    assert out["result_source"] == "none"


def test_search_does_not_hide_backend_error_behind_no_results(monkeypatch):
    class Engine:
        def text(self, query, max_results, backend):
            if backend == "auto":
                raise RuntimeError("connection failed")
            raise RuntimeError("no results found")

    monkeypatch.setattr(web_tools, "_ddgs", Engine)
    monkeypatch.setattr(web_tools, "_wikipedia_urls", lambda *args: [])
    out = json.loads(web_tools.internet_Search_URL_finder("topic", "general"))
    assert out["primary_search"]["status"] == "error"
    assert "connection failed" in out["primary_search"]["errors"][0]


def test_relative_redirect_links_are_not_results(monkeypatch):
    """Seen live (2026-12-10): an engine "auto" picked returned "/go/v1/..." links, which scrape_urls cannot read."""
    calls = []

    class Engine:
        def text(self, query, max_results, backend):
            calls.append(backend)
            if backend == "auto":
                return [{"title": "AI for small business", "href": "/go/v1/AXc4kyQ_BKDa"}]
            return [{"title": "AI for small business", "href": "https://www.sba.gov/business-guide/ai"}]

    monkeypatch.setattr(web_tools, "_ddgs", Engine)
    out = json.loads(web_tools.internet_Search_URL_finder("AI agent consultation site:sba.gov", "general"))
    assert calls == ["auto", "bing"]
    assert [item["url"] for item in out["results"]] == ["https://www.sba.gov/business-guide/ai"]
