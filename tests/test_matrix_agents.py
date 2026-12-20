"""Every Novus7 agent package, driven through ``run_part`` with each recorded diagnostic case and a
stubbed model (``case["model_reply"]``). No Ollama. This is the reliability-bar *build criterion*: each
agent must load, and every case must reach its ``expected_status``.
"""

from __future__ import annotations

import json

import pytest

from parts import PartContext, PartTask, list_parts_ids, load_part, read_definition, run_part
from parts.logic_parts import AGENTS_ROOT

PART_IDS = list_parts_ids()
MODES = {"pick", "label", "list", "write", "command"}


def _case_paths(part_id):
    folder = AGENTS_ROOT / part_id / "cases"
    return sorted(folder.glob("*.json")) if folder.is_dir() else []


CASE_PARAMS = [(pid, path) for pid in PART_IDS for path in _case_paths(pid)]
CASE_IDS = [f"{pid}:{path.stem}" for pid, path in CASE_PARAMS]


def test_the_matrix_is_populated():
    # The inventory is the 10 tool/skill-using parts (the 8 tool-less parts were pruned).
    assert len(PART_IDS) == 10, PART_IDS


@pytest.mark.parametrize("part_id", PART_IDS)
def test_part_loads_with_contracts_and_mode(part_id):
    part = load_part(part_id)
    definition = part.definition
    assert part.id == part_id
    assert definition.mode in MODES
    assert definition.input_contract.kind and definition.output_contract.kind
    assert callable(part.prepare)
    assert _case_paths(part_id), f"{part_id} has no cases"


@pytest.mark.parametrize("part_id,case_path", CASE_PARAMS, ids=CASE_IDS)
def test_every_case_reaches_its_expected_status(part_id, case_path):
    case = json.loads(case_path.read_text(encoding="utf-8"))
    expected = case.get("expected_status")
    if not expected:
        pytest.skip("case has no expected_status")
    part = load_part(part_id)
    recorded = {entry["tool"]: entry["output"] for entry in case.get("tool_results", [])}
    reply = str(case.get("model_reply", ""))
    ctx = PartContext(ask=lambda system, user: reply,
                      run_tool=lambda name, args: recorded.get(name, ""))
    result = run_part(part, PartTask(question=str(case.get("question") or ""),
                                     input=dict(case.get("input") or {})), ctx)
    assert result.status == expected, (
        f"{part_id}/{case_path.stem}: got {result.status!r}, expected {expected!r}; problems={result.problems}")


@pytest.mark.parametrize("part_id", PART_IDS)
def test_each_part_has_a_success_and_a_nothing_found_case(part_id):
    statuses = {json.loads(p.read_text(encoding="utf-8")).get("expected_status") for p in _case_paths(part_id)}
    assert "success" in statuses, f"{part_id} has no success case"
    assert "nothing_found" in statuses, f"{part_id} has no nothing_found case"
