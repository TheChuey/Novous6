"""Run a Novus7 part's recorded diagnostic cases through ``parts.run_part`` and report whether it clears
its reliability bar.

Each case under ``library/agents/<id>/cases/*.json`` carries a question, the single input, the recorded
tool results, and an ``expected_status``. The part's own ``prepare`` runs against the recorded tool output
(so a case gives the same options a live run would), the model picks, and code checks and assembles — the
same ``run_part`` a squad uses. This is the mechanism the Novus7 docs call "test each part alone", and it
closes lesson 36 (Diagnostics now sees real tool results).
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from core_engine.interface_core_engine import serialized_ollama_chat
from orchestration.interface_orchestration import micro_host

from parts import PartContext, PartTask, list_parts_ids, load_part, read_definition, run_part
from parts.logic_parts import AGENTS_ROOT, PartError

STATUSES = ("success", "nothing_found", "error")


def _cases(part_id: str) -> list[dict[str, Any]]:
    folder = AGENTS_ROOT / part_id / "cases"
    if not folder.is_dir():
        return []
    cases = []
    for path in sorted(folder.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(data, dict):
            data.setdefault("name", path.stem)
            cases.append(data)
    return cases


def list_parts() -> list[dict[str, Any]]:
    """Every part in ``library/agents/``, with its contracts, bar and case names, for the Diagnostics page."""
    found = []
    for part_id in list_parts_ids():
        try:
            definition = read_definition(part_id)
        except PartError:
            continue
        found.append({
            "id": definition.id,
            "name": definition.name or definition.id,
            "description": definition.description,
            "version": definition.version,
            "model": definition.model,
            "input_contract": definition.input_contract.model_dump(),
            "output_contract": definition.output_contract.model_dump(),
            "reliability_bar": definition.reliability_bar.model_dump(),
            "tools": definition.tools,
            "cases": [case.get("name") for case in _cases(part_id)],
        })
    return found


def _ask(model: str, timeout_s: float):
    def ask(system: str, user: str) -> str:
        response = serialized_ollama_chat(
            model=model,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            options={"temperature": 0, "num_ctx": 8192},
            timeout=timeout_s,
        )
        message = response.get("message") if isinstance(response, dict) else getattr(response, "message", None)
        content = (message or {}).get("content") if isinstance(message, dict) else getattr(message, "content", "")
        return str(content or "")
    return ask


def run_part_cases(part_id: str, model: str = "", repeats: int | None = None) -> dict[str, Any]:
    """Run every case ``reliability_bar.repeats`` times (or ``repeats``), tally pass rates, and say whether
    the part meets its bar. A case with no ``expected_status`` stays unassessed and does not count."""
    part = load_part(part_id)
    bar = part.definition.reliability_bar
    runs = repeats or bar.repeats
    use_model = model or part.definition.model or micro_host.default_model
    timeout_s = float(part.definition.limits.timeout_s)
    cases = _cases(part_id)
    if not cases:
        raise PartError(f"Part '{part_id}' has no cases to run.")

    results = []
    assessed_all_pass = True
    any_assessed = False
    for case in cases:
        expected = str(case.get("expected_status") or "")
        recorded = {entry["tool"]: entry["output"] for entry in case.get("tool_results", [])}
        task = PartTask(question=str(case.get("question") or ""), input=dict(case.get("input") or {}))
        counts = {status: 0 for status in STATUSES}
        passes = 0
        started = time.perf_counter()
        for _ in range(runs):
            ctx = PartContext(ask=_ask(use_model, timeout_s), run_tool=lambda name, args, r=recorded: r.get(name, ""))
            result = run_part(part, task, ctx)
            counts[result.status] = counts.get(result.status, 0) + 1
            if expected and result.status == expected:
                passes += 1
        assessed = bool(expected)
        pass_rate = passes / runs if runs else 0.0
        case_pass = assessed and pass_rate >= bar.pass_rate
        if assessed:
            any_assessed = True
            assessed_all_pass = assessed_all_pass and case_pass
        results.append({
            "name": case.get("name"),
            "expected_status": expected or None,
            "assessed": assessed,
            "runs": runs,
            "counts": counts,
            "pass_rate": round(pass_rate, 3),
            "passed": case_pass if assessed else None,
            "ms": int((time.perf_counter() - started) * 1000),
        })
    return {
        "part_id": part_id,
        "model": use_model,
        "reliability_bar": bar.model_dump(),
        "meets_bar": bool(any_assessed and assessed_all_pass),
        "cases": results,
    }
