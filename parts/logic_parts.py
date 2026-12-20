"""``run_part``: the one runner that drives a Novus7 part the same way for Agent Diagnostics, a squad
and the Manager, closing the three costs in ``Novus7/``.

    prepare (code)  ->  model picks from the options  ->  check_choices (code)  ->  assemble (code)

The model only ever returns fixed ``PICK`` / ``SKIP`` / ``NONE`` lines; code prepares the options, checks
the lines and builds the deliverable, so the model never copies a quote, URL or number by hand.

A part is a self-contained folder, ``library/agents/<id>/``:

    agent.yaml   objective, model, limits, tools, input/output contracts, options, output_line, exit, bar
    prepare.py   prepare(task, context) -> PreparedOptions
    assemble.py  assemble(options, accepted, context) -> deliverable
    check.py     optional check(accepted, context, options) -> list[str] problems
    cases/       diagnostic cases with recorded tool results
"""

from __future__ import annotations

import importlib.util
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import yaml

from . import blocks
from .blocks import ChoiceResult, PreparedOptions
from .modes import MODE_ASSEMBLE, MODE_CHECK
from .schemas_parts import Contract, PartDefinition

REPO_ROOT = Path(__file__).resolve().parent.parent
AGENTS_ROOT = REPO_ROOT / "library" / "agents"


class PartError(ValueError):
    """A part folder is missing, malformed, or not a part (no options/exit)."""


class PartBudgetError(RuntimeError):
    """A part exceeded its small limits (tool-call budget or per-task timeout)."""


@dataclass
class PartTask:
    """One unit of work for a part: the single question and the single input it is locked to."""

    question: str
    input: dict[str, Any] = field(default_factory=dict)
    item_id: str = ""


@dataclass
class PartContext:
    """What a part needs at run time, supplied the same way live or from a recorded case.

    ``ask`` runs the model turn and returns its raw text. ``run_tool`` dispatches a tool call (to the live
    tool, or to recorded evidence in Diagnostics) and returns its text output. ``tool_results`` collects
    every call's output so checks can confirm a quote really came from a tool."""

    ask: Callable[[str, str], str]
    run_tool: Callable[[str, dict[str, Any]], str] | None = None
    tool_results: list[dict[str, Any]] = field(default_factory=list)
    model: str = ""
    extras: dict[str, Any] = field(default_factory=dict)
    # Small-limits budget, set by run_part from the part's Limits (0 / 0.0 means "no cap", for ad-hoc use).
    max_tool_rounds: int = 0
    deadline: float = 0.0
    _tool_calls: int = field(default=0, init=False, repr=False)

    def tool(self, name: str, **args: Any) -> str:
        if self.deadline and time.monotonic() > self.deadline:
            raise PartBudgetError("the task timed out before this tool call")
        if self.max_tool_rounds and self._tool_calls >= self.max_tool_rounds:
            raise PartBudgetError(f"the tool-call budget of {self.max_tool_rounds} was exhausted")
        self._tool_calls += 1
        output = self.run_tool(name, args) if self.run_tool else ""
        self.tool_results.append({"tool": name, "args": args, "output": output})
        return output

    def evidence_text(self) -> str:
        """All tool output seen so far, for a check that a quote appears in this run's evidence."""
        return "\n".join(str(entry.get("output") or "") for entry in self.tool_results)


@dataclass
class PartResult:
    part_id: str
    status: str                       # "success" | "nothing_found" | "error"
    deliverable: Any = None
    accepted: list[dict[str, Any]] = field(default_factory=list)
    skipped: list[dict[str, Any]] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    raw: str = ""
    retries_used: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "part_id": self.part_id, "status": self.status, "deliverable": self.deliverable,
            "accepted": self.accepted, "skipped": self.skipped, "problems": self.problems,
            "raw": self.raw, "retries_used": self.retries_used,
        }


@dataclass
class LoadedPart:
    definition: PartDefinition
    folder: Path
    prepare: Callable[[PartTask, PartContext], PreparedOptions]
    assemble: Callable[[PreparedOptions, list[dict[str, Any]], PartContext], Any] | None
    check: Callable[[list[dict[str, Any]], PartContext, PreparedOptions], list[str]] | None

    @property
    def id(self) -> str:
        return self.definition.id


def _import_callable(folder: Path, ref: str, part_id: str) -> Callable[..., Any]:
    """Import ``<module>:<func>`` from a file inside the part folder (our own code; no sys.path change)."""
    module_name, _, func_name = ref.partition(":")
    func_name = func_name or "main"
    path = folder / f"{module_name}.py"
    if not path.is_file():
        raise PartError(f"Part '{part_id}' names '{ref}', but {path.name} is missing.")
    spec = importlib.util.spec_from_file_location(f"parts._loaded.{part_id}.{module_name}", path)
    if spec is None or spec.loader is None:
        raise PartError(f"Part '{part_id}': {path.name} cannot be imported.")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    func = getattr(module, func_name, None)
    if not callable(func):
        raise PartError(f"Part '{part_id}': {path.name} has no callable '{func_name}'.")
    return func


def part_folder(part_id: str) -> Path:
    return AGENTS_ROOT / part_id


def list_parts_ids() -> list[str]:
    """Every folder under ``library/agents/`` that is a part (has an ``agent.yaml`` with options and exit)."""
    if not AGENTS_ROOT.is_dir():
        return []
    return sorted(child.name for child in AGENTS_ROOT.iterdir() if child.is_dir() and is_part(child.name))


def is_part(part_id: str) -> bool:
    """True when an agent id resolves to a part package (an ``agent.yaml`` with options and exit)."""
    path = part_folder(part_id) / "agent.yaml"
    if not path.is_file():
        return False
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8-sig")) or {}
    except (OSError, yaml.YAMLError):
        return False
    return isinstance(data, dict) and bool(data.get("options")) and bool(data.get("exit"))


def read_definition(part_id: str) -> PartDefinition:
    path = part_folder(part_id) / "agent.yaml"
    if not path.is_file():
        raise PartError(f"No part '{part_id}' at {path}.")
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8-sig"))
    except yaml.YAMLError as exc:
        raise PartError(f"Part '{part_id}': agent.yaml is not valid YAML: {exc}") from exc
    if not isinstance(data, dict):
        raise PartError(f"Part '{part_id}': agent.yaml must be a mapping.")
    data.setdefault("id", part_id)
    if not data.get("options") or not data.get("exit"):
        raise PartError(f"Part '{part_id}' is not a part: it needs both 'options' and 'exit'.")
    try:
        return PartDefinition(**data)
    except Exception as exc:  # pydantic ValidationError and friends
        raise PartError(f"Part '{part_id}': agent.yaml is invalid: {exc}") from exc


def load_part(part_id: str) -> LoadedPart:
    """Read a part's ``agent.yaml`` and import its prepare/assemble/check code.

    ``prepare`` is required. ``assemble`` is optional: when the named module file is absent, the part uses
    the mode default (``modes.MODE_ASSEMBLE[mode]``). ``check`` is an optional *extra* check; the mode
    check always runs in ``run_part``."""
    definition = read_definition(part_id)
    folder = part_folder(part_id)
    prepare = _import_callable(folder, definition.prepare, part_id)
    assemble_module = folder / f"{definition.assemble.partition(':')[0]}.py"
    assemble = _import_callable(folder, definition.assemble, part_id) if assemble_module.is_file() else None
    check = _import_callable(folder, definition.check, part_id) if definition.check else None
    return LoadedPart(definition=definition, folder=folder, prepare=prepare, assemble=assemble, check=check)


def contracts(part_id: str) -> tuple[Contract, Contract]:
    """(input_contract, output_contract) for a part, for the Lead/Manager handoff check."""
    definition = read_definition(part_id)
    return definition.input_contract, definition.output_contract


def build_prompt(part: LoadedPart, task: PartTask, opts: PreparedOptions, correction: str = "") -> tuple[str, str]:
    """The system and user messages for one model turn. The model only picks; code did and will do the rest."""
    d = part.definition
    if d.mode == "write":
        ground = ("Use only the facts, links and numbers in the material above; add nothing of your own.")
    elif d.mode == "list":
        ground = (f"Write between {d.min_items} and {d.max_items} items, one on each line, and nothing "
                  f"else — no numbering, no preamble.")
    else:
        ground = "Never write a quote, URL, title or number yourself; code builds the result from your choices."
    system = (
        f"{d.objective.strip()}\n\n"
        f"Reply with these lines and nothing else:\n"
        f"  {d.output_line.strip()}\n"
        f"  {d.exit.strip()}\n"
        f"What you may use: {d.options.strip()}\n"
        f"{ground}"
    )
    body = [f"Question: {task.question.strip()}"]
    if task.input:
        locked = ", ".join(f"{key}={value}" for key, value in task.input.items())
        body.append(f"Locked input: {locked}")
    body.append("\nOptions:\n" + (opts.render() or "(no options were prepared)"))
    if correction:
        body.append("\nYour previous reply had problems. Fix them and reply again:\n" + correction)
    return system, "\n".join(body)


def run_part(part: LoadedPart, task: PartTask, context: PartContext) -> PartResult:
    """Run one part over one task: prepare options, let the model answer in its mode's fixed line, check,
    assemble. Never raises for a task-level problem; a crash in prepare/assemble, an exhausted tool budget
    or a timeout becomes an ``error`` result.

    The limits are enforced here (Novus7 "small limits"): ``limits.max_tool_rounds`` caps the tool calls a
    part may make (through ``PartContext.tool``) and ``limits.timeout_s`` is a per-task deadline checked
    between steps. ``limits.retries`` is one cheap retry on a correctable check failure.
    """
    limits = part.definition.limits
    mode = part.definition.mode
    mode_check = MODE_CHECK.get(mode, MODE_CHECK["pick"])
    context.max_tool_rounds = limits.max_tool_rounds
    context.deadline = time.monotonic() + max(1, limits.timeout_s)

    try:
        opts = part.prepare(task, context)
    except PartBudgetError as exc:
        return PartResult(part.id, "error", problems=[f"limit reached: {exc}"])
    except Exception as exc:
        return PartResult(part.id, "error", problems=[f"prepare failed: {type(exc).__name__}: {exc}"])
    if opts is None:
        opts = PreparedOptions()
    if opts.empty:
        deliverable = _safe_assemble(part, opts, [], context)
        return PartResult(part.id, "nothing_found", deliverable=deliverable,
                          problems=["No options were prepared for this input."])

    correction = ""
    result = ChoiceResult()
    raw = ""
    tries = limits.retries + 1
    used = 0
    for attempt in range(tries):
        used = attempt
        if time.monotonic() > context.deadline:
            return PartResult(part.id, "error", raw=raw, retries_used=attempt,
                              problems=[f"the task timed out after {limits.timeout_s}s"])
        system, user = build_prompt(part, task, opts, correction)
        try:
            raw = str(context.ask(system, user) or "")
        except Exception as exc:
            return PartResult(part.id, "error", raw=raw, retries_used=attempt,
                              problems=[f"model turn failed: {type(exc).__name__}: {exc}"])
        if time.monotonic() > context.deadline:
            return PartResult(part.id, "error", raw=raw, retries_used=attempt,
                              problems=[f"the task timed out after {limits.timeout_s}s"])
        try:
            result = mode_check(raw, opts, part.definition, context)
        except PartBudgetError as exc:
            return PartResult(part.id, "error", raw=raw, retries_used=attempt, problems=[f"limit reached: {exc}"])
        extra = _safe_check(part, result.accepted, context, opts)
        problems = list(result.problems) + extra
        if not problems:
            result.problems = []
            break
        result.problems = problems
        correction = "\n".join(f"- {line}" for line in problems)

    if result.problems:
        return PartResult(part.id, "error", accepted=result.accepted, skipped=result.skipped,
                          problems=result.problems, raw=raw, retries_used=used)

    deliverable = _safe_assemble(part, opts, result.accepted, context)
    if not result.accepted and result.none:
        return PartResult(part.id, "nothing_found", deliverable=deliverable, skipped=result.skipped,
                          problems=[result.none_reason] if result.none_reason else [], raw=raw, retries_used=used)
    return PartResult(part.id, "success", deliverable=deliverable, accepted=result.accepted,
                      skipped=result.skipped, raw=raw, retries_used=used)


def _safe_check(part: LoadedPart, accepted: list[dict[str, Any]], context: PartContext,
                opts: PreparedOptions) -> list[str]:
    if part.check is None:
        return []
    try:
        return list(part.check(accepted, context, opts) or [])
    except Exception as exc:
        return [f"check failed: {type(exc).__name__}: {exc}"]


def _safe_assemble(part: LoadedPart, opts: PreparedOptions, accepted: list[dict[str, Any]],
                   context: PartContext) -> Any:
    assemble = part.assemble or MODE_ASSEMBLE.get(part.definition.mode, MODE_ASSEMBLE["pick"])
    try:
        return assemble(opts, accepted, context)
    except Exception as exc:
        return {"error": f"assemble failed: {type(exc).__name__}: {exc}"}


# Default assemble, available to any part that just wants records from its picks (see blocks.assemble_from_picks).
def default_assemble(opts: PreparedOptions, accepted: list[dict[str, Any]], context: PartContext) -> list[dict]:
    return blocks.assemble_from_picks(opts, accepted)
