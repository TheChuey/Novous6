import json
import threading
import time

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from agent_diagnostics import interface_agent_diagnostics as interface
from agent_diagnostics import logic_agent_diagnostics as logic
from agent_diagnostics.schemas_agent_diagnostics import AgentContract, DiagnosticCase, DiagnosticSelection, Evidence, Fixture, ModelCheck, SuggestionRefinement
from core_engine.interface_core_engine import Agent, AgentProfile
from micro_agents.interface_micro_agents import MicroAgentDef


def case(**changes):
    values = {"kind": "subagent", "agent_id": "example", "task": "Find the answer"}
    values.update(changes)
    return DiagnosticCase(**values)


def test_simulated_subagent_uses_fixture_without_running_real_tool(monkeypatch):
    called = []

    def search(query: str):
        called.append(query)
        return "real result"

    profile = AgentProfile(id="example", mode="agent", system_prompt="Do one job.", tools=["search"])
    monkeypatch.setattr(logic.subagent_runner, "load_agent", lambda _: ({}, ""))
    monkeypatch.setattr(logic.subagent_runner, "build_profile", lambda *_: profile)
    monkeypatch.setattr(logic, "apply_model_limits", lambda agent, *_: setattr(agent, "tools", {"search": search}))
    replies = iter([
        {"message": {"content": "", "tool_calls": [{"function": {"name": "search", "arguments": {"query": "cats"}}}]}},
        {"message": {"content": "The fixture says cats."}},
    ])
    monkeypatch.setattr(Agent, "_chat_with_tools", lambda *_: next(replies))
    test_case = case(objective="Research cats", fixtures=[Fixture(tool="search", args={"query": "cats"}, result="cats")])
    host = logic.DiagnosticHost(test_case, threading.Event(), time.monotonic() + 30)

    result = logic._member(test_case, host)

    assert called == []
    assert result["status"] == "success"
    assert "Research cats" in result["input"]
    assert result["output"] == "The fixture says cats."
    assert host.calls[0]["result"] == "cats"


def test_missing_fixture_is_explicit_and_never_calls_real_tool(monkeypatch):
    def search(query: str):
        pytest.fail("The real tool must not run")

    profile = AgentProfile(id="example", mode="agent", tools=["search"])
    monkeypatch.setattr(logic.subagent_runner, "load_agent", lambda _: ({}, ""))
    monkeypatch.setattr(logic.subagent_runner, "build_profile", lambda *_: profile)
    monkeypatch.setattr(logic, "apply_model_limits", lambda agent, *_: setattr(agent, "tools", {"search": search}))
    replies = iter([
        {"message": {"content": "", "tool_calls": [{"function": {"name": "search", "arguments": {"query": "cats"}}}]}},
        {"message": {"content": "No result."}},
    ])
    monkeypatch.setattr(Agent, "_chat_with_tools", lambda *_: next(replies))
    test_case = case()
    host = logic.DiagnosticHost(test_case, threading.Event(), time.monotonic() + 30)

    result = logic._member(test_case, host)

    assert result["status"] == "error"
    assert host.calls[0]["error"] == "No matching fixture."


def test_unknown_tool_does_not_report_success(monkeypatch):
    profile = AgentProfile(id="example", mode="agent", tools=["search"])
    monkeypatch.setattr(logic.subagent_runner, "load_agent", lambda _: ({}, ""))
    monkeypatch.setattr(logic.subagent_runner, "build_profile", lambda *_: profile)
    monkeypatch.setattr(logic, "apply_model_limits", lambda agent, *_: setattr(agent, "tools", {"search": lambda query: query}))
    replies = iter([
        {"message": {"content": "", "tool_calls": [{"function": {"name": "unknown", "arguments": {}}}]}},
        {"message": {"content": "Done."}},
    ])
    monkeypatch.setattr(Agent, "_chat_with_tools", lambda *_: next(replies))
    test_case = case()
    host = logic.DiagnosticHost(test_case, threading.Event(), time.monotonic() + 30)

    result = logic._member(test_case, host)

    assert result["status"] == "fail"
    assert result["stats"]["failures"]["unknown_tool"] == 1


def test_missing_required_tool_call_does_not_report_success(monkeypatch):
    profile = AgentProfile(id="example", mode="agent", tools=["search"], extras={"require_tool_call": True})
    monkeypatch.setattr(logic.subagent_runner, "load_agent", lambda _: ({}, ""))
    monkeypatch.setattr(logic.subagent_runner, "build_profile", lambda *_: profile)
    monkeypatch.setattr(logic, "apply_model_limits", lambda agent, *_: setattr(agent, "tools", {"search": lambda query: query}))
    monkeypatch.setattr(Agent, "_chat_with_tools", lambda *_: {"message": {"content": "Done."}})
    test_case = case()
    host = logic.DiagnosticHost(test_case, threading.Event(), time.monotonic() + 30)

    result = logic._member(test_case, host)

    assert result["status"] == "fail"
    assert result["stats"]["failures"]["no_tool_call"] > 0


def test_standalone_input_omits_blank_squad_objective():
    assert "Squad objective:" not in logic._member_input(case())
    assert "Squad objective:\nA goal" in logic._member_input(case(objective="A goal"))


@pytest.mark.parametrize("eventually_accepted", [False, True])
def test_required_check_must_end_accepted(monkeypatch, eventually_accepted):
    profile = AgentProfile(id="example", mode="agent", tools=["check"],
                           extras={"require_tool_call": True, "max_tool_rounds": 8})
    monkeypatch.setattr(logic.subagent_runner, "load_agent", lambda _: ({}, ""))
    monkeypatch.setattr(logic.subagent_runner, "build_profile", lambda *_: profile)
    monkeypatch.setattr(logic, "apply_model_limits",
                        lambda agent, *_: setattr(agent, "tools", {"check": lambda lines: lines}))

    def call(lines):
        return {"message": {"content": "", "tool_calls": [
            {"function": {"name": "check", "arguments": {"lines": lines}}}]}}

    replies = [call("bad"), {"message": {"content": "Done."}}]
    if eventually_accepted:
        replies.extend([call("good"), {"message": {"content": "Done."}}])
    else:
        replies.extend([{"message": {"content": "Done."}}] * 3)
    responses = iter(replies)
    monkeypatch.setattr(Agent, "_chat_with_tools", lambda *_: next(responses))
    test_case = case(fixtures=[
        Fixture(tool="check", args={"lines": "bad"}, result='{"ok":false,"problems":["quote missing"]}'),
        Fixture(tool="check", args={"lines": "good"}, result='{"ok":true,"problems":[]}'),
    ])
    host = logic.DiagnosticHost(test_case, threading.Event(), time.monotonic() + 30)

    result = logic._member(test_case, host)

    assert result["status"] == ("success" if eventually_accepted else "fail")
    assert result["last_required_check"]["accepted"] is eventually_accepted


def test_micro_checks_see_diagnostic_turn_evidence():
    test_case = case(kind="micro", evidence=[Evidence(tool="find_in_page", content="page text",
                                                       args='{"url":"https://example.com"}')])
    host = logic.DiagnosticHost(test_case, threading.Event(), time.monotonic() + 30)
    result = json.loads(host.call_tool("check_claimed_tools", {"text": "find_in_page was called"}))

    assert result["called"] == ["find_in_page"]
    assert result["invented"] == []
    assert host.calls[0]["source"] == "diagnostic evidence"


def test_micro_worker_skill_uses_exact_fixture(monkeypatch):
    test_case = case(kind="micro", fixtures=[Fixture(tool="run_skill",
                         args={"skill": "demo", "command": "run", "args": {"value": "x"}},
                         result='{"status":"PASS","result":"RESULT: PASS"}')])
    host = logic.DiagnosticHost(test_case, threading.Event(), time.monotonic() + 30)
    monkeypatch.setattr(logic.micro_host, "run_skill", lambda *_: pytest.fail("Real skill must not run"))

    result = host.run_skill("worker", ["demo"], ["run"], "demo", "run", {"value": "x"})

    assert json.loads(result)["status"] == "PASS"
    assert host.turn[-1].tool == "run_skill"
    with pytest.raises(ValueError, match="No fixture matches"):
        host.run_skill("worker", ["demo"], ["run"], "demo", "run", {"value": "other"})


def test_micro_agent_runs_existing_runner_with_mock_model(monkeypatch):
    definition = MicroAgentDef(id="checker", name="Checker", role="checker", focus="Check the result", input="work")
    monkeypatch.setattr(logic.micro_host, "definitions", lambda _: {"checker": definition})
    monkeypatch.setattr(logic, "serialized_ollama_chat",
                        lambda **_: {"message": {"content": '{"verdict":"pass","reason":"ok","quotes":["source text"]}'}})
    test_case = case(kind="micro", agent_id="checker", work="source text")
    host = logic.DiagnosticHost(test_case, threading.Event(), time.monotonic() + 30)

    result = logic._micro(test_case, host)

    assert result["status"] == "pass"
    assert host.requests[0]["messages"][-1]["content"].find("source text") >= 0


def test_case_and_run_persist_and_live_execution_requires_opt_in(tmp_path, monkeypatch):
    service = logic.Diagnostics(tmp_path)
    test_case = case(output_contains="answer", repeats=2)
    saved = service.save_case(test_case)
    assert service.load("cases", saved["id"])["case"]["task"] == "Find the answer"
    with pytest.raises(ValueError, match="explicit confirmation"):
        service.start(case(mode="live"))
    monkeypatch.setattr(logic, "_member", lambda *_: {"status": "success", "output": "answer"})

    run = service.start(test_case)
    for _ in range(100):
        result = service.get_run(run["id"])
        if result["status"] != "running":
            break
        time.sleep(0.01)

    assert result["status"] == "finished"
    assert len(result["runs"]) == 2
    assert all(item["expectation"]["status"] == "pass" for item in result["runs"])
    assert service.load("runs", run["id"])["status"] == "finished"
    assert service.runs()[0]["id"] == run["id"]


def test_no_expectation_is_unassessed():
    assert logic.evaluate(case(), {"status": "success", "output": "answer"})["status"] == "unassessed"


def test_api_preserves_draft_case_and_validates_live_mode(tmp_path, monkeypatch):
    monkeypatch.setattr(interface, "diagnostics", logic.Diagnostics(tmp_path))
    app = FastAPI()
    app.include_router(interface.router)
    client = TestClient(app)
    draft = {"name": "Draft agent", "prompt": "Do one job.", "tools": []}
    payload = case(definition_source="draft", draft=draft).model_dump()

    saved = client.post("/api/agent-diagnostics/cases", json=payload)

    assert saved.status_code == 200
    reopened = client.get(f"/api/agent-diagnostics/cases/{saved.json()['id']}")
    assert reopened.json()["case"]["draft"] == draft
    assert client.post("/api/agent-diagnostics/runs", json={**payload, "mode": "live"}).status_code == 400
    assert client.get("/api/agent-diagnostics/cases/not-a-uuid").status_code == 400


def test_suggestions_use_selected_definition_and_report_unknown_tools(monkeypatch):
    profile = AgentProfile(id="example", name="Example", description="Check one thing", model="local",
                           system_prompt="Do one job.", tools=["search"])
    monkeypatch.setattr(logic.subagent_runner, "load_agent", lambda _: ({}, ""))
    monkeypatch.setattr(logic.subagent_runner, "build_profile", lambda *_: profile)
    calls = []
    scenarios = ["normal", "missing_input", "tool_error", "misleading_evidence"]
    contract = {"input_contract": "source data", "output_contract": "checked result", "one_job_review": "One job"}
    response = {"cases": [
        {"scenario": scenario, "task": scenario, "work": "example", "expected_output": "a result",
         "expected_tools": ["unknown"] if scenario == "tool_error" else ["search"], "setup": "Use a fixture"}
        for scenario in scenarios
    ]}
    replies = iter([contract, response])
    monkeypatch.setattr(logic, "serialized_ollama_chat",
                        lambda **kwargs: calls.append(kwargs) or {"message": {"content": json.dumps(next(replies))}})

    result = logic.suggest(DiagnosticSelection(kind="subagent", agent_id="example"))

    assert result["suggestions"]["cases"][0]["task"] == "normal"
    assert result["contract"]["input_contract"] == "source data"
    assert "unknown" in result["warnings"][0]
    assert "Do one job." in calls[0]["messages"][1]["content"]
    assert "source data" in calls[1]["messages"][1]["content"]
    assert "tools" not in calls[0]


def test_suggestions_reject_missing_or_duplicate_scenarios(monkeypatch):
    monkeypatch.setattr(logic, "describe", lambda _: {"name": "Example", "model": "local", "tools": [], "prompt": "Do one job."})
    item = {"scenario": "normal", "task": "do it", "work": "", "expected_output": "result",
            "expected_tools": [], "setup": ""}
    payloads = iter([{"input_contract": "data", "output_contract": "result", "one_job_review": "one job"},
                     {"cases": [item] * 4}])
    monkeypatch.setattr(logic, "serialized_ollama_chat",
                        lambda **_: {"message": {"content": json.dumps(next(payloads))}})

    with pytest.raises(ValueError, match="each scenario"):
        logic.suggest(DiagnosticSelection(kind="subagent", agent_id="example"))


def test_refinement_uses_user_reviewed_contract(monkeypatch):
    monkeypatch.setattr(logic, "describe", lambda _: {"name": "Example", "model": "local", "tools": []})
    calls = []
    scenarios = ["normal", "missing_input", "tool_error", "misleading_evidence"]
    response = {"cases": [{"scenario": scenario, "task": "do it", "work": "data",
                           "expected_output": "result", "expected_tools": [], "setup": ""}
                          for scenario in scenarios]}
    monkeypatch.setattr(logic, "serialized_ollama_chat",
                        lambda **kwargs: calls.append(kwargs) or {"message": {"content": json.dumps(response)}})
    contract = AgentContract(input_contract="reviewed source", output_contract="notes", one_job_review="one job")
    selection = DiagnosticSelection(kind="subagent", agent_id="example")

    result = logic.refine_suggestions(SuggestionRefinement(selection=selection, contract=contract))

    assert result["contract"]["input_contract"] == "reviewed source"
    assert len(calls) == 1
    assert "reviewed source" in calls[0]["messages"][1]["content"]


def test_assistance_is_exclusive_and_releases_capacity_after_error(tmp_path):
    service = logic.Diagnostics(tmp_path)
    assert service.capacity.acquire(blocking=False)
    with pytest.raises(ValueError, match="still active"):
        service.assist(lambda _: None, None)
    service.capacity.release()

    def fail(_):
        raise ValueError("invalid suggestion")

    with pytest.raises(ValueError, match="invalid suggestion"):
        service.assist(fail, None)
    assert service.assist(lambda _: "available", None) == "available"


@pytest.mark.parametrize("reads_result", [True, False])
def test_model_check_requires_tool_call_and_real_readback(monkeypatch, reads_result):
    class Client:
        def __init__(self, timeout):
            pass

        def show(self, model):
            return {"capabilities": ["tools"]}

    monkeypatch.setattr(logic.ollama, "Client", Client)

    def reply(agent, *_):
        if not agent.tool_events:
            return {"message": {"content": "", "tool_calls": [
                {"function": {"name": "diagnostic_echo", "arguments": {}}}]}}
        return {"message": {"content": agent.messages[-1]["content"] if reads_result else "guessed"}}

    monkeypatch.setattr(Agent, "_chat_with_tools", reply)
    result = logic.check_model(ModelCheck(model="test-model"))
    assert result["called"] is True
    assert result["read_back"] is reads_result
    assert result["status"] == ("pass" if reads_result else "fail")


def test_failed_attempt_keeps_prepared_input_and_events(tmp_path, monkeypatch):
    service = logic.Diagnostics(tmp_path)

    def fail(_case, host):
        host.partial = {"input": "the input", "tool_events": [{"tool": "search", "status": "error"}]}
        raise ValueError("tool failed")

    monkeypatch.setattr(logic, "_member", fail)
    run = service.start(case())
    for _ in range(100):
        result = service.get_run(run["id"])
        if result["status"] != "running":
            break
        time.sleep(0.01)
    attempt = result["runs"][0]
    assert attempt["status"] == "error"
    assert attempt["input"] == "the input"
    assert attempt["tool_events"][0]["tool"] == "search"
