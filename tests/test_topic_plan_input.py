"""Phase 2: the Research Squad receives Topic Explorer's TOPIC PLAN (orchestration/logic_topic_plan.py).

The plan is read back from its text (build_topic_plan.parse), loaded from a run, the Manager's handoff or the
request, and its discovery member gets the subtopics the Lead names, with their exact calls and URLs."""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from novous_steps.interface_novous_steps import StepInput, ToolResult, parse_topic_plan
from novous_steps.steps import build_topic_plan as step
from orchestration import logic_orchestration as orchestration
from orchestration import logic_topic_plan as topic_plans
from orchestration.logic_manager import ManagerPattern
from orchestration.logic_orchestration import LEAD_NOVOUS_STEPS, LeadPattern, MicroAgentsHost, _LeadState
from squads.interface_squads import normalize_pipeline, validate_pipeline
from tools import topic_sources

ROOT = Path(__file__).resolve().parents[1]
RESEARCH = ROOT / "library" / "squads" / "research-squad"
LIVE_PLAN = (Path(__file__).parent / "data" / "topic_plan_tr_222d.txt").read_text(encoding="utf-8")
LIVE_RUN = "tr_222d694da567463081e1e376b174123a"
TOPIC = "solar batterys for homes"
BREAKDOWN = """TOPIC: solar batteries for homes
ANCHOR: home solar battery
READING 1: Buying a battery for a home solar system
SUB 1.1: costs and savings | business | home solar battery cost savings
SUB 1.2: technical reports | engineering | home solar battery engineering report
READING 2: Research on how home solar batteries perform
SUB 2.1: lifespan studies | academic | home solar battery lifespan study
TERMS: residential energy storage; home battery storage
EXCLUDE: car batteries"""
CHOICES = """S1.1: site:biz.example, search:general
S1.2: lookup:ntrs, site:new.example
S2.1: lookup:scholar"""
LIST = {
    "categories": {"business": "markets and services", "engineering": "engineering reports",
                   "academic": "research papers"},
    "exclude_domains": ["blocked.example"],
    "sources": [
        {"id": "site:biz.example", "type": "site", "domain": "biz.example", "categories": ["business"], "pdf": True,
         "about": "Business guides", "search_url": "https://biz.example/search?q={q}",
         "start_urls": ["https://biz.example/guides"], "checked": "2026-12-10"},
        {"id": "search:general", "categories": ["business", "academic"]},
        {"id": "lookup:ntrs", "categories": ["engineering"]},
        {"id": "site:new.example", "type": "site", "domain": "new.example", "categories": ["engineering"],
         "about": "Added by hand", "start_urls": ["https://new.example/reports"]},
        {"id": "lookup:scholar", "categories": ["academic"]},
    ],
}


@pytest.fixture
def built(monkeypatch, tmp_path):
    """A plan build_topic_plan wrote from accepted tool results, as text."""
    path = tmp_path / "topic_sources.json"
    path.write_text(json.dumps(LIST), encoding="utf-8")
    monkeypatch.setattr(topic_sources, "CATALOG_PATH", path)
    lookup = ToolResult("factual_lookup", json.dumps({"query": "home solar battery", "source": "wikipedia", "results": [
        {"title": "Home energy storage", "url": "https://en.wikipedia.org/wiki/Home_energy_storage"}]}),
        json.dumps({"query": "home solar battery", "source": "wikipedia"}), "agent")
    results = (lookup, ToolResult("check_topic_breakdown", topic_sources.check_topic_breakdown(TOPIC, BREAKDOWN)),
               ToolResult("choose_topic_sources", topic_sources.choose_topic_sources(CHOICES)))
    out = step.run(StepInput(task="Build the topic plan.", tool_results=results))
    assert out.ok, out.message
    return out.text


def _search(term, status="results", agent="discovery-agent", search="general"):
    content = {"results": [{"url": "https://x.example"}] if status == "results" else [],
               "primary_search": {"status": status}}
    return ToolResult("internet_Search_URL_finder", json.dumps(content),
                      json.dumps({"search_term": term, "search": search}), agent)


# --- Reading a plan back ---------------------------------------------------------------------------

def test_parse_reads_back_everything_build_wrote(built):
    plan = parse_topic_plan(built)
    assert (plan["topic"], plan["anchor"]) == ("solar batteries for homes", "home solar battery")
    assert [r["id"] for r in plan["readings"]] == ["R1", "R2"]
    assert plan["terms"] == ["residential energy storage", "home battery storage"]
    assert plan["exclude"] == ["car batteries"] and plan["never_use"] == ["blocked.example"]
    assert plan["background"] == {"url": "https://en.wikipedia.org/wiki/Home_energy_storage",
                                  "title": "Home energy storage"}
    subs = {sub["id"]: sub for sub in plan["subtopics"]}
    assert list(subs) == ["S1.1", "S1.2", "S2.1"]
    assert (subs["S1.2"]["category"], subs["S1.2"]["reading"], subs["S1.2"]["title"]) == (
        "engineering", "R1", "technical reports")
    assert subs["S1.1"]["sources"] == ["site:biz.example", "search:general"]
    assert subs["S1.1"]["pdf"] == ["site:biz.example"]
    # The calls are exactly the ones build() wrote, with their arguments.
    for sub in plan["subtopics"]:
        expected = [call for source in sub["sources"]
                    for call in step.assignments(source, sub["phrase"], source in sub["pdf"])]
        assert [(c["source"], c["tool"], c["args"]) for c in sub["calls"]] == [
            (c["source"], c["tool"], c["args"]) for c in expected]
        assert all(f"- {c['source']}: {c['text']}" in built for c in sub["calls"])
    assert [u["url"] for u in subs["S1.1"]["urls"]] == [
        "https://biz.example/search?q=home+solar+battery+cost+savings", "https://biz.example/guides"]
    assert subs["S2.1"]["urls"] == []
    assert plan["about"]["site:biz.example"] == "Business guides (PDF; checked 2026-12-10)"


def test_parse_reads_the_live_plan():
    plan = parse_topic_plan(LIVE_PLAN)
    assert plan["topic"] == "AI agent consultation business"
    assert [sub["id"] for sub in plan["subtopics"]] == ["S1.1", "S1.2", "S1.3", "S2.1", "S2.2", "S2.3"]
    assert topic_plans.calls_total(plan) == 24
    assert len(plan["urls"]) + (1 if plan["background"] else 0) == 9
    assert plan["never_use"] == ["reuters.com"]
    for sub in plan["subtopics"]:
        assert all(call["text"] in LIVE_PLAN for call in sub["calls"])
        assert sub["urls"] and all(item["url"] in LIVE_PLAN for item in sub["urls"])
    first = plan["subtopics"][0]["calls"][3]
    assert first["args"] == {"search_term": "AI agent consultation business model filetype:pdf site:ftc.gov",
                             "search": "general", "max_results": "6"}


def test_a_plan_without_full_detail_rebuilds_its_calls():
    """A cut text (the Manager hands on 3,000 characters) keeps the head: its calls are rebuilt as build() made them."""
    head = LIVE_PLAN.split(step.DETAIL_TITLE)[0]
    whole, cut = parse_topic_plan(LIVE_PLAN), parse_topic_plan(head)
    assert [s["id"] for s in cut["subtopics"]] == [s["id"] for s in whole["subtopics"]]
    assert [[c["text"] for c in s["calls"]] for s in cut["subtopics"]] == [
        [c["text"] for c in s["calls"]] for s in whole["subtopics"]]
    assert cut["background"] == whole["background"] and cut["urls"]


@pytest.mark.parametrize("text", ["", "hello", "## Final Answer\n### TOPIC PLAN: x | anchor: y\n1. **S1.1 [a] \"b\"**",
                                  "TOPIC PLAN: x | anchor: y\nReadings: R1 z"])
def test_text_without_a_plan_is_not_one(text):
    assert parse_topic_plan(text) is None


# --- Coverage and picking a task's subtopics ----------------------------------------------------------

def test_coverage_counts_completed_searches_of_the_member_only():
    plan = parse_topic_plan(LIVE_PLAN)
    sub = plan["subtopics"][0]
    terms = [call["args"]["search_term"] for call in sub["calls"]]
    found = topic_plans.searches([
        _search(terms[0]),
        _search(terms[1].upper(), status="no_results"),        # case and spacing do not matter
        _search(terms[2], status="error"),                      # a failed search is run again
        _search(terms[3], agent="extraction-agent"),            # another member's search
    ], "discovery-agent")
    cover = topic_plans.coverage(plan, {"T1": found})
    assert cover["S1.1"] == {"done": ["T1", "T1", "", ""], "tasks": ["T1"]}
    assert cover["S1.2"]["done"] == ["", "", "", ""]
    lookup = ToolResult("factual_lookup", json.dumps({"results": []}), json.dumps({"query": "q", "source": "pmc"}), "a")
    assert topic_plans.searches([lookup], "a") == [{"tool": "factual_lookup", "term": "q", "where": "pmc"}]


def test_pick_uses_named_ids_then_the_whole_plan_then_what_fits():
    plan = parse_topic_plan(LIVE_PLAN)
    empty = topic_plans.coverage(plan, {})
    named = topic_plans.task_ids("Search s2.1, S1.3 and S9.9 from the topic plan.", plan)
    assert named == ["S1.3", "S2.1"]
    assert topic_plans.pick(plan, named, empty, 4) == (["S1.3", "S2.1"], "named in your task")  # the Lead decides
    assert topic_plans.pick(plan, [], empty, 24) == ([s["id"] for s in plan["subtopics"]], "the whole plan")
    assert topic_plans.pick(plan, [], empty, 8)[0] == ["S1.1", "S1.2"]
    assert topic_plans.pick(plan, [], empty, 2)[0] == ["S1.1"]  # always at least one subtopic
    searched = [{"tool": "internet_Search_URL_finder", "term": c["args"]["search_term"].lower(), "where": ""}
                for s in plan["subtopics"][:2] for c in s["calls"]]
    assert topic_plans.pick(plan, [], topic_plans.coverage(plan, {"T1": searched}), 8)[0] == ["S1.3", "S2.1"]
    everything = [{"tool": "internet_Search_URL_finder", "term": c["args"]["search_term"].lower(), "where": ""}
                  for s in plan["subtopics"] for c in s["calls"]]
    assert topic_plans.pick(plan, [], topic_plans.coverage(plan, {"T1": everything}), 8) == (
        [], "every subtopic was already searched")


def test_sections_show_the_lead_the_size_and_the_member_its_exact_calls():
    plan = parse_topic_plan(LIVE_PLAN)
    sub = plan["subtopics"][0]
    done = [{"tool": "internet_Search_URL_finder", "term": sub["calls"][0]["args"]["search_term"].lower(), "where": ""}]
    cover = topic_plans.coverage(plan, {"T1": done})
    lead = topic_plans.lead_section(plan, cover, 8, "discovery-agent", f"Topic Explorer run {LIVE_RUN}")
    assert "6 subtopics, 24 exact calls, 9 suggested URLs" in lead
    assert "about 8 calls, so the whole plan needs about 3 discovery-agent tasks" in lead
    assert '- S1.1 [business] "AI agent consultation business model" (R1: business model analysis): 1/4, searched in T1' in lead
    assert "Not fully searched yet: S1.1, S1.2, S1.3, S2.1, S2.2, S2.3." in lead
    member = topic_plans.member_section(plan, ["S1.1"], "named in your task", cover, "x")
    assert f"  - {sub['calls'][0]['text']}   [already run in T1; do not repeat]" in member
    assert f"  - {sub['calls'][1]['text']}\n" in member
    assert "  - https://www.sba.gov/business-guide (sba.gov start page)" in member
    assert "Never use: reuters.com" in member and "S1.2" not in member


# --- Loading a plan --------------------------------------------------------------------------------

def _archive(monkeypatch, runs):
    monkeypatch.setattr(topic_plans.telemetry_suite, "read_result", lambda run_id: runs.get(run_id))
    monkeypatch.setattr(topic_plans.telemetry_suite, "run_info", lambda run_id: None)


def _run(squad="topic-explorer", status="success", agent="build-topic-plan", text=LIVE_PLAN):
    return {"squad_id": squad, "status": status, "result_payload": {"last_work": {"agent": agent, "text": text}}}


def test_only_a_successful_topic_explorer_run_with_a_built_plan_loads(monkeypatch):
    other = "tr_" + "1" * 32
    _archive(monkeypatch, {LIVE_RUN: _run(), other: _run(squad="research-squad")})
    plan, problem = topic_plans.load_from_run(LIVE_RUN)
    assert problem == "" and plan["run_id"] == LIVE_RUN and len(plan["subtopics"]) == 6
    assert "is a research-squad run, not a Topic Explorer run" in topic_plans.load_from_run(other)[1]
    assert "not in the run archive" in topic_plans.load_from_run("tr_" + "2" * 32)[1]
    _archive(monkeypatch, {LIVE_RUN: _run(status="incomplete")})
    assert "did not succeed (status incomplete)" in topic_plans.load_from_run(LIVE_RUN)[1]
    _archive(monkeypatch, {LIVE_RUN: _run(agent="source-planner-agent")})
    assert "did not end with a built topic plan" in topic_plans.load_from_run(LIVE_RUN)[1]


def test_resolve_prefers_the_handoff_then_the_picker_then_the_request(monkeypatch, built):
    _archive(monkeypatch, {LIVE_RUN: _run()})
    monkeypatch.setattr(topic_plans.artifact_manager, "text", lambda artifact_id: built)
    handoff = {"input_artifact_id": "tr_x.A1", "input_from": "T1, topic-explorer"}
    plan, source, _ = topic_plans.resolve(f"Research {LIVE_RUN}", {"topic_plan_run": LIVE_RUN}, handoff)
    assert plan["topic"] == "solar batteries for homes" and source == "the Manager's handoff from T1, topic-explorer"
    plan, source, _ = topic_plans.resolve("Research it", {"topic_plan_run": LIVE_RUN}, {})
    assert plan["run_id"] == LIVE_RUN and source == f"Topic Explorer run {LIVE_RUN}"
    assert topic_plans.resolve(f"Research {LIVE_RUN} please", {}, {})[0]["run_id"] == LIVE_RUN
    assert topic_plans.resolve(f"Use this:\n{built}", {}, {})[1] == "the TOPIC PLAN text in the request"
    assert topic_plans.resolve("Research home batteries", {}, {}) == (None, "", "")
    plan, source, problem = topic_plans.resolve("Research tr_" + "3" * 32, {}, {})
    assert plan is None and "not in the run archive" in problem


# --- The pipeline setting and the squad -------------------------------------------------------------

def test_topic_plan_calls_is_kept_and_checked():
    pipeline = normalize_pipeline({"nodes": [{"agent": "a", "topic_plan_calls": 8}, {"agent": "b"}],
                                   "edges": [["START", "a"], ["a", "a"], ["a", "b"], ["b", "FINISH"]]})
    assert pipeline["nodes"][0]["topic_plan_calls"] == 8
    assert validate_pipeline(pipeline, "lead", ["a", "b"]) == []
    pipeline["nodes"][1]["topic_plan_calls"] = 0
    errors = validate_pipeline(pipeline, "lead", ["a", "b"])
    assert "Node 'b': topic_plan_calls must be a whole number from 1 to 40." in errors
    assert "Only one node can receive the topic plan (topic_plan_calls): a, b." in errors
    assert "a Novous step cannot receive the topic plan" in " ".join(
        validate_pipeline(pipeline, "lead", ["a", "b"], step_ids=("a",)))


def test_the_research_squads_discovery_receives_the_plan():
    squad = json.loads((RESEARCH / "squad.json").read_text(encoding="utf-8"))
    pipeline = normalize_pipeline(squad["pipeline"])
    ids = MicroAgentsHost().definitions("research-squad")
    assert not validate_pipeline(pipeline, squad["lead"], squad["members"], ids, tuple(LEAD_NOVOUS_STEPS))
    nodes = {node["agent"]: node for node in pipeline["nodes"]}
    assert nodes["discovery-agent"]["topic_plan_calls"] == 8
    assert ["discovery-agent", "discovery-agent"] in pipeline["edges"]
    discovery = (RESEARCH / "discovery-agent.yaml").read_text(encoding="utf-8")
    assert "  - factual_lookup\n" in discovery and "Topic plan for this task" in discovery
    assert "Topic plan" in (RESEARCH / "research-squad-lead.md").read_text(encoding="utf-8")


# --- The engine: what the Lead and the members are given ----------------------------------------------

def _state(monkeypatch, plan, tasks, parameters=None):
    squad = json.loads((RESEARCH / "squad.json").read_text(encoding="utf-8"))
    pipeline = normalize_pipeline(squad["pipeline"])
    state = _LeadState.__new__(_LeadState)
    state.run = SimpleNamespace(trace_id="tr_test", request=SimpleNamespace(
        user_query=f"Research {LIVE_RUN}", parameters=parameters or {}))
    state.objective = state.run.request.user_query
    state.edges = [tuple(edge) for edge in pipeline["edges"]]
    state.nodes = {node["agent"]: node for node in pipeline["nodes"]}
    state.members = list(squad["members"])
    state.tools = {"discovery-agent": ["internet_Search_URL_finder", "scrape_urls"],
                   "extraction-agent": ["scrape_urls", "read_artifact"]}
    state.skills, state.results, state.result_artifacts, state.merged_inputs = {}, {}, {}, {}
    state.tasks = tasks
    state.topic_plan_member, state.topic_plan_budget = "discovery-agent", 8
    state.topic_plan, state.topic_plan_source, state.topic_plan_problem = plan, f"Topic Explorer run {LIVE_RUN}", ""
    monkeypatch.setattr(orchestration, "tool_results", lambda trace_id: ())
    return state


def test_discovery_gets_the_subtopics_the_lead_named(monkeypatch):
    plan = parse_topic_plan(LIVE_PLAN)
    task = {"id": "T1", "agent": "discovery-agent", "task": "Search S2.1 and S2.2 from the topic plan.",
            "expected_output": "sources", "status": "running"}
    state = _state(monkeypatch, plan, [task])
    sections = dict(LeadPattern.member_sections(state, task, None))
    section = sections["Topic plan for this task:"]
    assert "Your subtopics (named in your task): S2.1, S2.2" in section
    assert plan["subtopics"][3]["calls"][0]["text"] in section and "S1.1" not in section
    assert task["topic_subtopics"] == ["S2.1", "S2.2"]
    retry = {**task, "id": "T2", "retry_query": "AI agent consulting firms"}  # an automatic retry names its query
    assert "Topic plan for this task:" not in dict(LeadPattern.member_sections(state, retry, None))


def test_the_lead_sees_the_plan_and_a_load_problem(monkeypatch):
    state = _state(monkeypatch, parse_topic_plan(LIVE_PLAN), [])
    assert "6 subtopics, 24 exact calls" in LeadPattern.topic_plan_lead_section(state)
    state.topic_plan, state.topic_plan_problem = None, "Run tr_x is not in the run archive."
    assert LeadPattern.topic_plan_lead_section(state) == (
        "Not loaded: Run tr_x is not in the run archive. The squad works from the objective alone.")


def test_extraction_gets_every_discovery_result_in_a_row(monkeypatch):
    stored = []
    monkeypatch.setattr(orchestration, "store_artifact",
                        lambda text, **fields: stored.append(text) or {"artifact_id": "tr_test.A9"})
    tasks = [{"id": "T1", "agent": "discovery-agent", "status": "done", "topic_subtopics": ["S1.1", "S1.2"]},
             {"id": "T2", "agent": "discovery-agent", "status": "failed"},
             {"id": "T3", "agent": "discovery-agent", "status": "done", "topic_subtopics": ["S1.3"]}]
    extraction = {"id": "T4", "agent": "extraction-agent", "task": "Extract.", "expected_output": "", "status": "running"}
    state = _state(monkeypatch, parse_topic_plan(LIVE_PLAN), tasks + [extraction])
    state.results = {"T1": "sources for S1.1 " + "x" * 9000, "T2": "Failed", "T3": "sources for S1.3"}
    sections = dict(LeadPattern.member_sections(state, extraction, tasks[2]))
    merged = sections["Input from the previous steps (T1, T3, discovery-agent):"]
    assert merged.startswith("### T1 (S1.1, S1.2)\nsources for S1.1")
    assert 'call read_artifact with artifact_id "A9" and offset "8000"' in merged
    assert "### T3 (S1.3)\nsources for S1.3" in stored[0] and "Failed" not in stored[0]
    # One discovery result alone is handed on as before.
    state.tasks = [tasks[2], extraction]
    assert "Input from the previous step (T3, discovery-agent):" in dict(
        LeadPattern.member_sections(state, extraction, tasks[2]))


def test_coverage_counts_done_and_no_source_tasks_only(monkeypatch):
    plan = parse_topic_plan(LIVE_PLAN)
    term = plan["subtopics"][0]["calls"][0]["args"]["search_term"].lower()
    searched = [{"tool": "internet_Search_URL_finder", "term": term, "where": "general"}]
    tasks = [{"id": "T1", "agent": "discovery-agent", "status": "failed", "plan_searches": searched},
             {"id": "T2", "agent": "discovery-agent", "status": "failed", "search_retry_eligible": True,
              "plan_searches": searched}]
    state = _state(monkeypatch, plan, tasks)
    assert LeadPattern.topic_plan_coverage(state)["S1.1"]["done"][0] == "T2"
    state.tasks = tasks[:1]  # a checker failure: the member must search again
    assert LeadPattern.topic_plan_coverage(state)["S1.1"]["done"][0] == ""


# --- The Manager --------------------------------------------------------------------------------------

def test_the_manager_hands_a_named_plan_run_to_every_squad(monkeypatch):
    _archive(monkeypatch, {LIVE_RUN: _run()})
    posted = []
    monkeypatch.setattr("orchestration.logic_manager.squad_scratchpad.post", lambda *args: posted.append(args))
    monkeypatch.setattr("orchestration.logic_manager.squad_registry.get_squad", lambda squad_id: {
        "pipeline": {"nodes": [{"agent": "discovery-agent", "topic_plan_calls": 8}]}} if squad_id == "research-squad"
        else {"pipeline": {"nodes": [{"agent": "x"}]}})
    state = SimpleNamespace(members=["topic-explorer", "research-squad"], run=SimpleNamespace(
        trace_id="tr_m", request=SimpleNamespace(user_query=f"Research {LIVE_RUN}", parameters={"other": 1})))
    ManagerPattern._given_topic_plan(state)
    assert state.run.request.parameters == {"other": 1, "topic_plan_run": LIVE_RUN}
    assert state.topic_plan_note.startswith(f"Topic plan given: Topic Explorer run {LIVE_RUN}, topic "
                                            "\"AI agent consultation business\", 6 subtopics, 24 exact calls.")
    assert "research-squad starts from it, so Topic Explorer is not needed" in state.topic_plan_note
    bad = SimpleNamespace(members=[], run=SimpleNamespace(trace_id="tr_m", request=SimpleNamespace(
        user_query="Research it", parameters={"topic_plan_run": "tr_" + "4" * 32})))
    ManagerPattern._given_topic_plan(bad)
    assert bad.run.request.parameters == {} and "cannot be used" in bad.topic_plan_note


# --- Lessons from the first live run (2026-12-10) ------------------------------------------------------

def _blocked(state, task, tried_terms):
    evidence = tuple(_search(term, status="no_results") for term in tried_terms)
    task["plan_searches"] = topic_plans.searches(evidence, "discovery-agent")
    error = orchestration.MemberBlocked("BLOCKED: NO_USABLE_SOURCES\nnothing found")
    return LeadPattern._plan_calls_check(state, task, error, evidence)


def test_no_usable_sources_needs_every_planned_call_tried(monkeypatch):
    """Live: discovery ran 1 of its 8 calls, then reported no usable sources."""
    plan = parse_topic_plan(LIVE_PLAN)
    terms = [c["args"]["search_term"] for s in plan["subtopics"][:2] for c in s["calls"]]
    task = {"id": "T1", "agent": "discovery-agent", "status": "failed", "topic_subtopics": ["S1.1", "S1.2"]}
    state = _state(monkeypatch, plan, [task])
    error = _blocked(state, task, terms[:1])
    assert isinstance(error, RuntimeError) and not isinstance(error, orchestration.MemberBlocked)
    assert "did not run 7 of their 8 planned calls" in str(error)
    assert plan["subtopics"][1]["calls"][3]["text"] in str(error) and terms[0] not in str(error)
    assert task["plan_counted"] and task["search_retry_eligible"] is False
    # The call it ran counts: the next task is told not to repeat it.
    assert LeadPattern.topic_plan_coverage(state)["S1.1"]["done"] == ["T1", "", "", ""]
    task2 = {"id": "T2", "agent": "discovery-agent", "status": "failed", "topic_subtopics": ["S1.1", "S1.2"]}
    state.tasks.append(task2)
    error = _blocked(state, task2, terms[1:])
    assert isinstance(error, orchestration.MemberBlocked)  # every call tried: a real "no usable sources"


def test_the_reworded_retry_waits_until_the_plan_is_searched(monkeypatch):
    plan = parse_topic_plan(LIVE_PLAN)
    task = {"id": "T1", "agent": "discovery-agent", "status": "failed", "topic_subtopics": ["S1.1"],
            "search_retry_eligible": True, "plan_counted": True, "search_queries": ["x"],
            "plan_searches": [{"tool": "internet_Search_URL_finder", "term": c["args"]["search_term"].lower(), "where": ""}
                              for c in plan["subtopics"][0]["calls"]]}
    state = _state(monkeypatch, plan, [task])
    state.search_retries, state.position = {}, "START"
    assert LeadPattern()._search_retry(state) == (None, "")
    assert state.search_retries == {}  # no rephrasing was started


def test_the_lead_is_told_not_to_finish_with_subtopics_and_tasks_left(monkeypatch):
    plan = parse_topic_plan(LIVE_PLAN)
    task = {"id": "T1", "agent": "discovery-agent", "status": "failed"}
    state = _state(monkeypatch, plan, [task])
    text = LeadPattern.topic_plan_lead_section(state)
    assert "discovery-agent has used 1 of its 8 tasks: do not finish while subtopics are not searched" in text


def test_a_plan_from_the_handoff_replaces_the_managers_summary_for_every_task(monkeypatch):
    plan = parse_topic_plan(LIVE_PLAN)
    retry = {"id": "T2", "agent": "discovery-agent", "task": "Search this exact phrase: x", "expected_output": "",
             "status": "running", "retry_query": "x"}
    state = _state(monkeypatch, plan, [retry], parameters={"manager": {"input": "## Final Answer ...",
                                                                       "input_from": "T1, topic-explorer"}})
    state.topic_plan_source = "the Manager's handoff from T1, topic-explorer"
    names = [name for name, _ in LeadPattern.member_sections(state, retry, None)]
    assert not any(name.startswith("Input from the previous squad") for name in names)
    state.topic_plan_source = f"Topic Explorer run {LIVE_RUN}"  # a picked run: the Manager's input stays
    names = [name for name, _ in LeadPattern.member_sections(state, retry, None)]
    assert any(name.startswith("Input from the previous squad") for name in names)
