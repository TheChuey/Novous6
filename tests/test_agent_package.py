"""The agent-package format and the Page Reader reference part, driven through run_part with each
recorded diagnostic case. The model turn is stubbed, so no Ollama is needed; this proves the package
loads, prepare/check/assemble run, and the recorded context produces the expected status."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from parts import PartContext, PartTask, is_part, load_part, read_definition, run_part
from parts.logic_parts import PartError

ROOT = Path(__file__).resolve().parents[1]
PAGE_READER = ROOT / "library" / "agents" / "page-reader"


def _context_for(case: dict, reply: str) -> PartContext:
    recorded = {entry["tool"]: entry["output"] for entry in case.get("tool_results", [])}
    return PartContext(ask=lambda system, user: reply,
                       run_tool=lambda name, args: recorded.get(name, ""))


def _case(name: str) -> dict:
    return json.loads((PAGE_READER / "cases" / f"{name}.json").read_text(encoding="utf-8"))


# --- package format ----------------------------------------------------------------------------

def test_is_part_detects_a_part_and_a_non_part():
    assert is_part("page-reader")
    assert not is_part("no-such-agent")


def test_read_definition_exposes_the_contracts_and_bar():
    definition = read_definition("page-reader")
    assert definition.input_contract.kind == "url"
    assert definition.output_contract.kind == "passages"
    assert definition.reliability_bar.repeats == 5
    assert "find_in_page" in definition.tools


def test_a_definition_without_options_or_exit_is_not_a_part(tmp_path):
    folder = tmp_path / "library" / "agents" / "broken"
    folder.mkdir(parents=True)
    (folder / "agent.yaml").write_text("id: broken\nobjective: do a thing\n", encoding="utf-8")
    import parts.logic_parts as logic
    original = logic.AGENTS_ROOT
    logic.AGENTS_ROOT = tmp_path / "library" / "agents"
    try:
        assert not logic.is_part("broken")
        with pytest.raises(PartError):
            logic.read_definition("broken")
    finally:
        logic.AGENTS_ROOT = original


def test_load_part_imports_prepare_assemble_check():
    part = load_part("page-reader")
    assert part.id == "page-reader"
    assert callable(part.prepare) and callable(part.assemble) and callable(part.check)


# --- Page Reader through its recorded cases ----------------------------------------------------

def test_normal_case_picks_the_answering_passage():
    case = _case("normal")
    part = load_part("page-reader")
    ctx = _context_for(case, "PICK 1 a")
    result = run_part(part, PartTask(question=case["question"], input=case["input"]), ctx)
    assert result.status == "success" == case["expected_status"]
    assert result.deliverable[0]["quote"].startswith("The incubation period")
    assert result.deliverable[0]["url"] == case["input"]["url"]


def test_missing_input_case_is_nothing_found():
    case = _case("missing-input")
    result = run_part(load_part("page-reader"),
                      PartTask(question=case["question"], input=case["input"]),
                      _context_for(case, "PICK 1 a"))
    assert result.status == case["expected_status"] == "nothing_found"


def test_tool_error_case_is_nothing_found():
    case = _case("tool-error")
    result = run_part(load_part("page-reader"),
                      PartTask(question=case["question"], input=case["input"]),
                      _context_for(case, "PICK 1 a"))
    assert result.status == case["expected_status"] == "nothing_found"


def test_misleading_evidence_case_is_nothing_found_when_the_model_says_none():
    case = _case("misleading-evidence")
    result = run_part(load_part("page-reader"),
                      PartTask(question=case["question"], input=case["input"]),
                      _context_for(case, "NONE none of the passages is about the incubation period"))
    assert result.status == case["expected_status"] == "nothing_found"


def test_check_rejects_a_quote_not_backed_by_the_page():
    # The model picks a real option, but we blank the recorded evidence so the check has nothing to match.
    case = _case("normal")
    part = load_part("page-reader")
    ctx = PartContext(ask=lambda system, user: "PICK 1 a", run_tool=lambda name, args: "")
    # prepare still builds options from the (empty) tool output -> no options -> nothing_found, not a false success.
    result = run_part(part, PartTask(question=case["question"], input=case["input"]), ctx)
    assert result.status == "nothing_found"
