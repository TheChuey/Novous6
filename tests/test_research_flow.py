"""The Research Squad redesign, phase 2 (app_documentation/RESEARCH_SQUAD_REDESIGN_PLAN.md): the flow in code.

Novous runs a subtopic's planned calls before the Web Researcher's first turn, queues the PDFs it finds (capped
per subtopic), shows the Lead a PLAN REVIEW and one progress row per subtopic, counts a member's task only when
its check tool accepted its lines, researches a plain request as subtopic S0, and at the finish assembles the
RESEARCH REPORT from the Lead's abstract, the Report Writer's sections and the accepted notes. No network and no
model: the tools, the Lead's abstract and the Report Writer are fakes.
"""
import json
from pathlib import Path
import uuid
from types import SimpleNamespace

import pytest
import yaml
from pydantic import ValidationError

import orchestration.logic_orchestration as orchestration
from novous_steps import interface_novous_steps as novous_steps
from novous_steps.interface_novous_steps import ToolResult
from orchestration import logic_topic_plan as flow
from orchestration.logic_orchestration import LeadPattern, MemberBlocked, _LeadState
from squads.logic_squad_folders import normalize_pipeline, validate_pipeline
from squads.schemas_squads import PipelineDraft

WEB, PDFR, NOTES = "discovery-agent", "document-processing-agent", "analysis-agent"
ROLES = {flow.WEB: WEB, flow.PDF: PDFR, flow.NOTES: NOTES}
START_PAGE = "https://www.sba.gov/business-guide"
SUGGESTED_PDF = "https://www.sba.gov/files/plan-guide.pdf"
ARTICLE = "https://www.sba.gov/guide/write-your-business-plan"
OTHER = "https://www.example.org/ai-consulting"
FOUND_PDF = "https://www.sba.gov/files/ai-guidance.pdf"


def _sub(sid, phrase, sources, urls=()):
    calls = [{**call, "text": novous_steps.topic_call_text(call)} for source in sources
             for call in novous_steps.topic_source_calls(source, phrase, source.startswith("site:"))]
    return {"id": sid, "reading": "R1", "category": "", "phrase": phrase, "title": phrase.title(),
            "sources": list(sources), "pdf": [], "calls": calls, "urls": [{"url": u, "label": l} for u, l in urls]}


def _plan():
    return {"topic": "AI agent consultation business", "anchor": "business",
            "readings": [{"id": "R1", "text": "A business that advises firms on AI agents"}],
            "terms": ["AI agents"], "exclude": [], "never_use": ["spam.example"], "background": None, "urls": [],
            "about": {}, "subtopics": [
                _sub("S1.1", "AI agent consulting business model", ["site:sba.gov", "search:factual"],
                     [(START_PAGE, "SBA start page"), (SUGGESTED_PDF, "SBA plan guide (PDF)")]),
                _sub("S1.2", "AI agent consulting pricing", ["search:general"])]}


def _search(*links, source="web"):
    return {"results": [{"title": title, "url": url, "source": "web"} for url, title in links],
            "result_source": source, "primary_search": {"status": "results" if links else "no_results"}}


def _page(url, title, *passages):
    return {"url": url, "title": title, "passages": [{"at": 0, "text": text} for text in passages]}


def _fake_tools(responses):
    made = []

    def call(name, args):
        made.append((name, dict(args)))
        if name == "find_in_page":
            return json.dumps(responses.get(args.get("url"), {"url": args.get("url"), "title": "", "passages": []}))
        term = args.get("search_term") or args.get("query")
        where = args.get("search") or args.get("source")
        return json.dumps(responses.get((term, where), responses.get(term, _search())))
    return made, call


def _ok(check, accepted):
    return ToolResult(check, json.dumps({"ok": True, "accepted": accepted}))


def _web_ok(sid="S1.1", pages=(), pdfs=(), nothing=()):
    return _ok(flow.CHECK_OF[flow.WEB], {"subtopic": sid, "pages": list(pages), "pdfs": list(pdfs), "nothing": list(nothing)})


def _pdf_ok(sid="S1.1", docs=(), nothing=()):
    return _ok(flow.CHECK_OF[flow.PDF], {"subtopic": sid, "docs": list(docs), "nothing": list(nothing)})


def _notes_ok(sid, notes=(), gap=""):
    return _ok(flow.CHECK_OF[flow.NOTES], {"subtopic": sid, "reading": "R1", "notes": list(notes), "gap": gap})


PAGE_W1 = {"id": "W1", "url": ARTICLE, "title": "Write your business plan",
           "quote": "Your business plan is the foundation of your business."}
DOC_D1 = {"id": "D1", "url": FOUND_PDF, "title": "AI guidance",
          "passages": [{"page": 3, "quote": "Firms must not overstate what AI agents can do."}]}
NOTE_W1 = {"source": "W1", "url": ARTICLE, "title": "Write your business plan", "page": None,
           "summary": "SBA says the business plan is the foundation of a business",
           "quote": "Your business plan is the foundation of your business."}
NOTE_D1 = {"source": "D1", "url": FOUND_PDF, "title": "AI guidance", "page": 3,
           "summary": "Firms are warned not to overstate what AI agents can do",
           "quote": "Firms must not overstate what AI agents can do."}


# --- Novous runs the plan's calls -----------------------------------------------------------------------

def test_novous_runs_every_planned_call_and_sorts_the_links():
    plan, progress = _plan(), {}
    site, pdfs, factual = (call["args"]["search_term"] for call in plan["subtopics"][0]["calls"])
    made, call = _fake_tools({
        site: _search((ARTICLE, "Write your business plan"), (START_PAGE, "Business guide")),
        pdfs: _search((FOUND_PDF, "AI guidance (PDF)")),
        factual: _search((ARTICLE + "/", "Write your business plan"), ("https://spam.example/x", "Spam"),
                         (OTHER, "AI consulting"))})
    outcomes = flow.run_calls(plan, "S1.1", call, progress)
    # Every call, exactly as planned. They run 4 at a time, so the order they reach the tool varies.
    assert sorted(args["search_term"] for _, args in made) == sorted([site, pdfs, factual])
    rec = progress["S1.1"]
    assert rec.searched and (rec.calls_planned, rec.calls_run, rec.calls_with_links) == (3, 3, 3)
    assert [link["url"] for link in rec.web_links] == [ARTICLE, START_PAGE, OTHER]
    assert [link["url"] for link in rec.pdf_links] == [FOUND_PDF]
    assert rec.dropped == 2  # the same article again, and a Never use domain
    assert rec.general_links is None and len(outcomes) == 3
    assert rec.pdf_links[0]["from"] == "site:sba.gov (PDF search)"


def test_a_general_search_is_added_only_when_every_call_is_empty():
    plan, progress = _plan(), {}
    site = plan["subtopics"][0]["calls"][0]["args"]["search_term"]
    phrase = plan["subtopics"][0]["phrase"]
    # The site: search fell back to unrelated Wikipedia pages: that is not a result for the site.
    made, call = _fake_tools({site: _search(("https://en.wikipedia.org/wiki/Plan", "Plan"), source="wikipedia"),
                              (phrase, "general"): _search((OTHER, "AI consulting"))})
    outcomes = flow.run_calls(plan, "S1.1", call, progress)
    assert made[-1] == (flow.SEARCH_TOOL, {"search_term": phrase, "search": "general", "max_results": "6"})
    assert outcomes[-1]["added"] and progress["S1.1"].general_links == 1
    assert [link["url"] for link in progress["S1.1"].web_links] == [OTHER]
    assert "the search found nothing on that site" in progress["S1.1"].failed_calls[0]
    # S1.2's only call already is the general search of its phrase: it is not run twice.
    made, call = _fake_tools({})
    flow.run_calls(plan, "S1.2", call, progress)
    assert len(made) == 1 and progress["S1.2"].general_links is None


def test_novous_opens_the_suggested_and_found_web_pages():
    plan, progress = _plan(), {}
    site = plan["subtopics"][0]["calls"][0]["args"]["search_term"]
    _, call = _fake_tools({
        site: _search((ARTICLE, "Write your business plan"), (FOUND_PDF, "AI guidance (PDF)")),
        START_PAGE: _page(START_PAGE, "Business guide", "Starting a small business overview."),
        ARTICLE: _page(ARTICLE, "Write your business plan", "Your business plan is the foundation of your business.")})
    flow.run_calls(plan, "S1.1", call, progress)          # finds ARTICLE (web) and FOUND_PDF (pdf)
    opened = flow.open_pages(plan, "S1.1", call, progress)
    urls = [page["url"] for page in opened]
    # The suggested start page and the found article are opened; the PDFs (suggested and found) are not.
    assert urls == [START_PAGE, ARTICLE]
    assert all(not flow._is_pdf(url) for url in urls)
    start = next(page for page in opened if page["url"] == START_PAGE)
    assert start["title"] == "Business guide" and start["passages"] == ["Starting a small business overview."]
    assert progress["S1.1"].opened == opened


def test_the_pdf_queue_fills_in_order_and_stops_at_the_cap():
    plan, progress = _plan(), {"S1.1": flow.Subtopic()}
    progress["S1.1"].pdf_links = [{"url": f"https://www.sba.gov/files/r{n}.pdf", "title": f"R{n}", "from": "site:sba.gov"}
                                  for n in range(1, 4)]
    results = [_web_ok(pdfs=[{"url": FOUND_PDF, "found_on": "W1"}])]
    queue = flow.pdf_queue(plan, "S1.1", progress, results, 4)
    assert [item["url"] for item in queue["waiting"]] == [SUGGESTED_PDF, *(f"https://www.sba.gov/files/r{n}.pdf" for n in (1, 2, 3))]
    assert [item["url"] for item in queue["over"]] == [FOUND_PDF] and queue["done"] == []
    results.append(_pdf_ok(docs=[{**DOC_D1, "url": SUGGESTED_PDF}], nothing=[{"url": "https://www.sba.gov/files/r1.pdf",
                                                                             "reason": "a scan"}]))
    queue = flow.pdf_queue(plan, "S1.1", progress, results, 4)
    assert len(queue["waiting"]) == 2 and len(queue["done"]) == 2
    assert flow.pdf_cap({PDFR: {"max_pdfs_per_subtopic": 5}}, ROLES) == 5
    assert flow.pdf_cap({PDFR: {"max_pdfs_per_subtopic": 9}}, ROLES) == flow.PDF_CAP_DEFAULT == 4


# --- What each subtopic needs next ----------------------------------------------------------------------

def test_each_subtopic_goes_web_then_pdfs_then_notes_then_done():
    plan, progress, results = _plan(), {}, []

    def step(sid="S1.1"):
        return flow.next_step(plan, sid, progress, results, 4, ROLES)

    assert step() == (flow.WEB, "Research S1.1 on the web.")
    flow.task_done(progress, "S1.1", flow.WEB, failed=False)
    results.append(_web_ok(pages=[PAGE_W1]))
    assert step() == (flow.PDF, "Read the PDFs for S1.1.")  # the suggested PDF waits
    flow.task_done(progress, "S1.1", flow.PDF, failed=False)
    results.append(_pdf_ok(docs=[{**DOC_D1, "url": SUGGESTED_PDF}]))
    assert step() == (flow.NOTES, "Summarize the evidence for S1.1.")
    results.append(_notes_ok("S1.1", [NOTE_W1]))
    assert step() == (flow.DONE, "")
    # A subtopic whose search found nothing usable is searched once more, the member's own way, then is a gap.
    flow.task_done(progress, "S1.2", flow.WEB, failed=False)
    role, task = step("S1.2")
    assert role == flow.WEB and task.endswith("so search it your own way.")
    flow.task_done(progress, "S1.2", flow.WEB, failed=True, problem="check_web_results did not accept the lines")
    assert step("S1.2") == (flow.GAP, "")
    assert progress["S1.2"].problems == ["web task: check_web_results did not accept the lines"]
    assert progress["S1.2"].skipped == {flow.WEB: "check_web_results did not accept the lines"}


def test_a_task_covers_the_first_subtopic_it_names():
    plan, progress = _plan(), {}
    assert flow.task_subtopic(plan, "Research S1.2 on the web.", flow.WEB, progress, [], 4, ROLES) == ("S1.2", "")
    sid, note = flow.task_subtopic(plan, "Research S1.1 and S1.2.", flow.WEB, progress, [], 4, ROLES)
    assert sid == "S1.1" and note.startswith("One subtopic per task: this task covers S1.1; S1.2 need")
    sid, note = flow.task_subtopic(plan, "Research the plan.", flow.WEB, progress, [], 4, ROLES)
    assert sid == "S1.1" and "named no subtopic" in note


def test_a_plain_request_becomes_subtopic_s0():
    plan = flow.request_plan("Research the history of solar panels")
    assert [sub["id"] for sub in plan["subtopics"]] == ["S0"] and plan["request_plan"]
    calls = plan["subtopics"][0]["calls"]
    assert [(call["tool"], call["args"].get("search") or call["args"].get("source")) for call in calls] == [
        ("internet_Search_URL_finder", "general"), ("internet_Search_URL_finder", "factual"), ("factual_lookup", "scholar")]
    assert calls[0]["args"]["search_term"] == "Research the history of solar panels"
    assert flow.task_subtopic(plan, "Research S0 on the web.", flow.WEB, {}, [], 4, ROLES) == ("S0", "")
    review = "\n".join(flow.plan_review(plan, flow.REQUEST_SOURCE))
    assert "there is no topic plan, so the request is researched as one subtopic, S0" in review


def test_the_lead_sees_the_plan_review_and_one_row_per_subtopic():
    plan, progress = _plan(), {}
    text = flow.research_lead_section(plan, "Topic Explorer run tr_x", progress, [], 4, ROLES)
    assert text.startswith("PLAN REVIEW (built in code from Topic Explorer run tr_x;")
    assert "2 subtopics, 4 planned calls, 2 suggested URLs (1 content pages, 1 start or search pages)" in text
    assert f'next: {WEB}: "Research S1.1 on the web."' in text and "(S1.1 first)" in text
    progress.update({"S1.1": flow.Subtopic(), "S1.2": flow.Subtopic()})
    for sid in ("S1.1", "S1.2"):
        progress[sid].tries = {flow.WEB: 2, flow.PDF: 2, flow.NOTES: 0}
    text = flow.research_lead_section(plan, "Topic Explorer run tr_x", progress, [], 4, ROLES)
    assert "Every subtopic is done or a gap: finish now" in text


# --- The engine ---------------------------------------------------------------------------------------

@pytest.fixture
def state(monkeypatch):
    trace = f"tr_{uuid.uuid4().hex}"
    nodes = {WEB: {"agent": WEB, "topic_plan_calls": 8, "research_role": "web"},
             PDFR: {"agent": PDFR, "research_role": "pdf", "max_pdfs_per_subtopic": 3},
             NOTES: {"agent": NOTES, "research_role": "notes"}}
    st = _LeadState.__new__(_LeadState)
    st.run = SimpleNamespace(trace_id=trace, request=SimpleNamespace(user_query="Research it", parameters={}),
                             add_step=lambda *args, **kwargs: None)
    st.objective, st.squad_id, st.lead = "Research it", "research-squad", "research-squad-lead"
    st.nodes, st.members = nodes, list(nodes)
    st.edges = [("START", WEB), (WEB, PDFR), (WEB, NOTES), (PDFR, NOTES), (NOTES, "FINISH")]
    st.tools = {agent: [] for agent in nodes}
    st.skills, st.results, st.result_artifacts, st.merged_inputs, st.output_artifacts = {}, {}, {}, {}, {}
    st.tasks = []
    st.topic_plan_member, st.topic_plan_budget = WEB, 8
    st.topic_plan, st.topic_plan_source, st.topic_plan_problem = _plan(), "Topic Explorer run tr_x", ""
    st.research_roles = flow.roles_of(nodes)
    st.pdf_cap = flow.pdf_cap(nodes, st.research_roles)
    st.research_progress, st.research_tasks, st.research_report = {}, {}, ""
    st.report_micro = "research-report-writer"
    st.events = []
    monkeypatch.setattr(orchestration.squad_scratchpad, "post", lambda *args, **kwargs: {"seq": 0, "id": "e1"})
    monkeypatch.setattr(orchestration.telemetry_bus, "log_event",
                        lambda trace_id, kind, source, target, data=None: st.events.append((kind, source, target, data)))
    yield st
    orchestration.TOOL_EVIDENCE.pop(trace, None)


def _record(st, *results):
    for result in results:
        orchestration.record_live_tool_result(st.run.trace_id, result.agent or "x", result.tool, result.args or {},
                                              result.content)


def test_the_web_researchers_first_task_starts_with_the_plans_calls(state, monkeypatch):
    site = state.topic_plan["subtopics"][0]["calls"][0]["args"]["search_term"]
    made, call = _fake_tools({
        site: _search((ARTICLE, "Write your business plan"), (FOUND_PDF, "AI guidance")),
        ARTICLE: _page(ARTICLE, "Write your business plan", "Your business plan is the foundation of your business."),
        START_PAGE: _page(START_PAGE, "Business guide", "An overview of starting and running a small business.")})
    monkeypatch.setattr(orchestration.steps_host, "call_tool", call)
    assert state.research_roles == ROLES and state.pdf_cap == 3
    task = {"id": "T1", "agent": WEB, "task": "Research S1.1 on the web.", "expected_output": "", "status": "running"}
    LeadPattern()._research_start(state, task)
    results = orchestration.tool_results(state.run.trace_id)
    # The brief is recorded last, after Novous opened the pages, so its candidates carry them for check_web_results;
    # it is still the member's latest brief, so "this task" starts there.
    assert results[-1].tool == flow.BRIEF_TOOL and results[-1].agent == WEB
    brief = json.loads(results[-1].content)
    assert brief["subtopic"] == "S1.1" and brief["topic"] == "AI agent consultation business"
    assert brief["urls"] == [{"url": START_PAGE, "label": "SBA start page"}]  # the suggested PDF waits for the PDF Reader
    # The 2 opened web pages are the brief's candidates, numbered as the member sees them (PICK/SKIP reads these).
    assert [c["url"] for c in brief["candidates"]] == [START_PAGE, ARTICLE]
    assert brief["candidates"][1]["passages"] == ["Your business plan is the foundation of your business."]
    # 3 planned searches, then Novous opens the 2 web candidates (the suggested start page and the article it found).
    assert sorted((r.tool, r.agent) for r in results[:-1]) == sorted((name, WEB) for name, _ in made) and len(made) == 5
    starts = [event for event in state.events if event[0] == "TOOL_CALL_START"]
    ends = [event for event in state.events if event[0] == "TOOL_CALL_END"]
    assert len(starts) == len(ends) == 5 and all(event[1] == WEB and event[3]["status"] == "success" for event in ends)
    name, section = LeadPattern.research_member_section(state, task)
    assert name == "Your subtopic (S1.1) and what Novous found for it:"
    assert "Searches Novous ran for you just now" in section and "Pages Novous opened and read for you" in section
    assert f"[2] {ARTICLE} | Write your business plan" in section  # the found article, numbered for PICK/SKIP
    assert '(a) "Your business plan is the foundation of your business."' in section
    assert f"[1] {START_PAGE} | Business guide" in section and "PDF links found (1)" in section
    assert "write a line PICK" in section and "call check_web_results" in section
    # The next task on S1.1 does not run the calls again; it gets a new brief.
    again = {**task, "id": "T2"}
    LeadPattern()._research_start(state, again)
    assert len(made) == 5 and orchestration.tool_results(state.run.trace_id)[-1].tool == flow.BRIEF_TOOL
    assert "already ran this subtopic's 3 planned searches" in LeadPattern.research_member_section(state, again)[1]


def test_the_pdf_reader_gets_the_queue_and_a_brief_listing_it(state):
    state.research_progress["S1.1"] = flow.Subtopic(searched=True, pdf_links=[
        {"url": FOUND_PDF, "title": "AI guidance", "from": "site:sba.gov (PDF search)"}])
    state.research_progress["S1.1"].tries[flow.WEB] = 1
    task = {"id": "T2", "agent": PDFR, "task": "Read the PDFs for S1.1.", "expected_output": "", "status": "running"}
    LeadPattern()._research_start(state, task)
    brief = json.loads(orchestration.tool_results(state.run.trace_id)[-1].content)
    assert [item["url"] for item in brief["pdfs"]] == [SUGGESTED_PDF, FOUND_PDF] and brief["urls"] == []
    section = LeadPattern.research_member_section(state, task)[1]
    assert "PDFs waiting for you (2;" in section and "Words to look for: AI agent consulting business model" in section


def test_a_research_task_counts_only_when_its_lines_were_accepted(state):
    task = {"id": "T1", "agent": WEB, "research_subtopic": "S1.1", "research_role": flow.WEB}
    error = LeadPattern._research_end(state, task, None, ())
    assert "did not call check_web_results, so no lines for S1.1 were accepted" in str(error)
    refused = ToolResult("check_web_results", json.dumps({"ok": False, "problems": ["W1: you did not read it."]}))
    assert "- W1: you did not read it." in str(LeadPattern._research_end(state, task, None, (refused,)))
    accepted = _web_ok(pages=[PAGE_W1])
    assert LeadPattern._research_end(state, task, None, (refused, accepted)) is None
    # Accepted lines are the task's result even when the reply after them said BLOCKED.
    assert LeadPattern._research_end(state, task, MemberBlocked("BLOCKED: x"), (accepted,)) is None
    rec = state.research_progress["S1.1"]
    assert rec.tries[flow.WEB] == 4 and rec.last_failed[flow.WEB] is False and len(rec.problems) == 2


def test_research_members_get_their_section_not_the_previous_reply(state, monkeypatch):
    monkeypatch.setattr(orchestration, "tool_results", lambda trace_id: (_web_ok(pages=[PAGE_W1]),))
    previous = {"id": "T1", "agent": WEB, "status": "done"}
    state.results = {"T1": "WEB RESULTS S1.1\nPAGE W1 ..."}
    task = {"id": "T2", "agent": NOTES, "task": "Summarize the evidence for S1.1.", "expected_output": "",
            "status": "running", "research_subtopic": "S1.1", "research_role": flow.NOTES}
    state.tasks = [previous, task]
    state.research_tasks["T2"] = {"brief": {}, "outcomes": None, "note": ""}
    sections = dict(LeadPattern.member_sections(state, task, previous))
    assert not any(name.startswith("Input from the previous step") for name in sections)
    text = sections["Your subtopic (S1.1) and what Novous found for it:"]
    assert f"W1 {ARTICLE} | Write your business plan" in text and PAGE_W1["quote"] in text
    # Its closing instruction names its check tool (the general "not a function call" made the model write twice).
    assert sections["Instructions:"] == flow.member_instruction(flow.NOTES)
    assert "Call check_evidence_notes with your lines until it returns ok: true" in sections["Instructions:"]


def test_a_squad_without_research_roles_keeps_the_old_flow(state):
    state.research_roles = {}
    assert not LeadPattern.research_on(state)
    assert LeadPattern.research_member_section(state, {"id": "T1"}) is None
    assert "Research plan" not in LeadPattern.topic_plan_lead_section(state)


def test_a_research_squad_without_a_plan_researches_the_request_as_s0(state, monkeypatch):
    monkeypatch.setattr(orchestration.topic_plans, "resolve", lambda query, parameters, manager: (None, "", ""))
    state.objective = "Research the history of solar panels"
    LeadPattern.load_topic_plan(state)
    assert state.topic_plan_source == flow.REQUEST_SOURCE and [s["id"] for s in state.topic_plan["subtopics"]] == ["S0"]
    assert LeadPattern.research_on(state)
    assert 'next: discovery-agent: "Research S0 on the web."' in LeadPattern.topic_plan_lead_section(state)
    # A plan the request named but that cannot be loaded: no S0 (it would search the run id); the Lead stops.
    monkeypatch.setattr(orchestration.topic_plans, "resolve",
                        lambda query, parameters, manager: (None, "Topic Explorer run tr_x", "Run tr_x is not in the run archive."))
    LeadPattern.load_topic_plan(state)
    assert state.topic_plan is None and not LeadPattern.research_on(state)
    assert 'finish now with outcome "blocked"' in LeadPattern.topic_plan_lead_section(state)


# --- The finish: the abstract and the report ----------------------------------------------------------

def _finished_run(state):
    _record(state,
            ToolResult(flow.BRIEF_TOOL, json.dumps({"subtopic": "S1.1"}), agent=WEB),
            _web_ok(pages=[PAGE_W1]),
            ToolResult("open_pdf", json.dumps({"url": FOUND_PDF, "title": "AI guidance", "pages": 9,
                                               "saved_to": "research_pdfs/ai_2026-12-12/S1.1_ai-guidance.pdf"}), agent=PDFR),
            _pdf_ok(docs=[DOC_D1]),
            _notes_ok("S1.1", [NOTE_W1, NOTE_D1]),
            _notes_ok("S1.2", gap="no source was about pricing"))
    for sid in ("S1.1", "S1.2"):
        state.research_progress[sid] = flow.Subtopic(searched=True, calls_planned=2, calls_run=2)


def _writer(monkeypatch, text):
    asked = []
    definition = SimpleNamespace(id="research-report-writer", name="Report Writer", role="editor")
    monkeypatch.setattr(orchestration.micro_host, "definitions", lambda squad_id=None: {definition.id: definition})
    monkeypatch.setattr(orchestration.micro_host, "for_run", lambda *args: "host")

    def run_micro(defn, items, host, task=""):
        asked.append((items[0], task))
        return SimpleNamespace(status="pass", text=text, seconds=0.1, reasons=lambda: [])
    monkeypatch.setattr(orchestration.micro_agents, "run_micro", run_micro)
    return asked


def test_the_report_has_the_abstract_findings_sources_and_coverage(state, monkeypatch):
    _finished_run(state)
    section = f"SBA calls the business plan the foundation of a business ({ARTICLE}); firms must not overstate AI ({FOUND_PDF})."
    asked = _writer(monkeypatch, section)
    results = list(orchestration.tool_results(state.run.trace_id))
    written, problems = LeadPattern._report_sections(state, results)
    assert written == {"S1.1": section} and problems == []
    item, task = asked[0]  # one subtopic at a time, on its accepted notes, with their quotes as evidence
    assert item.label == "S1.1 AI agent consulting business model" and ARTICLE in item.text
    assert NOTE_D1["quote"] in item.evidence and "Keep every fact" in task
    report = flow.report(state.topic_plan, state.topic_plan_source, state.research_progress, results, 3,
                         state.research_roles, "Two searches found nothing.", written, problems)
    assert report.startswith("RESEARCH REPORT: AI agent consultation business\nFrom Topic Explorer run tr_x.")
    assert "ABSTRACT\nTwo searches found nothing.\n\nFINDINGS" in report
    assert f"S1.1 Ai Agent Consulting Business Model (\"AI agent consulting business model\")\n{section}" in report
    assert "GAP: no source was about pricing" in report
    assert f"[S1.1 W1] Write your business plan. {ARTICLE}" in report
    assert f"[S1.1 D1] AI guidance. {FOUND_PDF} (saved: research_pdfs/ai_2026-12-12/S1.1_ai-guidance.pdf)" in report
    assert "COVERAGE\nS1.1 \"AI agent consulting business model\"" in report and "notes: 2 notes" in report


def test_a_writers_section_that_drops_a_url_is_not_used(state, monkeypatch):
    _finished_run(state)
    _writer(monkeypatch, f"SBA calls the business plan the foundation of a business ({ARTICLE}).")
    results = list(orchestration.tool_results(state.run.trace_id))
    written, problems = LeadPattern._report_sections(state, results)
    assert written == {} and problems == ["S1.1: the Report Writer's section was not used (it dropped a source's URL)."]
    report = flow.report(state.topic_plan, state.topic_plan_source, state.research_progress, results, 3,
                         state.research_roles, "x", written, problems)
    assert f"- {NOTE_W1['summary']} (Write your business plan, {ARTICLE})" in report
    assert f"- {NOTE_D1['summary']} (AI guidance, {FOUND_PDF}, p.3)" in report
    assert report.endswith("Report: S1.1: the Report Writer's section was not used (it dropped a source's URL).")


def test_the_lead_writes_only_the_abstract_and_the_report_is_the_answer(state, monkeypatch):
    _finished_run(state)
    _writer(monkeypatch, None)
    shown = {}
    monkeypatch.setattr(LeadPattern, "_post_context", staticmethod(lambda st, **kw: shown.update(kw)))
    monkeypatch.setattr(LeadPattern, "_chat", classmethod(lambda cls, st, messages, schema=None, **kw: (
        "One subtopic is a gap: no source was about pricing.", 10)))
    monkeypatch.setattr(orchestration, "store_artifact", lambda text, **fields: {"artifact_id": "tr_x.A7"})
    state.lead_prompt, state.lead_model, state.lead_num_ctx, state.cycle, state.outcome = "Lead.", "m", 8192, 9, "complete"
    state.deadline = orchestration.time.monotonic() + 600
    state.tasks = [{"id": "T3", "agent": PDFR, "status": "failed", "error": "check_pdf_results did not accept"}]
    report = LeadPattern()._consolidate(state)
    assert "Write only the ABSTRACT of the research report" in shown["system"]
    sections = dict(shown["sections"])
    assert "T3 document-processing-agent (failed): check_pdf_results did not accept" in sections["Problems recorded"]
    assert report.startswith("RESEARCH REPORT: ") and "ABSTRACT\nOne subtopic is a gap" in report
    assert state.research_report == report and state.output_artifacts["report"] == "tr_x.A7"


# --- The squad settings -------------------------------------------------------------------------------

def _pipeline(**changes):
    raw = {"nodes": [{"agent": WEB, "topic_plan_calls": 8, "research_role": "web"},
                     {"agent": PDFR, "research_role": "pdf", "max_pdfs_per_subtopic": 4},
                     {"agent": NOTES, "research_role": "notes"}],
           "edges": [["START", WEB], [WEB, PDFR], [PDFR, NOTES], [WEB, NOTES], [NOTES, "FINISH"]],
           "report_micro": "research-report-writer"}
    raw.update(changes)
    return normalize_pipeline(raw)


# --- Failed members are skipped; the Lead sends the rows' tasks (Phase 5, the user's rules) ---------------

def test_a_failed_member_is_skipped_and_the_subtopic_moves_on():
    plan, progress, results = _plan(), {}, []

    def step(sid="S1.1", prog=progress, res=results):
        return flow.next_step(plan, sid, prog, res, 4, ROLES)

    # The web task timed out: it is not tried again, and the PDF waiting for S1.1 is read instead.
    flow.task_done(progress, "S1.1", flow.WEB, failed=True, problem="timed out", reason="T1 timed out after 900 s.")
    assert step() == (flow.PDF, "Read the PDFs for S1.1.")
    # The PDF task failed too: nothing was accepted, so S1.1 is a gap; no member was tried twice.
    flow.task_done(progress, "S1.1", flow.PDF, failed=True, problem="check_pdf_results did not accept the lines")
    assert step() == (flow.GAP, "")
    assert progress["S1.1"].skipped == {flow.WEB: "T1 timed out after 900 s.",
                                        flow.PDF: "check_pdf_results did not accept the lines"}
    # A subtopic with no PDFs whose web task failed is a gap at once: no own-way retry after a failure.
    flow.task_done(progress, "S1.2", flow.WEB, failed=True, problem="timed out")
    assert step("S1.2") == (flow.GAP, "")
    # A summary that fails is skipped too.
    other, found = {}, [_web_ok(sid="S1.2", pages=[PAGE_W1])]
    flow.task_done(other, "S1.2", flow.WEB, failed=False)
    assert step("S1.2", other, found) == (flow.NOTES, "Summarize the evidence for S1.2.")
    flow.task_done(other, "S1.2", flow.NOTES, failed=True, problem="timed out")
    assert step("S1.2", other, found) == (flow.GAP, "")
    # The progress rows say what was skipped, and why.
    row = flow.row_text(flow.rows(plan, progress, results, 4, ROLES)[0])
    assert "web: skipped (T1 timed out after 900 s.)" in row and "skipped (check_pdf_results did not accept" in row


def test_a_member_that_fails_twice_in_a_row_gets_no_more_tasks(state):
    # The user's rule after live run 4, where the squad kept sending a failing Web Researcher for 34 minutes.
    def end(task_id, sid, agent=WEB, role=flow.WEB, error=None):
        task = {"id": task_id, "agent": agent, "research_subtopic": sid, "research_role": role, "status": "running"}
        state.tasks.append(task)
        result = LeadPattern._research_end(state, task, error, ())
        task["status"] = "failed" if result is not None else "done"
        return result

    end("T1", "S1.1")
    end("T2", "S1.1", agent=PDFR, role=flow.PDF)  # another member's task does not break the streak
    assert not any(rec.stopped for rec in state.research_progress.values())
    end("T3", "S1.2")
    reason = "stopped after 2 failed tasks in a row (T1, T3); Novous sent it no more tasks in this run"
    assert [state.research_progress[sid].stopped for sid in ("S1.1", "S1.2")] == [{flow.WEB: reason}] * 2
    args = (state.topic_plan, state.research_progress, [], state.pdf_cap, state.research_roles)
    assert all(agent != WEB for _, agent, _ in flow.open_tasks(*args))


def test_a_success_between_failures_keeps_the_member(state):
    for task_id, failed in (("T1", True), ("T2", False), ("T3", True)):
        task = {"id": task_id, "agent": WEB, "research_subtopic": "S1.1", "research_role": flow.WEB,
                "status": "running"}
        state.tasks.append(task)
        LeadPattern._research_end(state, task, RuntimeError("x") if failed else None, (_web_ok(pages=[PAGE_W1]),)
                                  if not failed else ())
        task["status"] = "failed" if failed else "done"
    assert not any(rec.stopped for rec in state.research_progress.values())


def test_a_stopped_member_shows_as_skipped_where_it_never_ran():
    plan, progress = _plan(), {}
    flow.stop_member(plan, progress, flow.WEB, "stopped after 2 failed tasks in a row (T1, T3)")
    assert flow.next_step(plan, "S1.2", progress, [], 4, ROLES) == (flow.GAP, "")
    assert flow.member_slots(plan, "S1.2", progress, [], 4, ROLES)[0] == \
        "[skipped] Web Researcher: stopped after 2 failed tasks in a row (T1, T3)"
    assert "web: stopped (stopped after 2 failed tasks" in flow.row_text(flow.rows(plan, progress, [], 4, ROLES)[1])


def test_the_report_shows_each_skipped_member_and_why():
    plan, progress = _plan(), {}
    flow.task_done(progress, "S1.1", flow.WEB, failed=True, problem="x",
                   reason="T1 timed out after 900 s; the check's last problem: W1: you did not read it.")
    text = flow.report(plan, "Topic Explorer run tr_x", progress, [], 4, ROLES, "Abstract.", {}, (),
                       "the run's time or cycle limit was reached")
    findings = text[text.index("FINDINGS"):text.index("SOURCES")]
    s11, s12 = findings[findings.index("S1.1 "):findings.index("S1.2 ")], findings[findings.index("S1.2 "):]
    assert "  [skipped] Web Researcher: T1 timed out after 900 s; the check's last problem: W1: you did not read it." in s11
    assert ("  [not reached] PDF Reader: 1 PDFs waiting; the run ended first (the run's time or cycle limit was "
            "reached).") in s11
    assert "  [empty] Evidence Summarizer: nothing to summarize (no source was accepted)." in s11
    assert "  [not reached] Web Researcher: the run ended first (the run's time or cycle limit was reached)." in s12
    assert "web: skipped (T1 timed out after 900 s; the check" in text[text.index("COVERAGE"):]


def _research_routes(state):
    members = list(ROLES.values())
    state.position = WEB
    state.edges = [("START", WEB)] + [(a, b) for a in members for b in members] + [(a, "FINISH") for a in members]


def _decision(agent, task, action="delegate", outcome="none"):
    return json.dumps({"assessment": "", "action": action, "agent": agent, "task": task, "expected_output": "",
                       "outcome": outcome, "note": ""})


def test_the_lead_must_send_a_rows_next_task(state):
    _research_routes(state)
    flow.task_done(state.research_progress, "S1.1", flow.WEB, failed=True, problem="timed out",
                   reason="T1 timed out after 900 s.")
    # The live run's Lead sent the web retry from its prompt; the row said to read the PDFs. Refused, naming it.
    with pytest.raises(orchestration.LeadDecisionRejected) as refused:
        LeadPattern.validate_decision(state, _decision(
            WEB, "Research S1.1 on the web; the planned searches found nothing usable, so search it your own way."))
    assert 'its row\'s next task is document-processing-agent: "Read the PDFs for S1.1."' in str(refused.value)
    with pytest.raises(orchestration.LeadDecisionRejected, match="names no subtopic"):
        LeadPattern.validate_decision(state, _decision(PDFR, "Read the PDFs."))
    # The row's task is accepted, and sent in the row's own words.
    accepted = LeadPattern.validate_decision(state, _decision(PDFR, "Please read the PDFs for S1.1 now"))
    assert accepted["task"] == "Read the PDFs for S1.1."
    # A finish while rows still have tasks is refused.
    with pytest.raises(orchestration.LeadDecisionRejected, match="still have a next task"):
        LeadPattern.validate_decision(state, _decision("none", "", "finish", "complete"))


def test_novous_sends_the_next_task_when_every_decision_was_refused(state):
    _research_routes(state)
    flow.task_done(state.research_progress, "S1.1", flow.WEB, failed=True, problem="timed out")
    decision = LeadPattern.research_fallback(state, "PDF Reader has no task waiting")
    assert (decision["action"], decision["agent"], decision["task"]) == ("delegate", PDFR, "Read the PDFs for S1.1.")
    assert decision["note"].startswith("Novous chose this step after the Lead's decisions were rejected")
    # With every row done or a gap, Novous finishes.
    for sid in ("S1.1", "S1.2"):
        for role in (flow.WEB, flow.PDF):
            flow.task_done(state.research_progress, sid, role, failed=True, problem="timed out")
    assert LeadPattern.research_fallback(state, "x")["action"] == "finish"
    state.research_roles = {}
    assert LeadPattern.research_fallback(state, "x") is None  # other squads still stop on refused decisions


def test_a_skipped_members_reason_names_the_task_and_the_last_check_problem(state):
    state.nodes[WEB]["timeout_s"] = 900
    task = {"id": "T1", "agent": WEB, "research_subtopic": "S1.1", "research_role": flow.WEB}
    refused = ToolResult("check_web_results", json.dumps({"ok": False, "problems": ["The quote for W1 is not in the page."]}))
    error = orchestration.AgentTurnStopped("timed_out", "The model did not answer within 229 s.")
    assert LeadPattern._research_end(state, task, error, (refused,)) is error
    assert state.research_progress["S1.1"].skipped[flow.WEB] == (
        "T1 timed out after 900 s; check_web_results never accepted its lines (last problem: The quote for W1 is not "
        "in the page).")
    # A turn that ended without its lines accepted says so in one line: no check at all, or the check's last problem.
    task = {"id": "T2", "agent": WEB, "research_subtopic": "S1.2", "research_role": flow.WEB}
    LeadPattern._research_end(state, task, None, ())
    assert state.research_progress["S1.2"].skipped[flow.WEB] == "T2 failed: it never called check_web_results."
    task = {"id": "T3", "agent": WEB, "research_subtopic": "S2.1", "research_role": flow.WEB}
    LeadPattern._research_end(state, task, None, (refused,))
    assert state.research_progress["S2.1"].skipped[flow.WEB] == (
        "T3 failed: check_web_results never accepted its lines (last problem: The quote for W1 is not in the page).")


def test_each_research_member_must_call_its_own_check_tool():
    # Live run 2: mistral-nemo browsed once and replied without checking its lines. Only the member's check tool
    # satisfies require_tool_call, so such a turn is sent back (once in the turn, then once in a fresh turn).
    for agent, check in ((WEB, "check_web_results"), (PDFR, "check_pdf_results"), (NOTES, "check_evidence_notes")):
        meta, body = orchestration.subagent_runner.load_agent(agent)
        profile = orchestration.subagent_runner._build_profile(agent, meta, body)
        assert profile.extras["require_tool_call"] and profile.extras["required_tools"] == [check]


def test_the_research_settings_are_kept_and_checked():
    pipeline = _pipeline()
    nodes = {node["agent"]: node for node in pipeline["nodes"]}
    assert nodes[WEB]["research_role"] == "web" and nodes[PDFR]["max_pdfs_per_subtopic"] == 4
    assert pipeline["report_micro"] == "research-report-writer"
    members = [WEB, PDFR, NOTES]
    assert validate_pipeline(pipeline, "lead", members, {"research-report-writer"}) == []
    assert "Unknown report micro agent 'research-report-writer'." in validate_pipeline(pipeline, "lead", members, set())
    pipeline["nodes"][1].update(research_role="pdfs", max_pdfs_per_subtopic=6)
    pipeline["nodes"][2]["research_role"] = "web"
    errors = validate_pipeline(pipeline, "lead", members)
    assert f"Node '{PDFR}': research_role must be one of web, pdf, notes." in errors
    assert f"Node '{PDFR}': max_pdfs_per_subtopic must be a whole number from 3 to 5." in errors
    assert f"Only one node can have research_role web: {WEB}, {NOTES}." in errors
    pipeline = _pipeline()
    pipeline["nodes"][0].pop("topic_plan_calls")
    assert any("must be the node with topic_plan_calls" in error for error in validate_pipeline(pipeline, "lead", members))
    plain = _pipeline(nodes=[{"agent": WEB}, {"agent": PDFR}, {"agent": NOTES}])
    assert "report_micro needs a squad with research_role nodes: it writes their report." in validate_pipeline(
        plain, "lead", members)


def test_the_builders_draft_accepts_the_research_settings():
    draft = PipelineDraft(nodes=[{"agent": WEB, "research_role": "web", "topic_plan_calls": 8},
                                 {"agent": PDFR, "research_role": "pdf", "max_pdfs_per_subtopic": 3}],
                          report_micro="research-report-writer")
    dumped = draft.model_dump()
    assert dumped["report_micro"] == "research-report-writer"
    assert dumped["nodes"][1]["research_role"] == "pdf" and dumped["nodes"][1]["max_pdfs_per_subtopic"] == 3
    with pytest.raises(ValidationError):
        PipelineDraft(nodes=[{"agent": PDFR, "max_pdfs_per_subtopic": 8}])
    with pytest.raises(ValidationError):
        PipelineDraft(nodes=[{"agent": PDFR, "research_role": "reader"}])


# --- Phase 3: the squad itself ---------------------------------------------------------------------------

SQUAD_DIR = Path(__file__).resolve().parents[1] / "library" / "squads" / "research-squad"
RETIRED_MICRO = {"research-tool-check", "research-search-check", "research-evidence-check", "research-query-rephraser"}


def test_the_research_squad_runs_the_new_flow():
    squad = json.loads((SQUAD_DIR / "squad.json").read_text(encoding="utf-8"))
    assert squad["members"] == [WEB, PDFR, NOTES]
    pipeline = normalize_pipeline(squad["pipeline"])
    ids = orchestration.micro_host.definitions("research-squad")
    assert validate_pipeline(pipeline, squad["lead"], squad["members"], ids, tuple(orchestration.LEAD_NOVOUS_STEPS)) == []
    nodes = {node["agent"]: node for node in pipeline["nodes"]}
    # 3 PDFs a subtopic since live run 4: about 3 calls a PDF, and 4 PDFs left too few of the PDF Reader's 18 rounds.
    assert flow.roles_of(nodes) == ROLES and flow.pdf_cap(nodes, ROLES) == 3
    assert pipeline["report_micro"] == "research-report-writer" and ids["research-report-writer"].role == "editor"
    assert "micro" not in pipeline  # whether a member's lines were accepted is decided in code (_research_end)
    assert pipeline["limits"] == {"max_cycles": 40, "run_timeout_s": 2700}  # ends inside the Manager's 3600 s


def test_each_member_checks_its_own_lines_and_has_no_blocked_ending():
    for agent, check, tools in ((WEB, "check_web_results", {"find_in_page", "page_links"}),
                                (PDFR, "check_pdf_results", {"open_pdf", "find_in_pdf", "read_pdf_pages"}),
                                (NOTES, "check_evidence_notes", set())):
        data = yaml.safe_load((SQUAD_DIR / f"{agent}.yaml").read_text(encoding="utf-8"))
        assert check in data["tools"] and tools <= set(data["tools"]) and "ask_micro_agent" not in data["tools"]
        assert data["require_tool_call"] and check in data["tool_reminder"]
        prompt = data["prompt"]
        assert f"call {check}" in prompt.lower() and "until it returns ok: true" in prompt
        assert "nothing else" in prompt and "BLOCKED" not in prompt
        assert all(f"### {tool}" in prompt for tool in data["tools"])  # its rendered "## Available Tools" section
    lead = (SQUAD_DIR / "research-squad-lead.md").read_text(encoding="utf-8")
    for task in ("Research S1.1 on the web.", "Read the PDFs for S1.1.", "Summarize the evidence for S1.1.",
                 "so search it your own way."):
        assert task in lead
    assert "Research plan and progress" in lead and "BLOCKED" not in lead


def test_the_retired_definitions_are_kept_but_never_loaded():
    from core_engine.interface_core_engine import agent_library

    retired = SQUAD_DIR / "_retired"
    assert {path.name for path in retired.glob("*.yaml")} == {"extraction-agent.yaml", "verification-agent.yaml"}
    assert {path.stem for path in (retired / "micro").glob("*.yaml")} == RETIRED_MICRO
    assert agent_library.find_subagent_file("extraction-agent") is None
    assert agent_library.find_subagent_file("verification-agent") is None
    assert agent_library.find_subagent_file(WEB).parent.name == "research-squad"
    assert not RETIRED_MICRO & set(orchestration.micro_host.definitions("research-squad"))


# --- Phase 3: a whole run, with no model and no network ---------------------------------------------------

def _pdf_bytes(texts):
    import fitz

    doc = fitz.open()
    for text in texts:
        page = doc.new_page()
        if text:
            page.insert_text((72, 72), text)
    data = doc.tobytes()
    doc.close()
    return data


SITE = {
    START_PAGE: ("html", "<html><head><title>Business guide</title></head><body><main><h1>Business guide</h1>"
                         "<p>Plan, launch and grow your business with the guides of the agency.</p>"
                         '<a href="/guide/write-your-business-plan">Write your business plan</a></main></body></html>'),
    ARTICLE: ("html", "<html><head><title>Write your business plan</title></head><body><main><h1>Write your business "
                      "plan</h1><p>Your business plan is the foundation of your business. A consulting business model "
                      "explains who pays you and for which services.</p></main></body></html>"),
    OTHER: ("html", "<html><head><title>Garden tips</title></head><body><main><p>How to grow tomatoes in a small "
                    "garden during a hot summer, with water every morning.</p></main></body></html>"),
}


def test_a_whole_research_run_from_plan_to_report(monkeypatch, tmp_path):
    """Two subtopics: S1.1 is read on the web and in a PDF, then summarized; S1.2 finds nothing twice and is a gap.
    The Lead copies each row's next task; the members do what their prompts ask, with the real look-inside tools
    on a fake site and the real check tools."""
    import re

    from file_manager.interface_file_manager import file_backend
    from tools import research_checks as checks
    from tools import web_tools

    site = {**SITE, FOUND_PDF: ("pdf", _pdf_bytes(["AI guidance for consultants",
                                                   "Consultants must not overstate what AI agents can do."])),
            SUGGESTED_PDF: ("pdf", _pdf_bytes(["", ""]))}

    def fetch(url, client):
        if url not in site:
            raise ValueError("HTTP 404")
        return url, *site[url]

    plan = _plan()
    site_call, pdf_call, _ = (call["args"]["search_term"] for call in plan["subtopics"][0]["calls"])
    searches = {site_call: _search((ARTICLE, "Write your business plan"), (START_PAGE, "Business guide")),
                pdf_call: _search((FOUND_PDF, "AI guidance (PDF)"))}
    events, prompts, lead_views = [], [], []
    web_tools._doc_cache.clear()
    monkeypatch.setattr(web_tools, "_fetch_page", fetch)
    monkeypatch.setattr(web_tools, "_store_found", lambda *args, **kwargs: None)
    monkeypatch.setattr(file_backend, "workspace_root", lambda: tmp_path)
    monkeypatch.setattr(orchestration.steps_host, "call_tool",
                        lambda name, args: json.dumps(searches.get(args.get("search_term") or args.get("query"), _search())))
    monkeypatch.setattr(orchestration.squad_scratchpad, "post", lambda *args, **kwargs: {"seq": 0, "id": "e1"})
    monkeypatch.setattr(orchestration.squad_scratchpad, "get", lambda *args, **kwargs: {"entries": []})
    monkeypatch.setattr(orchestration.telemetry_bus, "log_event", lambda *args, **kwargs: events.append(args))
    monkeypatch.setattr(orchestration.telemetry_bus, "last_sequence", lambda trace_id: 0)
    monkeypatch.setattr(orchestration, "store_artifact", lambda text, **fields: {"artifact_id": "tr_x.A1"})
    monkeypatch.setattr(orchestration.topic_plans, "resolve", lambda query, parameters, manager: (
        plan, "Topic Explorer run tr_x", ""))
    monkeypatch.setattr(orchestration.micro_host, "for_run", lambda *args: "host")
    monkeypatch.setattr(orchestration.micro_agents, "run_micro", lambda defn, items, host, task="": SimpleNamespace(
        status="pass", seconds=0.1, reasons=lambda: [],
        text=" ".join(line.removeprefix("- ") for line in items[0].text.splitlines())))

    def member(agent, prompt, parameters, trace_id, **kwargs):
        prompts.append((agent, prompt))
        with orchestration.telemetry_bus.agent_context(trace_id, agent):
            def use(name, function, **args):
                content = function(**args)
                orchestration.record_live_tool_result(trace_id, agent, name, args, content)
                return json.loads(content)

            brief, _ = checks.task_results(orchestration.tool_results(trace_id), agent)
            sid = brief["subtopic"]
            if agent == WEB and sid == "S1.1":
                use("page_links", web_tools.page_links, url=START_PAGE, contains="business plan")
                found = use("find_in_page", web_tools.find_in_page, url=ARTICLE, terms="business plan")
                passage = " ".join(found["passages"][0]["text"].split()[4:])  # one line, after the page's heading
                lines = [f"WEB RESULTS {sid}",
                         f'PAGE W1 {ARTICLE} | {found["title"]} | "{passage[:300]}"',
                         f"NOTHING {START_PAGE} | a start page: its business plan link is W1"]
                check = use("check_web_results", checks.check_web_results, lines="\n".join(lines))
            elif agent == WEB:
                use("find_in_page", web_tools.find_in_page, url=OTHER, terms="pricing")
                lines = [f"WEB RESULTS {sid}", f"NOTHING {OTHER} | the page is about gardening"]
                check = use("check_web_results", checks.check_web_results, lines="\n".join(lines))
            elif agent == PDFR:
                lines = [f"PDF RESULTS {sid}"]
                for number, item in enumerate(brief["pdfs"], 1):
                    opened = use("open_pdf", web_tools.open_pdf, url=item["url"])
                    if opened.get("error"):
                        lines.append(f"NOTHING {item['url']} | {opened['error']}")
                        continue
                    hit = use("find_in_pdf", web_tools.find_in_pdf, url=item["url"], terms="overstate")["found"][0]
                    lines.append(f'DOC D{number} {item["url"]} | {opened["title"]} | p.{hit["page"]} "{hit["text"]}"')
                check = use("check_pdf_results", checks.check_pdf_results, lines="\n".join(lines))
            else:
                lines = [f"NOTES {sid}"]
                for source in checks.accepted_sources(orchestration.tool_results(trace_id), sid):
                    if source["kind"] == "web":
                        lines.append(f'NOTE {source["id"]} | The guide calls the business plan the foundation of a '
                                     f'business | "{source["quotes"][0]}"')
                    else:
                        passage = source["passages"][0]
                        lines.append(f'NOTE {source["id"]} p.{passage["page"]} | Consultants are told not to overstate '
                                     f'what AI agents can do | "{passage["quote"]}"')
                check = use("check_evidence_notes", checks.check_evidence_notes, lines="\n".join(lines))
        assert check["ok"], check
        return "\n".join(lines)

    monkeypatch.setattr(orchestration.subagent_runner, "run_agent_turn", member)
    squad = orchestration.squad_registry.get_squad("research-squad")
    trace = f"tr_{uuid.uuid4().hex}"
    run = SimpleNamespace(trace_id=trace, primary_id=squad["primary_agent"], squad_id="research-squad",
                          request=SimpleNamespace(user_query="Research tr_x", parameters={}),
                          add_step=lambda *args, **kwargs: None)
    state = _LeadState(run, squad, LeadPattern.pipeline_for(squad))
    LeadPattern.load_topic_plan(state)
    pattern = LeadPattern()

    def decide(st):
        text = LeadPattern.topic_plan_lead_section(st)
        lead_views.append(text)
        found = re.search(r'next: ([\w-]+): "([^"]+)"', text)
        if found is None:
            assert "Every subtopic is done or a gap: finish now" in text
            return {"action": "finish", "agent": "none", "task": "", "expected_output": "", "outcome": "complete"}
        return {"action": "delegate", "agent": found.group(1), "task": found.group(2),
                "expected_output": "The checked lines.", "outcome": "none"}

    for name, value in (("_decide", decide), ("_check_cancel", lambda st: None), ("_task_event", lambda *a: None),
                        ("_record_handoff", lambda *a: None), ("_artifact_mark", lambda *a: 0),
                        ("_post_context", lambda *a, **k: None),
                        ("_chat", lambda st, messages, schema=None, **k: (
                            "S1.2 found nothing usable in two web tasks and is a gap.", 10))):
        monkeypatch.setattr(pattern, name, value)
    try:
        status, answer = pattern._run_cycles(state)
    finally:
        orchestration.TOOL_EVIDENCE.pop(trace, None)
        web_tools._doc_cache.clear()

    assert [(task["agent"], task["task"], task["status"]) for task in state.tasks] == [
        (WEB, "Research S1.1 on the web.", "done"),
        (PDFR, "Read the PDFs for S1.1.", "done"),
        (NOTES, "Summarize the evidence for S1.1.", "done"),
        (WEB, "Research S1.2 on the web.", "done"),
        (WEB, "Research S1.2 on the web; the planned searches found nothing usable, so search it your own way.", "done")]
    assert lead_views[0].startswith("PLAN REVIEW (built in code from Topic Explorer run tr_x;")
    # Novous ran S1.1's 3 planned calls + opened its 2 web candidates, and S1.2's 1 call, each as the Researcher's call.
    ends = [event for event in events if event[1] == "TOOL_CALL_END"]
    assert len(ends) == 6 and {event[2] for event in ends} == {WEB}
    web_prompt = prompts[0][1]
    # The opened pages yielded no passages here (the stubbed search returns no page text), so the Researcher
    # falls back to searching itself and writing WEB RESULTS; the suggested start page is still shown.
    assert "Searches Novous ran for you just now" in web_prompt and f"- {START_PAGE} (SBA start page)" in web_prompt
    notes_prompt = next(prompt for agent, prompt in prompts if agent == NOTES)
    assert "Input from the previous step" not in notes_prompt and f"W1 {ARTICLE} | Write your business plan" in notes_prompt
    saved = [path.relative_to(tmp_path).as_posix() for path in (tmp_path / "research_pdfs").rglob("*.pdf")]
    assert len(saved) == 1 and saved[0].endswith("/S1.1_ai-guidance-for-consultants.pdf")  # the scan was not saved
    assert status == "success" and answer == state.research_report
    assert answer.startswith("RESEARCH REPORT: AI agent consultation business\nFrom Topic Explorer run tr_x.")
    assert "ABSTRACT\nS1.2 found nothing usable in two web tasks and is a gap." in answer
    assert f"(Write your business plan, {ARTICLE})" in answer and f"(AI guidance for consultants, {FOUND_PDF}, p.2)" in answer
    assert f"[S1.1 W1] Write your business plan. {ARTICLE}" in answer
    assert f"[S1.1 D1] AI guidance for consultants. {FOUND_PDF} (saved: {saved[0]})" in answer
    assert ("S1.2 Ai Agent Consulting Pricing (\"AI agent consulting pricing\")\n"
            "  [empty] Web Researcher: no page about the subtopic was found.\n"
            "  [empty] Evidence Summarizer: nothing to summarize (no source was accepted).") in answer
    assert "PDFs: 2 read" not in answer and "1 not readable" in answer


# --- Live run 3: the members' turns ------------------------------------------------------------

def _scripted_agent(monkeypatch, replies, tools):
    """A Web Researcher whose model replies are scripted (a dict is a call to a tool)."""
    from core_engine import logic_core_engine
    from core_engine.logic_core_engine import Agent
    from core_engine.schemas_core_engine import AgentProfile
    calls = []

    def chat(**kwargs):
        calls.append(kwargs)
        reply = replies.pop(0)
        return {"message": {"role": "assistant", "content": reply if isinstance(reply, str) else json.dumps(reply)},
                "prompt_eval_count": 900, "eval_count": 40}
    monkeypatch.setattr(logic_core_engine, "serialized_ollama_chat", chat)
    profile = AgentProfile(id=WEB, name="Web Researcher", mode="agent", system_prompt="You research.",
                           tools=[tool.__name__ for tool in tools],
                           extras={"require_tool_call": True, "tool_reminder": "Check your lines."})
    agent = Agent(model="any", tools=tools, profile=profile)
    agent.required_tool_names = {"check_web_results"}
    return agent, calls


def test_a_reply_while_the_check_still_refuses_is_sent_back_with_its_problems(monkeypatch):
    # Live run 3: the Web Researcher checked once, got four problems, opened one more page and replied without
    # checking again, so nothing was accepted. A reply while the last check said ok: false is sent back, and the
    # correction repeats the check's problems (live run 4: mistral-nemo lost sight of them after another call).
    verdicts = [{"ok": False, "problems": ["W1: you did not read it."]}, {"ok": True, "problems": []}]

    def check_web_results(lines: str) -> str:
        """Check the lines."""
        return json.dumps(verdicts.pop(0))
    call = {"name": "check_web_results", "arguments": {"lines": "WEB RESULTS S1.1"}}
    agent, calls = _scripted_agent(monkeypatch, [call, "My lines.", call, "WEB RESULTS S1.1"], [check_web_results])
    assert agent.think("Research S1.1 on the web.") == "WEB RESULTS S1.1"
    correction = [m["content"] for m in calls[2]["messages"] if m["role"] == "user"][-1]
    assert correction.startswith("check_web_results has not accepted your lines yet: its last answer was ok: false.")
    assert "Its problems:\n- W1: you did not read it." in correction
    assert correction.endswith("[Reminder] Check your lines.")
    assert agent.failures["check_not_accepted"] == 1 and not agent.missed_required_tool


def test_replies_while_the_check_refuses_are_sent_back_up_to_the_limit(monkeypatch):
    # Live run 4: one correction a turn was not enough; the turn ended after 6 of its 20 rounds. Up to
    # MAX_CHECK_CORRECTIONS replies are sent back; the next one ends the turn (the research flow fails the task).
    from core_engine.logic_core_engine import Agent

    limit = Agent.MAX_CHECK_CORRECTIONS
    verdicts = [{"ok": False, "problems": ["x"]} for _ in range(limit + 1)]

    def check_web_results(lines: str) -> str:
        """Check the lines."""
        return json.dumps(verdicts.pop(0))
    call = {"name": "check_web_results", "arguments": {"lines": "WEB RESULTS S1.1"}}
    replies = [call, "Mine."] * limit + [call, "Still mine."]
    agent, calls = _scripted_agent(monkeypatch, replies, [check_web_results])
    agent.max_tool_rounds = 20
    assert agent.think("Research S1.1 on the web.") == "Still mine."
    assert agent.failures["check_not_accepted"] == limit and not agent.missed_required_tool


def test_a_model_without_tool_support_calls_tools_in_text(monkeypatch):
    # gemma3:12b (the user's choice for the Web Researcher after live run 4): Ollama refuses a request with tools,
    # and its chat template drops "tool" messages. The request is sent again without tools, the model is told to
    # write calls as JSON, and each result comes back as a user message.
    from core_engine import logic_core_engine
    from core_engine.logic_core_engine import Agent

    monkeypatch.setattr(Agent, "_TEXT_TOOL_MODELS", set())

    def check_web_results(lines: str) -> str:
        """Check the lines."""
        return json.dumps({"ok": True, "problems": []})
    replies = [{"name": "check_web_results", "arguments": {"lines": "WEB RESULTS S1.1"}}, "WEB RESULTS S1.1"]
    agent, _ = _scripted_agent(monkeypatch, list(replies), [check_web_results])
    sent = []

    def chat(**kwargs):
        sent.append(kwargs)
        if "tools" in kwargs:
            raise RuntimeError("registry.ollama.ai/library/gemma3:12b does not support tools (status code: 400)")
        reply = replies.pop(0)
        return {"message": {"role": "assistant", "content": reply if isinstance(reply, str) else json.dumps(reply)},
                "prompt_eval_count": 900, "eval_count": 40}
    monkeypatch.setattr(logic_core_engine, "serialized_ollama_chat", chat)
    assert agent.think("Research S1.1 on the web.") == "WEB RESULTS S1.1"
    assert ["tools" in kwargs for kwargs in sent] == [True, False, False], "refused once, then no tools"
    assert Agent.TEXT_TOOL_INSTRUCTION in agent.messages[0]["content"]
    result = [m for m in agent.messages if m.get("name") == "check_web_results"][0]
    assert result["role"] == "user" and result["content"].startswith("Result of check_web_results:\n")


def test_a_wrong_argument_name_is_told_the_tools_real_arguments(monkeypatch):
    # Live run 3: mistral-nemo called find_in_page with query instead of terms, twice.
    def find_in_page(url: str, terms: str) -> str:
        """Find words in a page."""
        return "found"
    call = {"name": "find_in_page", "arguments": {"query": "AI agents", "url": "https://example.org"}}
    agent, calls = _scripted_agent(monkeypatch, [call, "done"], [find_in_page])
    agent.require_tool_call = False
    assert agent.think("Go.") == "done"
    tool_reply = [m["content"] for m in calls[1]["messages"] if m["role"] == "tool"][-1]
    assert tool_reply == ("Error executing tool 'find_in_page': missing a required argument: 'terms'. Its arguments "
                          "are: url, terms; you sent: query, url.")
