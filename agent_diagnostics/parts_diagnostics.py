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

from core_engine.interface_core_engine import serialized_ollama_chat, tool_catalog
from orchestration.interface_orchestration import micro_host

from parts import PartContext, PartTask, list_parts_ids, load_part, part_folder, read_definition, run_part
from parts.logic_parts import AGENTS_ROOT, PartError, PreparedOptions, build_prompt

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
            "mode": definition.mode,
            "model": definition.model,
            "input_contract": definition.input_contract.model_dump(),
            "output_contract": definition.output_contract.model_dump(),
            "reliability_bar": definition.reliability_bar.model_dump(),
            "tools": definition.tools,
            "cases": [case.get("name") for case in _cases(part_id)],
        })
    return found


def part_code(part_id: str) -> dict[str, Any]:
    """The part's own source for the read-only "View Python code" viewer: its ``agent.yaml``, then the
    Python modules it names (prepare/assemble/check), then its README. Mirrors the micro-tool and Novous
    step code viewers. ``note`` records when assemble/check fall back to the mode default
    (``parts/modes.py``) instead of a file in the folder — the same fallback ``load_part`` applies."""
    definition = read_definition(part_id)  # raises PartError when the id is not a part
    folder = part_folder(part_id)
    files: list[dict[str, str]] = []
    seen: set[str] = set()

    def add(path: Path) -> bool:
        if path.name in seen or not path.is_file():
            return False
        seen.add(path.name)
        files.append({
            "path": f"library/agents/{part_id}/{path.name}",
            "code": path.read_text(encoding="utf-8-sig"),
        })
        return True

    add(folder / "agent.yaml")
    has_assemble = False
    for role, ref in (("prepare", definition.prepare), ("assemble", definition.assemble),
                      ("check", definition.check)):
        if not ref:
            continue
        module = ref.partition(":")[0]
        added = add(folder / f"{module}.py")
        if role == "assemble":
            has_assemble = (folder / f"{module}.py").is_file()
    for readme in sorted(folder.glob("README*.md")):
        add(readme)

    notes = []
    if not has_assemble:
        notes.append(f"assemble uses the {definition.mode} mode default (parts/modes.py)")
    if not definition.check:
        notes.append("no extra check module — the mode check always runs")
    detail = "; ".join(notes) if notes else "prepare, assemble and check live in this folder"
    return {
        "id": definition.id,
        "name": definition.name or definition.id,
        "note": f"{definition.mode} part · {detail}",
        "files": files,
    }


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


def _preview(part, task: PartTask, recorded: dict[str, Any]) -> dict[str, Any]:
    """The exact system and user messages this case would send to the model: ``prepare`` runs against the
    recorded tool output (so the options are the real closed set), then ``build_prompt`` renders them. No
    model is called — this is "what the part asks the LLM for"."""
    limits = part.definition.limits
    ctx = PartContext(ask=lambda system, user: "", run_tool=lambda name, args, r=recorded: r.get(name, ""))
    ctx.max_tool_rounds = limits.max_tool_rounds
    ctx.deadline = time.monotonic() + max(1, limits.timeout_s)
    try:
        opts = part.prepare(task, ctx) or PreparedOptions()
        system, user = build_prompt(part, task, opts)
        return {"system": system, "user": user, "options_count": sum(len(g.passages) for g in opts.groups)}
    except Exception as exc:  # prepare can fail on bad input — show it instead of crashing the panel
        return {"error": f"{type(exc).__name__}: {exc}"}


def run_part_once(part_id: str, question: str = "", input_data: dict[str, Any] | None = None,
                  model: str = "") -> dict[str, Any]:
    """Run one part a single time, live, on a caller-supplied question and input — the "try it" path for
    testing an agent by hand in the Parts panel. It builds the same locked, allow-listed tool context the
    Lead gives a part: the model only picks, and a web/PDF tool is refused any URL other than the input's.
    Returns the full outcome (status, deliverable, the model's raw reply, problems, and the tool calls)."""
    part = load_part(part_id)
    definition = part.definition
    use_model = model or definition.model or micro_host.default_model
    timeout_s = float(definition.limits.timeout_s)
    allowed = set(definition.tools)
    item = dict(input_data or {})
    locked = {str(value) for key, value in item.items() if key in ("url", "pdf_url") and value}

    def run_tool(name: str, args: dict[str, Any]) -> str:
        if name not in allowed:
            return json.dumps({"error": f"Tool {name} is not allowed for this part."})
        for key in ("url", "urls"):
            value = args.get(key)
            if value and locked and not locked.intersection(
                    {value} if isinstance(value, str) else {str(v) for v in value}):
                return json.dumps({"error": f"This part may only read {sorted(locked)}, not {value}."})
        functions = tool_catalog.get_tools([name])
        if not functions:
            return json.dumps({"error": f"Tool {name} is not available."})
        try:
            return str(functions[0](**{key: value for key, value in args.items()}))
        except Exception as exc:  # a tool failure is evidence, not a crash
            return json.dumps({"error": f"{type(exc).__name__}: {exc}"})

    ctx = PartContext(ask=_ask(use_model, timeout_s), run_tool=run_tool, model=use_model)
    result = run_part(part, PartTask(question=str(question or ""), input=item), ctx)
    return {
        "part_id": part_id, "model": use_model, "mode": definition.mode,
        "input_contract": definition.input_contract.model_dump(),
        "output_contract": definition.output_contract.model_dump(),
        "status": result.status, "deliverable": result.deliverable,
        "problems": result.problems, "raw": result.raw, "retries_used": result.retries_used,
        "tool_calls": [{"tool": entry["tool"], "args": entry["args"]} for entry in ctx.tool_results],
    }


def run_part_cases(part_id: str, model: str = "", repeats: int | None = None,
                   replay: bool = False) -> dict[str, Any]:
    """Run every case and report pass rates and whether the part meets its bar.

    ``replay=True`` feeds each case its recorded ``model_reply`` (the pre-established example answer)
    instead of calling the model, run once — so you see the case behave exactly as authored, isolating
    prepare/check/assemble from model variability. ``replay=False`` (default) lets the live model answer,
    each case run ``reliability_bar.repeats`` times. A case with no ``expected_status`` stays unassessed.

    Every case result also carries ``sent`` (the system and user messages the part would send the model)
    and ``recorded_reply`` (the example answer), so the panel can show what the part asks the LLM for and
    what it accepts back. Top-level ``output_line``/``exit`` are the fixed reply the model must produce."""
    part = load_part(part_id)
    definition = part.definition
    bar = definition.reliability_bar
    runs = 1 if replay else (repeats or bar.repeats)
    live_model = model or definition.model or micro_host.default_model
    timeout_s = float(definition.limits.timeout_s)
    live_ask = None if replay else _ask(live_model, timeout_s)
    cases = _cases(part_id)
    if not cases:
        raise PartError(f"Part '{part_id}' has no cases to run.")

    results = []
    assessed_all_pass = True
    any_assessed = False
    for case in cases:
        expected = str(case.get("expected_status") or "")
        recorded = {entry["tool"]: entry["output"] for entry in case.get("tool_results", [])}
        recorded_reply = str(case.get("model_reply") or "")
        task = PartTask(question=str(case.get("question") or ""), input=dict(case.get("input") or {}))
        sent = _preview(part, task, recorded)
        counts = {status: 0 for status in STATUSES}
        passes = 0
        last = None
        started = time.perf_counter()
        runnable = (not replay) or bool(recorded_reply)
        if runnable:
            for _ in range(runs):
                ask = (lambda system, user, rr=recorded_reply: rr) if replay else live_ask
                ctx = PartContext(ask=ask, run_tool=lambda name, args, r=recorded: r.get(name, ""))
                result = run_part(part, task, ctx)
                counts[result.status] = counts.get(result.status, 0) + 1
                if expected and result.status == expected:
                    passes += 1
                last = result
        assessed = bool(expected) and runnable
        pass_rate = passes / runs if (runs and runnable) else 0.0
        case_pass = assessed and pass_rate >= bar.pass_rate
        if assessed:
            any_assessed = True
            assessed_all_pass = assessed_all_pass and case_pass
        results.append({
            "name": case.get("name"),
            "expected_status": expected or None,
            "assessed": assessed,
            "runs": runs if runnable else 0,
            "counts": counts,
            "pass_rate": round(pass_rate, 3),
            "passed": case_pass if assessed else None,
            "ms": int((time.perf_counter() - started) * 1000),
            "recorded_reply": recorded_reply,
            "sent": sent,
            "replay": replay,
            "status": last.status if last else None,
            "raw": last.raw if last else "",
            "problems": list(last.problems) if last else (
                [] if runnable else ["This case has no recorded model_reply to replay."]),
            "deliverable": last.deliverable if last else None,
        })
    return {
        "part_id": part_id,
        "model": "recorded reply" if replay else live_model,
        "mode": definition.mode,
        "objective": definition.objective.strip(),
        "output_line": definition.output_line.strip(),
        "exit": definition.exit.strip(),
        "replay": replay,
        "reliability_bar": bar.model_dump(),
        "meets_bar": bool(any_assessed and assessed_all_pass),
        "cases": results,
    }
