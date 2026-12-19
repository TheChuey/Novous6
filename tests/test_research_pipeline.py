"""The Research Squad redesign (app_documentation/RESEARCH_SQUAD_REDESIGN_PLAN.md).

Phase 1: the tools that look inside one page or PDF (page_links, find_in_page, open_pdf, find_in_pdf,
read_pdf_pages) and the members' check tools (check_web_results, check_pdf_results, check_evidence_notes),
with no network: web_tools._fetch_page is replaced by a fake site.
"""
import json
from types import SimpleNamespace

import fitz
import pytest

from novous_steps import interface_novous_steps as novous_steps
from novous_steps.interface_novous_steps import ToolResult
from tools import research_checks as checks
from tools import web_tools

START = "https://www.example.gov/business-guide"
ARTICLE = "https://www.example.gov/guide/write-your-business-plan"
GUIDE_PDF = "https://www.example.gov/files/plan-guide.pdf"
SCAN_PDF = "https://www.example.gov/files/scan.pdf"
BROKEN = "https://www.example.gov/missing"

START_HTML = """<html><head><title>Business guide</title></head><body>
<main><h1>Business guide</h1><p>Plan, launch, manage and grow your business with these guides.</p>
<a href="/guide/write-your-business-plan">Write your business plan</a>
<a href="https://www.example.gov/files/plan-guide.pdf">Business plan guide (PDF)</a>
<a href="/files/data.xlsx">Download the data</a>
<a href="/about">About us</a></main></body></html>"""

ARTICLE_HTML = """<html><head><title>Write your business plan</title></head><body><main>
<h1>Write your business plan</h1>
<p>Your business plan is the foundation of your business. It is a roadmap for how to structure, run, and grow
your new business, and you use it to convince people that working with you is a smart choice.</p>
<p>Consultants who build AI agents for small firms often help owners write the technology section of the plan.
Funding requests should state how much money you need over the next 5 years.</p>
</main></body></html>"""

PAGES = ["AI agent consulting guide for small businesses",
         "Pricing your services: most consultants charge by project or by the hour.",
         "Consulting firms that deploy AI agents must not overstate what AI agents can do for a client."]


def _pdf(texts):
    doc = fitz.open()
    for text in texts:
        page = doc.new_page()
        if text:
            page.insert_text((72, 72), text)
    data = doc.tobytes()
    doc.close()
    return data


@pytest.fixture(autouse=True)
def fake_site(monkeypatch):
    files = {START: ("html", START_HTML), ARTICLE: ("html", ARTICLE_HTML), GUIDE_PDF: ("pdf", _pdf(PAGES)),
             SCAN_PDF: ("pdf", _pdf(["", ""]))}

    def fetch(url, client):
        if url not in files:
            raise ValueError("HTTP 404")
        kind, body = files[url]
        return url, kind, body

    web_tools._doc_cache.clear()
    monkeypatch.setattr(web_tools, "_fetch_page", fetch)
    yield
    web_tools._doc_cache.clear()


def _out(text):
    return json.loads(text)


# --- The look-inside tools -----------------------------------------------------------------------------

def test_page_links_lists_kinds_and_filters_by_words():
    every = _out(web_tools.page_links(START))
    kinds = {link["url"]: link["kind"] for link in every["links"]}
    assert kinds[ARTICLE] == "page" and kinds[GUIDE_PDF] == "pdf"
    assert kinds["https://www.example.gov/files/data.xlsx"] == "download"
    some = _out(web_tools.page_links(START, "business plan"))
    assert [link["url"] for link in some["links"]] == [ARTICLE, GUIDE_PDF]
    assert some["total"] == some["shown"] == 2


def test_page_links_on_a_pdf_or_a_broken_link_reports_an_error():
    assert "open_pdf" in _out(web_tools.page_links(GUIDE_PDF))["error"]
    assert _out(web_tools.page_links(BROKEN))["error"] == "HTTP 404"
    assert "http" in _out(web_tools.page_links("no link here"))["error"]


def test_find_in_page_returns_exact_passages_best_first():
    out = _out(web_tools.find_in_page(ARTICLE, "AI agents, funding"))
    assert out["title"] == "Write your business plan"
    assert out["passages"], out
    text = web_tools._doc_cache[ARTICLE]["text"]
    for passage in out["passages"]:
        assert passage["text"] in text  # exact words of the page, so a quote of them is checkable
    assert "AI agents" in out["passages"][0]["text"] or "funding" in out["passages"][0]["text"].lower()


def test_find_in_page_looks_word_by_word_when_the_phrase_is_missing():
    out = _out(web_tools.find_in_page(ARTICLE, "AI agent consultation business model"))
    assert out["passages"]
    assert set(out["passages"][0]["matched"]) & {"business", "agent"}
    none = _out(web_tools.find_in_page(ARTICLE, "photosynthesis"))
    assert none["passages"] == [] and none["note"]


def test_pdf_tools_open_search_and_read_pages():
    opened = _out(web_tools.open_pdf(GUIDE_PDF))
    assert opened["pages"] == 3 and opened["title"] == PAGES[0]
    found = _out(web_tools.find_in_pdf(GUIDE_PDF, "overstate, AI agents"))
    assert found["found"][0]["page"] == 3
    assert set(found["found"][0]["matched"]) == {"AI agents", "overstate"}
    read = _out(web_tools.read_pdf_pages(GUIDE_PDF, "2-3"))
    assert [item["page"] for item in read["read"]] == [2, 3]
    assert read["read"][1]["text"] == PAGES[2]


def test_pdf_tools_report_scans_web_pages_and_bad_page_numbers():
    assert "no text layer" in _out(web_tools.open_pdf(SCAN_PDF))["error"]
    assert "not a PDF" in _out(web_tools.open_pdf(ARTICLE))["error"]
    assert "1 to 3" in _out(web_tools.read_pdf_pages(GUIDE_PDF, "9"))["error"]


def test_the_new_tools_outputs_match_their_docstrings():
    calls = {"page_links": (START,), "find_in_page": (ARTICLE, "funding"), "open_pdf": (GUIDE_PDF,),
             "find_in_pdf": (GUIDE_PDF, "AI agents"), "read_pdf_pages": (GUIDE_PDF, "1")}
    for name, args in calls.items():
        function = getattr(web_tools, name)
        spec = novous_steps.tool_spec(name, function.__doc__, [])
        assert spec.returns is not None, name
        assert novous_steps.check_output(spec, function(*args)).ok, name
    for function in (checks.check_web_results, checks.check_pdf_results, checks.check_evidence_notes):
        spec = novous_steps.tool_spec(function.__name__, function.__doc__, [])
        assert spec.returns is not None
        assert novous_steps.check_output(spec, function("")).ok, function.__name__


NEW_TOOLS = (web_tools.page_links, web_tools.find_in_page, web_tools.open_pdf, web_tools.find_in_pdf,
             web_tools.read_pdf_pages, checks.check_web_results, checks.check_pdf_results, checks.check_evidence_notes)


def test_novous_reads_every_new_tools_docstring_and_arguments():
    """Novous's docstring tools: the arguments read from the docstring and signature, no invented allowed values,
    and a description of every argument for the agent's '## Available Tools' section."""
    import inspect

    for function in NEW_TOOLS:
        signature = inspect.signature(function)
        params = [(name, info.default is inspect.Parameter.empty) for name, info in signature.parameters.items()]
        spec = novous_steps.tool_spec(function.__name__, inspect.getdoc(function), params)
        assert set(spec.params) == set(signature.parameters), function.__name__
        assert all(not info["choices"] for info in spec.params.values()), function.__name__
        descriptions = getattr(function, "parameter_descriptions", {})
        assert set(descriptions) == set(signature.parameters), function.__name__
        args = {name: "https://www.example.gov/a.pdf" if name == "url" else "3" for name in signature.parameters}
        assert novous_steps.check_input(spec, args, function.__name__).ok, function.__name__


# --- The check tools -----------------------------------------------------------------------------------

AGENT = "discovery-agent"


def _result(tool, content, agent=AGENT):
    return ToolResult(tool, content if isinstance(content, str) else json.dumps(content), "", agent)


def _brief(subtopic="S1.1", urls=(START,), pdfs=(), never_use=("reuters.com",), agent=AGENT):
    return _result(checks.BRIEF_TOOL, {"subtopic": subtopic, "phrase": "AI agent consultation business model",
                                       "reading": "R1", "urls": [{"url": u, "label": "start page"} for u in urls],
                                       "pdfs": [{"url": u, "found_on": START} for u in pdfs],
                                       "never_use": list(never_use)}, agent)


def _web_task():
    return [_brief(),
            _result("page_links", web_tools.page_links(START, "business plan")),
            _result("find_in_page", web_tools.find_in_page(ARTICLE, "AI agents, funding"))]


QUOTE = "Consultants who build AI agents for small firms often help owners write the technology section"
GOOD_WEB = f"""WEB RESULTS S1.1
PAGE W1 {ARTICLE} | Write your business plan | "{QUOTE}"
PDF {GUIDE_PDF} | linked from the business guide page
NOTHING {START} | start page: links only, no text about AI agent consulting"""


def test_check_web_lines_accepts_lines_backed_by_this_tasks_tool_results():
    verdict = checks.check_web_lines(GOOD_WEB, _web_task(), AGENT)
    assert verdict["ok"], verdict["problems"]
    accepted = verdict["accepted"]
    assert accepted["subtopic"] == "S1.1"
    assert accepted["pages"] == [{"id": "W1", "url": ARTICLE, "title": "Write your business plan", "quote": QUOTE}]
    assert accepted["pdfs"][0]["url"] == GUIDE_PDF and accepted["nothing"][0]["url"] == START


def test_check_web_lines_names_each_problem():
    lines = f"""WEB RESULTS S1.2
PAGE W1 https://www.example.gov/never-read | Some page | "five words that were never read"
PAGE W2 {ARTICLE} | A different title | "{QUOTE}"
PAGE W3 {ARTICLE} | Write your business plan | "words that the page does not contain at all"
PDF https://www.example.gov/files/invented.pdf | made up
NOTHING https://www.example.gov/never-opened | nothing there
PAGE W4 https://www.reuters.com/story | Story | "a quote from a never use domain"
a line in no format"""
    problems = " ".join(checks.check_web_lines(lines, _web_task(), AGENT)["problems"])
    assert "This task is about S1.1, not S1.2" in problems
    assert "W1: you did not read https://www.example.gov/never-read" in problems
    assert "W2: the title \"A different title\"" in problems
    assert "The quote for W3 is not in what the tools returned" in problems
    assert "The PDF link https://www.example.gov/files/invented.pdf is not in any tool result" in problems
    assert "You did not open https://www.example.gov/never-opened" in problems
    assert "reuters.com/story is on a Never use domain" in problems
    assert "is not a PAGE, PDF or NOTHING line" in problems
    assert f"The suggested URL {START} is not reported" in problems


def test_check_web_lines_counts_only_this_tasks_tool_results():
    earlier = [_brief(), _result("find_in_page", web_tools.find_in_page(ARTICLE, "AI agents"))]
    later = [_brief(subtopic="S1.2", urls=())]
    lines = f'WEB RESULTS S1.2\nPAGE W1 {ARTICLE} | Write your business plan | "{QUOTE}"'
    verdict = checks.check_web_lines(lines, earlier + later, AGENT)
    assert not verdict["ok"]
    assert "you did not read" in verdict["problems"][0]
    other_agent = [_brief(), _result("find_in_page", web_tools.find_in_page(ARTICLE, "AI agents"), agent="x")]
    assert not checks.check_web_lines(GOOD_WEB, other_agent, AGENT)["ok"]


CANDS = [{"url": ARTICLE, "title": "Write your business plan",
          "passages": ["AI agent consultants help owners write the technology section", "funding comes next"]},
         {"url": START, "title": "Business guide", "passages": ["an overview of starting a small business"]},
         {"url": "https://www.example.gov/broken", "title": "", "passages": [], "error": "404 not found"}]


def _choice_task(candidates=CANDS, subtopic="S1.1"):
    return [_result(checks.BRIEF_TOOL, {"subtopic": subtopic, "phrase": "AI agent consultation business model",
                                        "reading": "R1", "urls": [], "candidates": candidates})]


def test_check_web_lines_accepts_choices_from_the_opened_pages():
    lines = "CHOICES S1.1\nPICK 1 a\nSKIP 2 start page: links only\nSKIP 3 could not be read"
    verdict = checks.check_web_lines(lines, _choice_task(), AGENT)
    assert verdict["ok"], verdict["problems"]
    assert verdict["accepted"]["pages"] == [{"url": ARTICLE, "title": "Write your business plan",
                                             "quote": "AI agent consultants help owners write the technology section",
                                             "id": "W1"}]
    assert [item["url"] for item in verdict["accepted"]["nothing"]] == [START, "https://www.example.gov/broken"]


def test_check_web_lines_names_each_choice_problem():
    lines = "CHOICES S1.1\nPICK 9 a\nPICK 1 z\nPICK 3 a\nSKIP 2"
    problems = " ".join(checks.check_web_lines(lines, _choice_task(), AGENT)["problems"])
    assert "There is no page 9" in problems
    assert "page 1 has no passage z" in problems and "its passages are a, b" in problems
    assert "PICK 3: Novous could not read that page" in problems
    assert "SKIP 2: give a short reason" in problems


def test_choices_must_cover_every_opened_page():
    problems = " ".join(checks.check_web_lines("PICK 1 a", _choice_task(), AGENT)["problems"])
    assert "Choose every page Novous opened: PICK or SKIP page 2, 3" in problems


def _pdf_task(agent="document-processing-agent"):
    return [_brief(urls=(), pdfs=(GUIDE_PDF, SCAN_PDF), agent=agent),
            _result("open_pdf", web_tools.open_pdf(GUIDE_PDF), agent),
            _result("find_in_pdf", web_tools.find_in_pdf(GUIDE_PDF, "AI agents"), agent),
            _result("open_pdf", web_tools.open_pdf(SCAN_PDF), agent)]


PDF_QUOTE = "must not overstate what AI agents can do"
GOOD_PDF = f"""PDF RESULTS S1.1
DOC D1 {GUIDE_PDF} | {PAGES[0]} | p.3 "{PDF_QUOTE}"
NOTHING {SCAN_PDF} | the PDF has no text layer (it may be a scan)"""


def test_check_pdf_lines_accepts_page_quotes_from_the_pdf_tools():
    verdict = checks.check_pdf_lines(GOOD_PDF, _pdf_task(), "document-processing-agent")
    assert verdict["ok"], verdict["problems"]
    assert verdict["accepted"]["docs"][0]["passages"] == [{"page": 3, "quote": PDF_QUOTE}]


def test_check_pdf_lines_names_each_problem():
    lines = f"""PDF RESULTS S1.1
DOC D1 {GUIDE_PDF} | {PAGES[0]} | p.2 "{PDF_QUOTE}" | p.3 "words that are on no page of this pdf"
DOC D2 {ARTICLE} | Write your business plan | p.1 "Your business plan is the foundation" """
    problems = " ".join(checks.check_pdf_lines(lines, _pdf_task(), "document-processing-agent")["problems"])
    assert "you have not read page 2" in problems
    assert "The quote for D1 p.3 is not in what the tools returned" in problems
    assert f"D2: you did not open {ARTICLE} as a PDF" in problems
    assert f"The PDF {SCAN_PDF} is waiting for this task but is not reported" in problems


def test_the_checks_forgive_layout_a_small_model_gets_wrong(monkeypatch):
    # Live run 4: mistral-nemo wrote the header over two lines and PAGE lines without an id, with a literal "\n"
    # in a quote; qwen wrote "DOC <url> | ..." without D1. The evidence was right, so the lines are accepted.
    split = QUOTE.replace(" small firms", "\\nsmall firms")
    lines = f'WEB RESULTS\nS1.1\n- PAGE {ARTICLE} | Write your business plan | "{split}"\nNOTHING {START} | links only'
    verdict = checks.check_web_lines(lines, _web_task(), AGENT)
    assert verdict["ok"], verdict["problems"]
    assert verdict["accepted"]["subtopic"] == "S1.1"
    assert verdict["accepted"]["pages"] == [{"id": "W1", "url": ARTICLE, "title": "Write your business plan",
                                             "quote": QUOTE}]
    # No id on the header: the brief names the subtopic. A given id is kept, and a missing one takes the next free.
    lines = (f'WEB RESULTS\nPAGE W1 {ARTICLE} | Write your business plan | "{QUOTE}"\n'
             f'PAGE {ARTICLE} | Write your business plan | "{QUOTE}"\nNOTHING {START} | links only')
    verdict = checks.check_web_lines(lines, _web_task(), AGENT)
    assert verdict["ok"], verdict["problems"]
    assert [page["id"] for page in verdict["accepted"]["pages"]] == ["W1", "W2"]
    pdf = f'PDF RESULTS S1.1\nDOC {GUIDE_PDF} | {PAGES[0]} | p.3 "{PDF_QUOTE}"\nNOTHING {SCAN_PDF} | no text layer'
    verdict = checks.check_pdf_lines(pdf, _pdf_task(), "document-processing-agent")
    assert verdict["ok"], verdict["problems"]
    assert verdict["accepted"]["docs"][0]["id"] == "D1"
    # Without a brief, the header still needs its id.
    problems = checks.check_web_lines(f"WEB RESULTS\nNOTHING {START} | links only", _web_task()[1:], AGENT)["problems"]
    assert "Write the subtopic id on the first line, for example WEB RESULTS S1.1." in problems


def test_find_in_page_without_terms_gives_the_start_of_the_text():
    # Live run 4: mistral-nemo called find_in_page with the url alone, 16 times in one round; each was an error.
    data = json.loads(web_tools.find_in_page(ARTICLE))
    assert data["terms"] == [] and len(data["passages"]) == 1 and data["passages"][0]["at"] == 0
    assert "Your business plan is the foundation of your business." in data["passages"][0]["text"]
    assert data["note"].startswith("No terms were given")
    # What it returned counts as read, so a PAGE line may quote it.
    task = [_brief(urls=()), _result("find_in_page", json.dumps(data))]
    lines = f'WEB RESULTS S1.1\nPAGE W1 {ARTICLE} | Write your business plan | "Your business plan is the foundation"'
    assert checks.check_web_lines(lines, task, AGENT)["ok"]


def test_the_web_check_wants_a_link_the_searches_found():
    # Live run 4: three NOTHING lines for the suggested start pages were accepted, though the planned searches had
    # found 10 links and none was opened. With no PAGE line, one of the links found must be reported.
    found = "https://www.example.gov/guide/write-your-business-plan"
    search = _result(checks.SEARCH_TOOL, {"results": [{"url": found, "title": "Write your business plan"},
                                                      {"url": GUIDE_PDF, "title": "a PDF is not a page"},
                                                      {"url": "https://www.reuters.com/x", "title": "Never use"}]})
    task = [_brief(), search, _result("page_links", web_tools.page_links(START, "business plan"))]
    assert checks.search_links(task[1:], ["reuters.com"]) == {checks.plain_url(found)}
    verdict = checks.check_web_lines(f"WEB RESULTS S1.1\nNOTHING {START} | links only", task, AGENT)
    assert verdict["problems"] == ["The searches found 1 links for this subtopic, but you reported none of them: "
                                   "open the best ones with find_in_page and add a PAGE or NOTHING line for each."]
    task.append(_result("find_in_page", web_tools.find_in_page(ARTICLE, "AI agents")))
    lines = f'WEB RESULTS S1.1\nPAGE W1 {ARTICLE} | Write your business plan | "{QUOTE}"\nNOTHING {START} | links only'
    assert checks.check_web_lines(lines, task, AGENT)["ok"]
    # A later task for the subtopic runs no searches: the brief's found list counts instead.
    later = [_result(checks.BRIEF_TOOL, {"subtopic": "S1.1", "urls": [], "found": [{"url": found, "title": "x"}]}),
             _result("page_links", web_tools.page_links(START, "business plan"))]
    assert not checks.check_web_lines(f"WEB RESULTS S1.1\nNOTHING {START} | links only", later, AGENT)["ok"]


def _accepted_run():
    """A run in which the Web Researcher's and the PDF Reader's lines for S1.1 were accepted."""
    web = _web_task()
    web.append(_result(checks.WEB_CHECK, json.dumps({"ok": True, **{
        k: v for k, v in checks.check_web_lines(GOOD_WEB, web, AGENT).items() if k in ("accepted",)}})))
    pdf = _pdf_task()
    pdf.append(_result(checks.PDF_CHECK, json.dumps({"ok": True, **{
        k: v for k, v in checks.check_pdf_lines(GOOD_PDF, pdf, "document-processing-agent").items()
        if k in ("accepted",)}}), "document-processing-agent"))
    summary = [_brief(urls=(), agent="analysis-agent")]
    return web + pdf + summary


def test_accepted_sources_are_numbered_in_order_of_acceptance():
    sources = checks.accepted_sources(_accepted_run(), "S1.1")
    assert [(s["id"], s["url"]) for s in sources] == [("W1", ARTICLE), ("D1", GUIDE_PDF)]
    assert checks.accepted_sources(_accepted_run(), "S2.1") == []


def test_check_note_lines_accepts_notes_on_accepted_sources():
    lines = f"""NOTES S1.1
NOTE W1 | Consultants who build AI agents help small firms write the technology part of a business plan | "{QUOTE}"
NOTE D1 p.3 | Consulting firms should not overstate what their AI agents can do | "{PDF_QUOTE}" """
    verdict = checks.check_note_lines(lines, _accepted_run(), "analysis-agent")
    assert verdict["ok"], verdict["problems"]
    notes = verdict["accepted"]["notes"]
    assert [(n["source"], n["url"], n["page"]) for n in notes] == [("W1", ARTICLE, None), ("D1", GUIDE_PDF, 3)]
    assert verdict["accepted"]["reading"] == "R1" and verdict["accepted"]["gap"] == ""


def test_check_note_lines_names_each_problem():
    lines = f"""NOTES S1.1
NOTE W7 | A source that was never accepted | "{QUOTE}"
NOTE W1 p.2 | Plans need funding for 10 years | "{QUOTE}"
NOTE D1 p.3 | A fine summary of the pdf page | "words that are not in this source at all"
GAP nothing useful"""
    problems = " ".join(checks.check_note_lines(lines, _accepted_run(), "analysis-agent")["problems"])
    assert "There is no source W7 for S1.1: the accepted sources are W1, D1" in problems
    assert "W1 is a web page: only PDF sources (D) have pages" in problems
    assert "The quote for NOTE D1 p.3 is not in" in problems
    assert "Write a GAP line only when no source is useful" in problems


def test_check_note_lines_flags_long_numbers_the_source_lacks():
    lines = f'NOTES S1.1\nNOTE W1 | Funding requests cover 2,500 dollars | "{QUOTE}"'
    problems = checks.check_note_lines(lines, _accepted_run(), "analysis-agent")["problems"]
    assert any("The number 500 is not in source W1" in problem for problem in problems)  # novous_steps.new_facts


def test_a_subtopic_with_no_accepted_source_takes_only_a_gap():
    run = _accepted_run() + [_brief(subtopic="S2.1", urls=(), agent="analysis-agent")]
    assert checks.check_note_lines("NOTES S2.1\nGAP 3 pages read, none about consulting", run, "analysis-agent")["ok"]
    verdict = checks.check_note_lines(f'NOTES S2.1\nNOTE W1 | x y z | "{QUOTE}"', run, "analysis-agent")
    assert "the accepted sources are none" in " ".join(verdict["problems"])
    assert not checks.check_note_lines("NOTES S2.1", run, "analysis-agent")["ok"]


def test_check_tools_outside_a_run_return_the_format_and_never_raise():
    for function in (checks.check_web_results, checks.check_pdf_results, checks.check_evidence_notes):
        out = _out(function(""))
        assert out["ok"] is False and out["format"] and out["next"]
    out = _out(checks.check_web_results(json.dumps({"lines": GOOD_WEB})))
    assert out["ok"] is False  # no run, so no tool results: the page was not read


# --- Phase 2: every PDF opened in a squad run is saved in the file manager's folder ----------------------

@pytest.fixture
def pdf_run(monkeypatch, tmp_path):
    """A squad run of the PDF Reader on S1.1, with the file manager pointed at a temporary folder."""
    import datetime as dt
    import uuid

    import orchestration.logic_orchestration as orchestration
    from file_manager.interface_file_manager import file_backend

    trace = f"tr_{uuid.uuid4().hex}"
    agent = "document-processing-agent"
    monkeypatch.setattr(file_backend, "workspace_root", lambda: tmp_path)
    monkeypatch.setattr(web_tools, "_store_found", lambda *args, **kwargs: None)
    orchestration.record_live_tool_result(trace, agent, checks.BRIEF_TOOL, {}, json.dumps(
        {"topic": "AI agent consultation business", "subtopic": "S1.1", "pdfs": [{"url": GUIDE_PDF}]}))
    folder = tmp_path / "research_pdfs" / f"ai-agent-consultation-business_{dt.date.today().isoformat()}"
    yield SimpleNamespace(trace=trace, agent=agent, root=tmp_path, folder=folder,
                          context=lambda run=trace: orchestration.telemetry_bus.agent_context(run, agent))
    orchestration.TOOL_EVIDENCE.pop(trace, None)


def test_a_pdf_opened_in_a_run_is_saved_once_under_its_topic_and_subtopic(pdf_run):
    with pdf_run.context():
        opened = _out(web_tools.open_pdf(GUIDE_PDF))
        found = _out(web_tools.find_in_pdf(GUIDE_PDF, "pricing"))
    name = "S1.1_ai-agent-consulting-guide-for-small-businesses.pdf"
    assert opened["saved_to"] == f"research_pdfs/{pdf_run.folder.name}/{name}"
    assert found["saved_to"] == opened["saved_to"]  # the same PDF in the same run: saved once
    assert [path.name for path in pdf_run.folder.iterdir()] == [name]
    assert (pdf_run.folder / name).read_bytes()[:5] == b"%PDF-"


def test_a_saved_pdf_is_never_overwritten(pdf_run):
    import orchestration.logic_orchestration as orchestration

    with pdf_run.context():
        first = _out(web_tools.open_pdf(GUIDE_PDF))["saved_to"]
    other = pdf_run.trace + "b"  # another run opens the same PDF: a new file beside the first
    orchestration.record_live_tool_result(other, pdf_run.agent, checks.BRIEF_TOOL, {}, json.dumps(
        {"topic": "AI agent consultation business", "subtopic": "S1.1"}))
    try:
        with pdf_run.context(other):
            second = _out(web_tools.open_pdf(GUIDE_PDF))["saved_to"]
    finally:
        orchestration.TOOL_EVIDENCE.pop(other, None)
    assert second == first.removesuffix(".pdf") + "-2.pdf"
    assert len(list(pdf_run.folder.iterdir())) == 2


def test_a_pdf_that_cannot_be_saved_is_still_read(pdf_run, monkeypatch):
    from file_manager.interface_file_manager import file_backend

    def refuse(path, data):
        raise PermissionError("the folder is read-only")
    monkeypatch.setattr(file_backend, "write_bytes", refuse)
    with pdf_run.context():
        out = _out(web_tools.open_pdf(GUIDE_PDF))
    assert out["save_error"] == "the folder is read-only" and "saved_to" not in out
    assert out["pages"] == 3 and out["first_page"].startswith("AI agent consulting guide")


def test_a_pdf_opened_outside_a_squad_run_is_not_saved(pdf_run):
    out = _out(web_tools.open_pdf(GUIDE_PDF))
    assert "saved_to" not in out and "save_error" not in out
    assert not (pdf_run.root / "research_pdfs").exists()


def test_a_pdf_quote_matches_across_a_broken_line_and_an_unreadable_character():
    # Live run 3: the FTC PDF's text has "AI- enabled" (a line break after the hyphen) and "Administration\ufffds";
    # the PDF Reader quoted "AI-enabled" and was refused four times until its task timed out.
    source = ("the FTC will develop and deploy additional AI- enabled systems with the General Services "
              "Administration\ufffds AI Center of Excellence and new deploy- ment rules")
    assert checks._quote_problem('"develop and deploy additional AI-enabled systems"', source, "D1 p.1") == ""
    assert checks._quote_problem('"General Services Administration\'s AI Center of Excellence"', source, "D1 p.1") == ""
    assert checks._quote_problem('"Center of Excellence and new deployment rules"', source, "D1 p.1") == ""
    assert checks._quote_problem('"Center of Excellence and new deploy- ment rules"', source, "D1 p.1") == ""
    # The same text as JSON with escaped characters, as a stored tool result may hold it.
    assert checks._quote_problem('"Administration\'s AI Center of Excellence"', json.dumps(source), "D1 p.1") == ""
    refused = checks._quote_problem('"the FTC will build its own AI models"', source, "D1 p.1")
    assert refused.startswith("The quote for D1 p.1 is not in what the tools returned for that link")
