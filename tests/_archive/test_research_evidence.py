import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from micro_agents import logic_micro_agents as micro
from micro_agents.micro_tools.evidence import check_links, verify_quotes
from micro_agents.micro_tools.tool_calls import check_page_results, check_search_results
from micro_agents.schemas_micro_agents import MicroAgentDef, MicroResult, ToolContext
from novous_steps.interface_novous_steps import ToolResult
from squads.interface_squads import normalize_pipeline, validate_pipeline
from squads.schemas_squads import PipelineDraft
from orchestration import logic_orchestration as orchestration
from orchestration.logic_orchestration import LeadPattern, MemberBlocked, MicroAgentsHost, _LeadState
from orchestration.interface_orchestration import skills_host
from skill_verifier.logic_skill_verifier import run_case
from squad_skills.interface_squad_skills import check_call


SQUAD = Path(__file__).resolve().parents[1] / "library" / "squads" / "research-squad"
# The checkers and the query rephraser the Research Squad used before its redesign (phase 3 of
# RESEARCH_SQUAD_REDESIGN_PLAN.md): kept in _retired/, they still test the micro agent features.
RETIRED_MICRO = SQUAD / "_retired" / "micro"


def _retired(micro_id):
    definition, problems, _ = micro.validate(micro.parse((RETIRED_MICRO / f"{micro_id}.yaml").read_text()))
    assert not problems
    return definition


def _use_retired_rephraser(monkeypatch):
    """The engine's automatic search retry finds the retired rephraser, as a squad that still uses one would."""
    host = orchestration.micro_host
    retired = micro.load_all([RETIRED_MICRO], host.tool_exists, host.skill_check)
    known = orchestration.micro_host.definitions
    monkeypatch.setattr(orchestration.micro_host, "definitions", lambda squad_id=None: {**known(squad_id), **retired})


def _result(tool, content):
    return ToolResult(tool, json.dumps(content), "{}", "agent")


def test_search_and_page_checks_require_real_successful_results():
    empty = ToolContext()
    assert json.loads(check_search_results(empty))["error"]
    assert json.loads(check_page_results(empty))["error"]
    failed = ToolContext(turn=[
        _result("internet_Search_URL_finder", {"results": [], "error": "failed"}),
        _result("scrape_urls", {"pages": [], "failed": [{"url": "https://example.org"}]}),
    ])
    assert json.loads(check_search_results(failed))["error"]
    assert json.loads(check_page_results(failed))["error"]
    good = ToolContext(turn=[
        _result("internet_Search_URL_finder", {"results": [{"url": "https://example.org"}]}),
        _result("scrape_urls", {"pages": [{"url": "https://example.org", "text": "source text"}]}),
    ])
    assert not json.loads(check_search_results(good))["error"]
    assert not json.loads(check_page_results(good))["error"]


def test_unverified_links_and_quotes_are_exposed_as_fail_when_fields():
    ctx = ToolContext(run=[_result("scrape_urls", {"url": "https://example.org", "text": "actual quotation"})])
    assert json.loads(check_links(ctx, "https://example.org https://invented.example"))["unverified"] == [
        "https://invented.example"
    ]
    assert json.loads(verify_quotes(ctx, '["actual quotation", "invented quotation"]'))["unsupported"] == [
        "invented quotation"
    ]


@pytest.mark.parametrize("status", ["unclear", "error"])
def test_strict_checkers_fail_closed_but_defaults_remain_advisory(monkeypatch, status):
    def fake_run(definition, *args):
        return MicroResult(definition.id, definition.name, role="checker", status=status,
                           items=[{"label": "work", "status": status, "reason": "not established",
                                   "problems": [], "quotes": []}])

    monkeypatch.setattr(micro, "run_micro", fake_run)
    advisory = MicroAgentDef(id="advisory", name="Advisory", role="checker")
    strict = MicroAgentDef(id="strict", name="Strict", role="checker", strict=True)
    assert micro.run_group([advisory], object(), "work").status == "pass"
    result = micro.run_group([strict], object(), "work")
    assert result.status == "fail"
    assert "not established" in result.problems[0]


def test_strict_checker_with_no_items_does_not_pass():
    class Host:
        def tool_spec(self, name):
            raise AssertionError("no tools expected")

    strict = MicroAgentDef(id="strict", name="Strict", role="checker", strict=True)
    result = micro.run_micro(strict, [], Host())
    assert result.status == "error"
    assert result.items[0]["reason"] == "nothing to check"


def test_strict_configuration_is_validated_and_round_trips():
    definition, problems, _ = micro.validate(
        {"id": "test", "name": "Test", "role": "checker", "focus": "Check evidence.", "strict": True}
    )
    assert not problems
    assert micro.parse(micro.to_yaml(definition))["strict"] is True
    assert MicroAgentsHost().detail(definition)["strict"] is True
    _, problems, _ = micro.validate(
        {"id": "test", "name": "Test", "role": "checker", "focus": "Check evidence.", "strict": "yes"}
    )
    assert "strict: true or false." in problems


def test_strict_checker_fails_when_automatic_tool_raises():
    class Host:
        default_model = "test"

        def tool_spec(self, name):
            return micro.micro_tool_spec(name)

        def ask_for(self, model):
            return lambda *args: pytest.fail("the checker must not run after a tool failure")

        def call_tool(self, name, args):
            raise RuntimeError("evidence unavailable")

    checker = MicroAgentDef(id="strict", name="Strict", role="checker", strict=True,
                            tools=["audit_tool_calls"], always_run=["audit_tool_calls"])
    result = micro.run_group([checker], Host(), "result")
    assert result.status == "fail"
    assert "evidence unavailable" in result.problems[0]


@pytest.mark.parametrize(
    ("checker", "turn", "work", "reason"),
    [
        ("research-search-check", [], "Found a source", "check_search_results"),
        ("research-search-check", [_result("internet_Search_URL_finder", {"results": [], "error": "failed"})],
         "Found a source", "check_search_results"),
        ("research-tool-check", [_result("scrape_urls", {"pages": [], "failed": []})],
         "Source retrieval failed", "check_page_results"),
        ("research-evidence-check", [], "Source: https://invented.example", "check_links"),
    ],
)
def test_squad_checkers_fail_before_model_on_missing_evidence(checker, turn, work, reason):
    class Host:
        default_model = "test"

        def tool_spec(self, name):
            return micro.micro_tool_spec(name)

        def ask_for(self, model):
            return lambda *args: pytest.fail("the model must not override a deterministic failure")

        def call_tool(self, name, args):
            return micro.call_micro_tool(name, args, ToolContext(turn=turn, run=turn))

    result = micro.run_group([_retired(checker)], Host(), work)
    assert result.status == "fail"
    assert reason in " ".join(result.problems)


def test_squad_routing_allows_retry_skip_and_bounded_followup():
    """One subtopic per task: after any member the Lead may send any member (the next subtopic, a retry, the PDFs
    or the summary) or finish; the Web Researcher has a task for each subtopic and its retry. While no task has
    succeeded the run is still at START, so START reaches every member and FINISH too: a failed member is skipped
    and the next member's work goes on, and a run whose every task failed still ends with its report."""
    squad = json.loads((SQUAD / "squad.json").read_text())
    pipeline = normalize_pipeline(squad["pipeline"])
    state = _LeadState.__new__(_LeadState)
    state.edges = [tuple(edge) for edge in pipeline["edges"]]
    state.nodes = {node["agent"]: node for node in pipeline["nodes"]}
    state.tasks = [{"agent": "discovery-agent", "status": "failed"}]
    state.position = "START"
    members = {"discovery-agent", "document-processing-agent", "analysis-agent"}
    assert set(state.allowed_next()) == members and state.finish_allowed()
    for member in members:
        state.position = member
        assert set(state.allowed_next()) == members and state.finish_allowed()
    state.position = "discovery-agent"
    limit = state.max_calls("discovery-agent")
    assert limit == 20
    state.tasks.extend([{"agent": "discovery-agent", "status": "failed"}] * (limit - 2))
    assert "discovery-agent" in state.allowed_next()
    state.tasks.append({"agent": "discovery-agent", "status": "failed"})
    assert "discovery-agent" not in state.allowed_next()


@pytest.mark.parametrize(("candidate", "expected"), [
    ("AI agent consulting services", "pass"),
    ("AI agent consultation business", "fail"),
])
def test_rephraser_worker_runs_skill_and_reports_blocked_query(candidate, expected):
    class Host:
        default_model = "test"
        tool_spec = staticmethod(MicroAgentsHost().tool_spec)
        skill_prompt = staticmethod(MicroAgentsHost.skill_prompt)

        def ask_for(self, model):
            return lambda *args: {
                "skill": "research-query-rephrase",
                "command": "rephrase_query",
                "args": {"topic": "AI agent consultation business", "candidate": candidate,
                         "strategy": "synonyms", "anchor": "AI agent", "previous_queries": "[]"},
            }

        def run_skill(self, micro_id, skills, commands, skill, command, args):
            result = run_case(skills_host.skill(skill), {"command": command, "args": args},
                              skills_host.execute, check_call)
            return json.dumps({"status": result.status, "result": result.line, "seconds": result.seconds})

    defn = _retired("research-query-rephraser")
    items = micro.split_items(defn, "", task="Rephrase the topic using synonyms.")
    result = micro.run_micro(defn, items, Host(), task="Rephrase the topic using synonyms.")
    assert result.status == expected
    assert ("RESULT: PASS" if expected == "pass" else "RESULT: BLOCKED") in result.items[0]["reason"]


def _search_call(query, status="no_results", exhausted=False):
    return ToolResult("internet_Search_URL_finder",
                      json.dumps({"primary_search": {"status": status, "budget_exhausted": exhausted}}),
                      json.dumps({"search_term": query}), "discovery-agent")


@pytest.mark.parametrize(("error", "status", "exhausted", "eligible"), [
    (MemberBlocked("BLOCKED: NO_USABLE_SOURCES no relevant pages"), "no_results", False, True),
    (MemberBlocked("BLOCKED: NO_USABLE_SOURCES no relevant pages"), "results", False, True),
    (MemberBlocked("BLOCKED: SEARCH_UNAVAILABLE timeout"), "error", False, False),
    (MemberBlocked("BLOCKED: NO_USABLE_SOURCES no results"), "incomplete", True, False),
    (RuntimeError("checker failed"), "results", False, False),
])
def test_retry_requires_blocked_completed_search(error, status, exhausted, eligible):
    task = {"agent": "discovery-agent"}
    assert LeadPattern._search_retry_evidence(task, error, [_search_call("first query", status, exhausted)]) is error
    assert task["search_retry_eligible"] is eligible
    assert task["search_queries"] == ["first query"]


def test_retry_must_search_the_proposed_query():
    task = {"agent": "discovery-agent", "retry_query": "new query"}
    error = LeadPattern._search_retry_evidence(task, None, [_search_call("other query")])
    assert "did not search the required query" in str(error)


def test_unconfigured_squad_does_not_retry():
    state = _LeadState.__new__(_LeadState)
    state.nodes = {"discovery-agent": {}}
    state.tasks = [{"agent": "discovery-agent", "search_retry_eligible": True}]
    state.search_retries = {}
    assert LeadPattern()._search_retry(state) == (None, "")


def test_retry_config_survives_pipeline_and_api_validation():
    pipeline = normalize_pipeline({"nodes": [{"agent": "discovery-agent", "search_retry_micro": "research-query-rephraser"}],
                                   "edges": [["START", "discovery-agent"], ["discovery-agent", "FINISH"]]})
    assert PipelineDraft(**pipeline).model_dump(exclude_none=True)["nodes"][0]["search_retry_micro"] == \
        "research-query-rephraser"
    ids = micro.load_all([RETIRED_MICRO])
    assert not validate_pipeline(pipeline, "lead", ["discovery-agent"], ids)
    pipeline["nodes"][0]["search_retry_micro"] = "missing"
    assert any("unknown search retry" in error for error in
               validate_pipeline(pipeline, "lead", ["discovery-agent"], ids))


def test_automatic_retry_runs_worker_and_hands_off_distinct_query(monkeypatch):
    topic = "AI agent consultation business"
    queries = ["AI agent consulting services", "AI agent consulting customer support",
               "AI agent consulting healthcare"]
    calls = []

    def ask_for(model):
        def ask(messages, schema):
            candidate = queries[len(calls)]
            calls.append(candidate)
            return {"skill": "research-query-rephrase", "command": "rephrase_query",
                    "args": {"topic": "wrong", "strategy": "wrong", "previous_queries": "[]",
                             "candidate": candidate, "anchor": "AI agent"}}
        return ask

    monkeypatch.setattr(orchestration.micro_host, "ask_for", ask_for)
    _use_retired_rephraser(monkeypatch)
    monkeypatch.setattr(orchestration.squad_scratchpad, "post", lambda *args, **kwargs: {})
    monkeypatch.setattr(orchestration.skills_host, "_folders_for_call",
                        lambda *args: pytest.fail("retry must not ask for run folders"))
    run = SimpleNamespace(trace_id="test-auto-retry", add_step=lambda *args, **kwargs: None)
    state = _LeadState.__new__(_LeadState)
    state.run, state.squad_id, state.objective = run, "research-squad", topic
    state.nodes = {"discovery-agent": {"max_calls": 4, "search_retry_micro": "research-query-rephraser"}}
    state.edges, state.position, state.search_retries = [("START", "discovery-agent")], "START", {}
    state.tasks = [{"agent": "discovery-agent", "search_retry_eligible": True, "search_queries": [topic]}]
    pattern = LeadPattern()
    for query in queries:
        decision, error = pattern._search_retry(state)
        assert not error
        assert decision["retry_query"] == query
        assert query in decision["task"]
        state.tasks.append({"agent": "discovery-agent", "search_retry_eligible": True, "search_queries": [query]})
    assert pattern._search_retry(state) == (None, "")
    recorded = [item for item in orchestration.tool_results(run.trace_id) if item.tool == "run_skill"]
    assert len(recorded) == 3
    assert json.loads(recorded[-1].args)["args"]["previous_queries"] == json.dumps([topic, *queries[:2]])
    assert json.loads(recorded[-1].args)["args"]["strategy"] == "industry"


def test_retry_worker_failure_is_explicit(monkeypatch):
    state = _LeadState.__new__(_LeadState)
    state.run = SimpleNamespace(trace_id="missing-worker")
    state.squad_id, state.objective = "research-squad", "topic"
    state.nodes = {"discovery-agent": {"max_calls": 4, "search_retry_micro": "missing"}}
    state.edges, state.position, state.search_retries = [("START", "discovery-agent")], "START", {}
    state.tasks = [{"agent": "discovery-agent", "search_retry_eligible": True, "search_queries": ["topic"]}]
    decision, error = LeadPattern()._search_retry(state)
    assert decision is None
    assert "missing" in error


def test_run_cycles_automatically_delegates_retry_before_lead(monkeypatch):
    state = _LeadState.__new__(_LeadState)
    state.run = SimpleNamespace(trace_id="cycles-retry", add_step=lambda *args, **kwargs: None)
    state.squad_id, state.objective = "research-squad", "AI agent consultation business"
    state.nodes = {"discovery-agent": {"max_calls": 4, "search_retry_micro": "research-query-rephraser"}}
    state.edges, state.position, state.search_retries = [("START", "discovery-agent")], "START", {}
    state.tasks = [{"agent": "discovery-agent", "search_retry_eligible": True,
                    "search_queries": [state.objective]}]
    state.limits, state.cycle, state.outcome, state.final_failed = {"max_cycles": 4, "run_timeout_s": 60}, 0, "", False
    state.elapsed = lambda: 0
    pattern = LeadPattern()
    monkeypatch.setattr(pattern, "_check_cancel", lambda state: None)
    monkeypatch.setattr(pattern, "_consolidate", lambda state: "result")
    monkeypatch.setattr(orchestration.squad_scratchpad, "post", lambda *args, **kwargs: {})
    _use_retired_rephraser(monkeypatch)
    monkeypatch.setattr(orchestration.micro_host, "ask_for", lambda model: lambda *args: {
        "skill": "research-query-rephrase", "command": "rephrase_query",
        "args": {"candidate": "AI agent advisory services", "anchor": "AI agent"}})
    delegated = []

    def delegate(state, decision):
        delegated.append(decision)
        state.tasks.append({"agent": decision["agent"], "search_retry_eligible": False})

    def decide(state):
        assert delegated, "the Lead should not decide before the automatic retry"
        return {"action": "finish", "outcome": "complete"}

    monkeypatch.setattr(pattern, "_delegate", delegate)
    monkeypatch.setattr(pattern, "_decide", decide)
    assert pattern._run_cycles(state) == ("success", "result")
    assert delegated[0]["retry_query"] == "AI agent advisory services"


def test_run_cycles_reports_worker_failure(monkeypatch):
    state = _LeadState.__new__(_LeadState)
    state.run = SimpleNamespace(trace_id="cycles-failure", add_step=lambda *args, **kwargs: None)
    state.squad_id, state.objective = "research-squad", "topic"
    state.nodes = {"discovery-agent": {"max_calls": 4, "search_retry_micro": "missing"}}
    state.edges, state.position, state.search_retries = [("START", "discovery-agent")], "START", {}
    state.tasks = [{"agent": "discovery-agent", "search_retry_eligible": True, "search_queries": ["topic"]}]
    state.limits, state.cycle, state.outcome, state.final_failed = {"max_cycles": 4, "run_timeout_s": 60}, 0, "", False
    state.elapsed = lambda: 0
    pattern = LeadPattern()
    monkeypatch.setattr(pattern, "_check_cancel", lambda state: None)
    monkeypatch.setattr(pattern, "_consolidate", lambda state: "result")
    monkeypatch.setattr(orchestration.squad_scratchpad, "post", lambda *args, **kwargs: {})
    status, answer = pattern._run_cycles(state)
    assert status == "incomplete"
    assert "Search retry stopped" in answer and "missing" in answer


def test_delegate_records_search_evidence_for_automatic_retry(monkeypatch):
    state = _LeadState.__new__(_LeadState)
    state.run = SimpleNamespace(trace_id="delegate-retry", add_step=lambda *args, **kwargs: None)
    state.nodes = {"discovery-agent": {"search_retry_micro": "research-query-rephraser"}}
    state.tasks, state.results, state.outputs, state.work_texts = [], {}, {}, {}
    state.position, state.cycle = "START", 1
    pattern = LeadPattern()
    evidence = []
    monkeypatch.setattr(orchestration, "tool_results", lambda trace: tuple(evidence))
    monkeypatch.setattr(orchestration.telemetry_bus, "last_sequence", lambda trace: 0)
    monkeypatch.setattr(orchestration.squad_scratchpad, "post", lambda *args, **kwargs: {"id": "test", "seq": 0})
    monkeypatch.setattr(pattern, "_prepare_task", lambda *args: None)
    monkeypatch.setattr(pattern, "_task_event", lambda *args: None)
    monkeypatch.setattr(pattern, "_artifact_mark", lambda *args: 0)
    monkeypatch.setattr(pattern, "_task_notes", lambda *args: "")
    monkeypatch.setattr(pattern, "_record_handoff", lambda *args: None)

    def run_task(state, task, previous):
        evidence.append(_search_call("first query"))
        return None, MemberBlocked("BLOCKED: NO_USABLE_SOURCES no relevant pages")

    monkeypatch.setattr(pattern, "_run_task", run_task)
    pattern._delegate(state, {"agent": "discovery-agent", "task": "Search", "expected_output": "Sources"})
    assert state.tasks[0]["status"] == "failed"
    assert state.tasks[0]["search_retry_eligible"] is True
    assert state.tasks[0]["search_queries"] == ["first query"]
