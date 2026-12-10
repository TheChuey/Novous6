"""Micro agents logic: the classes and functions behind ``interface_micro_agents``.

Sections (each was its own module before Novous5):

- definitions  YAML definitions: loaded, validated and saved. Shared ones live in
               library/micro_agents/<id>.yaml, a squad's own in library/squads/<squad>/micro/<id>.yaml;
               files whose name starts with "_" (the template) are not definitions. The host passes the
               folders, so this module knows no Novous paths.
- prompt       the generic micro agent prompt, filled from a definition, and each role's answer schema.
- micro tools  the registry of the deterministic Python checks only micro agents get; the tools themselves
               are one plugin module per category in ``micro_tools/``.
- runner       split the input into items, ask the model one item at a time, check every answer in Python,
               and combine a group (a sub-agent's micro agents) or a pair (for the Lead) run in parallel.

Imports only the standard library, PyYAML, this component's schemas and ``novous_steps.interface_novous_steps``.
"""

from __future__ import annotations

import inspect
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable, Iterable

import yaml

from novous_steps import interface_novous_steps as steps

from .micro_tools import citations as _citations, code_checks as _code_checks, evidence as _evidence
from .micro_tools import text as _text, tool_calls as _tool_calls
from .schemas_micro_agents import ERROR, FAIL, GroupResult, INPUTS, MAX_COMMANDS, MAX_ITEMS, MAX_TOOLS, MicroAgentDef, MicroHost, MicroItem, MicroResult, MicroTool, PASS, PairResult, ROLES, SkillCheck, UNCLEAR


# === definitions =====================================================================================

ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
PROMPT_WARN_CHARS = 800
FIELDS = ("id", "name", "role", "focus", "model", "tools", "always_run", "fail_when", "pass_when", "quotes_from", "strict", "input",
          "max_items", "policy", "example", "prompt", "skills", "commands")
QUOTES_FROM = ("any", "evidence")


def parse(text: str) -> dict:
    """The YAML mapping in ``text``; ValueError with a readable message otherwise."""
    try:
        data = yaml.safe_load(text or "")
    except yaml.YAMLError as exc:
        raise ValueError(f"The YAML could not be read: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError("A micro agent definition is a YAML mapping (key: value lines).")
    return data


def _names(value) -> list[str] | None:
    """A list of non-empty strings (each once, in order), or None when the value is not one."""
    if value in (None, ""):
        return []
    if not isinstance(value, list) or not all(isinstance(item, str) and item.strip() for item in value):
        return None
    return list(dict.fromkeys(item.strip() for item in value))


def _field_rules(name: str, value: Any, always_run: list[str], problems: list[str], example: str) -> list[str]:
    """fail_when or pass_when: "tool.field" rules over always_run tools whose docstring returns that field."""
    rules = value or []
    if not isinstance(rules, list) or not all(isinstance(rule, str) for rule in rules):
        problems.append(f"{name}: a list of tool.field rules, for example [{example}].")
        return []
    for rule in rules:
        tool, _, key = rule.partition(".")
        if not key or not tool:
            problems.append(f"{name}: '{rule}' is not tool.field, for example {example}.")
        elif tool not in always_run:
            problems.append(f"{name}: {tool} must be in always_run, so Python has its output before the model answers.")
        elif not re.search(rf"\b{re.escape(key)}\b", inspect.getdoc(MICRO_TOOLS[tool].function) or ""):
            problems.append(f"{name}: {tool}'s docstring returns no field '{key}'.")
    return rules


def validate(data: dict, tool_exists: Callable[[str], bool] | None = None,
             skill_check: SkillCheck | None = None) -> tuple[MicroAgentDef | None, list[str], list[str]]:
    """(definition or None, problems, warnings). A definition with problems cannot be saved or run.
    ``skill_check`` (from the host) checks its skills and commands exist."""
    problems: list[str] = []
    warnings: list[str] = []
    micro_id = str(data.get("id") or "").strip()
    if not ID_RE.match(micro_id):
        problems.append("id: lower-case letters, digits and dashes, starting with a letter or digit (max 64).")
    name = str(data.get("name") or "").strip()
    if not name:
        problems.append("name: give the micro agent a name.")
    role = str(data.get("role") or "checker").strip()
    if role not in ROLES:
        problems.append(f"role: one of {', '.join(ROLES)}.")
    focus = " ".join(str(data.get("focus") or "").split())
    if not focus:
        problems.append("focus: write its one job in one sentence.")
    elif len(focus) > 300:
        warnings.append("focus is long: a micro agent works best with one short job.")
    tools = data.get("tools") or []
    if not isinstance(tools, list) or not all(isinstance(t, str) for t in tools):
        problems.append("tools: a list of tool names, for example [factual_lookup].")
        tools = []
    if len(tools) > MAX_TOOLS:
        problems.append(f"tools: at most {MAX_TOOLS}; a micro agent is super-focused.")
    unknown = [t for t in tools if tool_exists and not tool_exists(t)]
    if unknown:
        problems.append(f"tools: unknown tool{'s' if len(unknown) != 1 else ''} {', '.join(unknown)}.")
    if role == "finder" and not tools:
        problems.append("tools: a finder needs at least one tool.")
    always_run = data.get("always_run") or []
    if not isinstance(always_run, list) or not all(isinstance(t, str) for t in always_run):
        problems.append("always_run: a list of tool names, for example [verify_numbers, check_links].")
        always_run = []

    for tool in always_run:
        if tool not in tools:
            problems.append(f"always_run: {tool} must also be in tools.")
        elif tool not in MICRO_TOOLS:
            problems.append(f"always_run: {tool} is not a micro tool; only micro tools can run by themselves.")
        elif not MICRO_TOOLS[tool].can_auto_run:
            problems.append(f"always_run: {tool} needs arguments only the micro agent can give; keep it in tools only.")
    fail_when = _field_rules("fail_when", data.get("fail_when"), always_run, problems, "check_claimed_tools.invented")
    pass_when = _field_rules("pass_when", data.get("pass_when"), always_run, problems, "check_topic_plan.found")
    if pass_when and role != "checker":
        problems.append("pass_when applies to checkers only.")
    skills, commands = _names(data.get("skills")), _names(data.get("commands"))
    if skills is None:
        problems.append("skills: a list of skill ids, for example [squad/python-env/requirements].")
        skills = []
    if commands is None:
        problems.append("commands: a list of skill command names, for example [install_requirements].")
        commands = []
    if len(commands) > MAX_COMMANDS:
        problems.append(f"commands: at most {MAX_COMMANDS}; a micro agent does one small job.")
    if role == "worker" and not (skills and commands):
        problems.append("A worker needs skills and the commands it runs (skills: [...], commands: [...]).")
    elif role in ("editor", "finder") and (skills or commands):
        problems.append(f"skills/commands: only a worker or a checker (a tester) runs skill commands, not a {role}.")
    elif bool(skills) != bool(commands):
        problems.append("skills and commands go together: list the skills and the commands to run from them.")
    if role == "worker" and (tools or always_run):
        warnings.append("A worker only runs its skill commands; its tools are not used.")
    if skills and commands and skill_check is not None and not problems:
        problems.extend(skill_check(skills, commands))
    quotes_from = str(data.get("quotes_from") or "any").strip()
    if quotes_from not in QUOTES_FROM:
        problems.append("quotes_from: any (the item, its evidence or the task) or evidence (only the evidence).")
    elif quotes_from == "evidence" and role != "checker":
        problems.append("quotes_from: evidence applies to checkers only.")
    strict = data.get("strict", False)
    if not isinstance(strict, bool):
        problems.append("strict: true or false.")
        strict = False
    elif strict and role != "checker":
        problems.append("strict: true applies to checkers only.")
    kind = str(data.get("input") or "work").strip()
    if kind not in INPUTS:
        problems.append(f"input: one of {', '.join(INPUTS)}.")
    try:
        max_items = int(data.get("max_items") or 6)
        if not 1 <= max_items <= MAX_ITEMS:
            raise ValueError
    except (TypeError, ValueError):
        problems.append(f"max_items: a whole number from 1 to {MAX_ITEMS}.")
        max_items = 6
    policy = data.get("policy") or {}
    if not isinstance(policy, dict):
        problems.append("policy: a mapping such as {attempts: 2, on_exhausted: error}.")
        policy = {}
    elif policy:
        attempts = policy.get("attempts", 2)
        if not isinstance(attempts, int) or isinstance(attempts, bool) or not 1 <= attempts <= 5:
            problems.append("policy.attempts: a whole number from 1 to 5.")
        if policy.get("on_exhausted", "error") not in ("error", "fail"):
            problems.append("policy.on_exhausted: error or fail.")
    prompt = str(data.get("prompt") or "")
    if len(prompt) > PROMPT_WARN_CHARS:
        warnings.append(f"The prompt is {len(prompt)} characters; small models follow short prompts (under "
                        f"{PROMPT_WARN_CHARS}) better.")
    if role != "worker" and not str(data.get("example") or "").strip():  # a worker's prompt shows its calls instead
        warnings.append("example: one worked example helps a small model a lot.")
    extra = [key for key in data if key not in FIELDS]
    if extra:
        warnings.append(f"Unknown keys are ignored: {', '.join(map(str, extra))}.")
    if problems:
        return None, problems, warnings
    return MicroAgentDef(id=micro_id, name=name, role=role, focus=focus, model=str(data.get("model") or "").strip(),
                         tools=list(tools), input=kind, max_items=max_items, example=str(data.get("example") or ""),
                         prompt=prompt, policy=dict(policy), always_run=list(always_run),
                         fail_when=list(fail_when), pass_when=list(pass_when), quotes_from=quotes_from, strict=strict,
                         skills=skills,
                         commands=commands), problems, warnings


def to_yaml(defn: MicroAgentDef) -> str:
    """A definition as YAML, in the field order of the template; empty optional fields left out."""
    data = {"id": defn.id, "name": defn.name, "role": defn.role, "focus": defn.focus}
    if defn.model:
        data["model"] = defn.model
    data["tools"] = defn.tools
    if defn.always_run:
        data["always_run"] = defn.always_run
    if defn.fail_when:
        data["fail_when"] = defn.fail_when
    if defn.pass_when:
        data["pass_when"] = defn.pass_when
    if defn.quotes_from != "any":
        data["quotes_from"] = defn.quotes_from
    if defn.strict:
        data["strict"] = True
    if defn.skills:
        data["skills"] = defn.skills
        data["commands"] = defn.commands
    data.update({"input": defn.input, "max_items": defn.max_items})
    if defn.policy:
        data["policy"] = defn.policy
    if defn.example:
        data["example"] = defn.example
    if defn.prompt:
        data["prompt"] = defn.prompt

    dumper = type("Dumper", (yaml.SafeDumper,), {})  # multi-line text as readable "|" blocks
    dumper.add_representer(str, lambda d, value: d.represent_scalar(
        "tag:yaml.org,2002:str", value, style="|" if "\n" in value else None))
    return yaml.dump(data, Dumper=dumper, sort_keys=False, allow_unicode=True, width=100)


def load_all(roots: Iterable[Path], tool_exists: Callable[[str], bool] | None = None,
             skill_check: SkillCheck | None = None) -> dict[str, MicroAgentDef]:
    """Every valid definition in the folders; a later folder's definition replaces an earlier one's."""
    found: dict[str, MicroAgentDef] = {}
    for root in roots:
        root = Path(root)
        if not root.is_dir():
            continue
        for path in sorted(root.glob("*.yaml")):
            if path.name.startswith("_"):
                continue
            try:
                defn, problems, _ = validate(parse(path.read_text(encoding="utf-8")), tool_exists, skill_check)
            except (OSError, ValueError):
                continue
            if defn is not None and defn.id == path.stem:
                defn.path = str(path)
                found[defn.id] = defn
    return found


def save(text: str, root: Path, tool_exists: Callable[[str], bool] | None = None,
         skill_check: SkillCheck | None = None) -> tuple[MicroAgentDef, list[str]]:
    """Validate YAML text and write it to <root>/<id>.yaml as written. ValueError lists the problems."""
    defn, problems, warnings = validate(parse(text), tool_exists, skill_check)
    if defn is None:
        raise ValueError("\n".join(problems))
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    path = root / f"{defn.id}.yaml"
    path.write_text(text if text.endswith("\n") else text + "\n", encoding="utf-8")
    defn.path = str(path)
    return defn, warnings


def delete(micro_id: str, root: Path) -> bool:
    if not ID_RE.match(str(micro_id or "")):
        return False
    path = Path(root) / f"{micro_id}.yaml"
    if not path.is_file():
        return False
    path.unlink()
    return True


# === prompt ==========================================================================================

GENERIC_PROMPT = """# {name}

## Your one job
{focus}

## What you receive
One item at a time: {input_description}. {tools_line}

## Rules
- Do only your one job. Ignore everything else in the item.
- Use only the item and your tool results, never your own memory.
- Quote the exact words your answer rests on.
- If you cannot decide from the evidence, answer "unclear". Never guess.
- Keep your reason to one sentence.

## Example
{example}

## Answer
Reply with JSON only, in this shape: {answer_shape}"""

INPUT_DESCRIPTIONS = {
    "work": "the sub-agent's whole result",
    "claims": "one sentence from the sub-agent's result that states a fact (a name, a number, a date or a quote)",
    "tool_calls": "the sub-agent's result together with one tool result it was given; check the result reports that "
                  "tool result faithfully",
    "code": "one block of code from the sub-agent's result, with the task it was written for",
    "task": "the task to carry out",
}

ANSWER_SCHEMAS: dict[str, dict[str, Any]] = {
    "checker": {"type": "object", "required": ["verdict", "reason", "quotes"], "properties": {
        "verdict": {"type": "string", "enum": ["pass", "fail", "unclear"]},
        "reason": {"type": "string"},
        "quotes": {"type": "array", "items": {"type": "string"}}}},
    "editor": {"type": "object", "required": ["text", "changes"], "properties": {
        "text": {"type": "string"},
        "changes": {"type": "array", "items": {"type": "string"}}}},
    "finder": {"type": "object", "required": ["answer", "quotes"], "properties": {
        "answer": {"type": "string"},
        "quotes": {"type": "array", "items": {"type": "string"}}}},
    # A worker (or a tester) running one skill command: the run_skill call itself.
    "worker": {"type": "object", "required": ["skill", "command", "args"], "properties": {
        "skill": {"type": "string"},
        "command": {"type": "string"},
        "args": {"type": "object"}}},
}

ANSWER_SHAPES = {
    "checker": '{"verdict": "pass" | "fail" | "unclear", "reason": "one sentence", "quotes": ["exact words from the item or evidence"]}',
    "editor": '{"text": "the whole item, edited", "changes": ["one line per change"]}',
    "finder": '{"answer": "...", "quotes": ["exact words from the tool result"]}',
    "worker": '{"skill": "the skill name exactly as shown", "command": "the command", "args": {"name": "value"}}',
}

# What a micro agent that runs skill commands (a worker, or a checker with commands) is told while it runs
# them; a tester is then given the generic prompt to judge the result.
COMMAND_PROMPT = """# {name}

## Your one job
{focus}

{skills}

## Rules
- Run only your own command, exactly as shown above: copy its skill and command, and fill any <argument>
  with the value the task or the work gives. Leave args as {{}} when the call shows none.
- Never write a RESULT line yourself: Novous runs the command and reads its RESULT line.

## Answer
Reply with JSON only, in this shape: {answer_shape}"""

SLOT = re.compile(r"\{(name|focus|input_description|tools_line|example|answer_shape)\}")


def answer_shape(defn: MicroAgentDef) -> str:
    """The answer shape the micro agent is shown; a checker whose quotes must come from the evidence is told so."""
    shape = ANSWER_SHAPES[defn.role]
    if defn.role == "checker" and defn.quotes_from == "evidence":
        shape = shape.replace("exact words from the item or evidence", "exact words from the Evidence, not from the item")
    return shape


def tools_line(defn: MicroAgentDef, specs: dict[str, Any] | None = None) -> str:
    """What the micro agent is told about its tools: the ones Python already ran for it (their results
    are in the Evidence) and the ones it may still call once."""
    if not defn.tools:
        return "You have no tools: decide from the item alone."
    ran = [tool for tool in defn.tools if tool in defn.always_run]
    left = [tool for tool in defn.tools if tool not in defn.always_run]
    parts = []
    for tool in left:
        spec = (specs or {}).get(tool)
        summary = getattr(spec, "summary", "") if spec is not None else ""
        parts.append(f"{tool}" + (f" ({summary.rstrip('.')})" if summary else ""))
    lines = []
    if ran:
        lines.append(f"Python already ran {', '.join(ran)} for you; their results are in the Evidence.")
    if parts:
        lines.append(f"You may call {' or '.join(parts)} once to find more evidence.")
    return " ".join(lines)


def build_prompt(defn: MicroAgentDef, specs: dict[str, Any] | None = None) -> str:
    """The definition's prompt (or the generic one) with its {slots} filled. Other braces stay as they are."""
    values = {
        "name": defn.name,
        "focus": defn.focus,
        "input_description": INPUT_DESCRIPTIONS.get(defn.input, defn.input),
        "tools_line": tools_line(defn, specs),
        "example": defn.example.strip() or "(none)",
        "answer_shape": answer_shape(defn),
    }
    return SLOT.sub(lambda match: values[match.group(1)], defn.prompt.strip() or GENERIC_PROMPT)


def item_message(defn: MicroAgentDef, label: str, text: str, evidence: str = "", task: str = "",
                 then: str = "") -> str:
    """The user message for one item; ``then`` replaces the closing "Reply with JSON" line."""
    parts = [f"Item ({label}):\n{text}"]
    if task:
        parts.insert(0, f"Task the work was for:\n{task}")
    if evidence:
        parts.append(f"Evidence:\n{evidence}")
    parts.append(then or f"Reply with JSON only: {answer_shape(defn)}")
    return "\n\n".join(parts)


def command_prompt(defn: MicroAgentDef, skills_text: str) -> str:
    """The system prompt while a micro agent runs its skill commands."""
    return (COMMAND_PROMPT.replace("{name}", defn.name).replace("{focus}", defn.focus)
            .replace("{skills}", skills_text.strip() or "## Skills\n(none could be loaded)")
            .replace("{answer_shape}", ANSWER_SHAPES["worker"]).replace("{{}}", "{}"))


def command_message(command: str, task: str = "", work: str = "", done: list[str] | None = None) -> str:
    """The user message asking for one command; ``done`` lists the RESULT lines of the commands it already ran."""
    parts = []
    if task:
        parts.append(f"Task the work was for:\n{task}")
    if work:
        parts.append(f"The sub-agent's result:\n{work}")
    if done:
        parts.append("Commands you already ran:\n" + "\n".join(f"- {line}" for line in done))
    parts.append(f"Run your command {command} now. Reply with JSON only: {ANSWER_SHAPES['worker']}")
    return "\n\n".join(parts)


def schema_text(role: str) -> str:
    return json.dumps(ANSWER_SCHEMAS[role])


# === micro tools registry ==========================================================================

# Micro tools: deterministic Python checks that only micro agents get, one plugin module per category in
# micro_tools/. Every tool is a self-contained function shaped like any Novous tool: string arguments, a
# docstring with its summary, argument choices and "Returns JSON: {...}" shape, and JSON text back. Its first
# argument, ``ctx`` (ToolContext: the run's evidence), is given by the host and never shown to the model. Each
# module lists its tools in ``TOOLS`` as (function, auto_args), where auto_args(item) gives the arguments Python
# fills when the tool runs by itself (``always_run``), or None when it cannot.
MICRO_TOOL_MODULES = (_tool_calls, _evidence, _citations, _code_checks, _text)
MICRO_TOOL_CATEGORIES = tuple(module.CATEGORY for module in MICRO_TOOL_MODULES)


def _params(function: Callable[..., str]) -> tuple[tuple[str, bool], ...]:
    found = list(inspect.signature(function).parameters.items())[1:]  # without ctx
    return tuple((name, param.default is inspect.Parameter.empty) for name, param in found)


MICRO_TOOLS: dict[str, MicroTool] = {
    function.__name__: MicroTool(function.__name__, module.CATEGORY, function, _params(function), auto, module)
    for module in MICRO_TOOL_MODULES for function, auto in module.TOOLS
}


def micro_tool_spec(name: str) -> Any:
    """A micro tool's ToolSpec, read from its docstring like any tool's."""
    tool = MICRO_TOOLS.get(name)
    return steps.tool_spec(name, inspect.getdoc(tool.function) or "", tool.params) if tool else None


def call_micro_tool(name: str, args: dict[str, Any], ctx: Any) -> str:
    """Run a micro tool with the run's evidence (``ctx``) and the model's (or Python's) arguments."""
    tool = MICRO_TOOLS[name]
    allowed = {param for param, _ in tool.params}
    return tool.function(ctx, **{key: value for key, value in dict(args or {}).items() if key in allowed})


def micro_tool_signature(name: str) -> str:
    tool = MICRO_TOOLS[name]
    return f"{name}({', '.join(p if required else f'{p}=…' for p, required in tool.params)})"


def micro_tool_source(name: str) -> list[dict[str, str]]:
    """For "View Python code": the tool's own function first, then its whole category module."""
    tool = MICRO_TOOLS[name]
    lines, start = inspect.getsourcelines(tool.function)
    path = Path(inspect.getsourcefile(tool.function))
    return [{"path": f"{path.name} · {name} (line {start})", "code": "".join(lines)},
            {"path": path.name, "code": path.read_text(encoding="utf-8")}]


# === runner ==========================================================================================

ITEM_CHARS = 4000
WORK_CHARS = 6000
REFERENCES_RE = re.compile(r"(?im)^[ \t#*]*(references|reference list|works cited|bibliography)[ \t*:]*$")
# A sentence ends at . ! or ? and a space, but not after "et al." or an initial ("J. Smith").
SENTENCE_RE = re.compile(r"(?<!\bal\.)(?<!\b[A-Z]\.)(?<=[.!?])\s+")
FENCE_RE = re.compile(r"```[\w+-]*\n(.*?)```", re.DOTALL)


def _cap(text: str, limit: int) -> str:
    text = str(text or "")
    return text if len(text) <= limit else text[:limit] + "…"


def _states_a_fact(sentence: str) -> bool:
    words = sentence.split()
    return (bool(re.search(r"\d", sentence)) or '"' in sentence or "“" in sentence
            or any(word[:1].isupper() for word in words[1:]))


# --- Items ----------------------------------------------------------------------------------------

def split_items(defn: MicroAgentDef, work: str, task: str = "", tool_results: Iterable[tuple[str, str]] = (),
                known_tools: Iterable[str] = ()) -> list[MicroItem]:
    """What a micro agent looks at, one item at a time, by its ``input`` kind."""
    work = str(work or "")
    limit = defn.max_items
    if defn.input == "task":
        return [MicroItem("the task", _cap(task or work, ITEM_CHARS))]
    if defn.input == "work":
        return [MicroItem("the result", _cap(work, WORK_CHARS))]
    if defn.input == "code":
        blocks = [block.strip() for block in FENCE_RE.findall(work) if block.strip()]
        if not blocks and re.search(r"^\s*(def |class |function |import |const |let |#include)", work, re.M):
            blocks = [work.strip()]
        return [MicroItem(f"code block {n}", _cap(block, ITEM_CHARS)) for n, block in enumerate(blocks[:limit], 1)]
    if defn.input == "claims":
        body = REFERENCES_RE.split(work, maxsplit=1)[0]
        sentences = []
        for line in body.splitlines():
            line = line.strip()
            if not line or (line.isupper() and len(line) < 80):  # empty lines and headings
                continue
            sentences.extend(part.strip() for part in SENTENCE_RE.split(line))
        claims = [s for s in sentences if len(s) >= 25 and _states_a_fact(s)]
        return [MicroItem(f"claim {n}", _cap(claim, 600)) for n, claim in enumerate(claims[:limit], 1)]
    if defn.input == "tool_calls":
        results = [(tool, content) for tool, content in tool_results if "scratchpad" not in str(tool)]
        called = {tool for tool, _ in results}
        items = []
        # Decided by Python without the model: a tool the result names but that never ran this turn.
        for tool in sorted(set(known_tools)):
            if tool not in called and re.search(rf"\b{re.escape(tool)}\b", work):
                items.append(MicroItem(f"claimed {tool}", _cap(work, ITEM_CHARS), verdict=FAIL))
        for n, (tool, content) in enumerate(results, 1):
            items.append(MicroItem(f"{tool} result {n}", _cap(work, ITEM_CHARS), evidence=_cap(content, ITEM_CHARS)))
        return items[:limit]
    return []


# --- One micro agent ------------------------------------------------------------------------------

def _tool_schema(tools: list[str]) -> dict[str, Any]:
    return {"type": "object", "required": ["tool", "args"],
            "properties": {"tool": {"type": "string", "enum": tools}, "args": {"type": "object"}}}


def _micro_output_check(tool: str, spec: Any, output: str) -> Any:
    """The docstring output check; for a micro tool an empty list is a finding ("no links"), not a failure."""
    verdict = steps.check_output(spec, output)
    if tool in MICRO_TOOLS and verdict.problems:
        kept = [problem for problem in verdict.problems if "returned no results" not in problem]
        verdict = type(verdict)("pass" if not kept else verdict.status, kept, verdict.attempts)
    return verdict


def _fail_when_findings(defn: MicroAgentDef, tool: str, output: str, rules: list[str] | None = None) -> list[str]:
    """The definition's fail_when rules (or the rules given, such as its pass_when) for this tool that its
    output meets: a field set to a non-empty list, text or true, e.g. 'check_claimed_tools found invented:
    run_python_code'."""
    rules = [rule.partition(".")[2] for rule in (defn.fail_when if rules is None else rules)
             if rule.partition(".")[0] == tool]
    if not rules:
        return []
    try:
        data = json.loads(output)
    except (json.JSONDecodeError, TypeError):
        return []
    found = []
    for key in rules:
        value = data.get(key) if isinstance(data, dict) else None
        if value:
            shown = ", ".join(map(str, value)) if isinstance(value, list) else str(value)
            found.append(f"{tool} found {key}: {_cap(shown, 200)}")
    return found


def _reply(status: str, problems: list[str], then: str) -> str:
    return json.dumps({"status": status, "problems": problems}, ensure_ascii=False) + f"\n\n{then}"


def _answer_problems(defn: MicroAgentDef, data: dict[str, Any], item: MicroItem, sources: str) -> list[str]:
    if defn.role == "checker":
        verdict = data.get("verdict")
        if verdict not in (PASS, FAIL, UNCLEAR):
            return ['"verdict" must be pass, fail or unclear.']
        if verdict == UNCLEAR:
            return []
        quotes = [str(q) for q in data.get("quotes") or [] if str(q).strip()]
        if not quotes:
            where = "the Evidence (not the item)" if defn.quotes_from == "evidence" else "the item or evidence"
            return [f"Give at least one quote: the exact words of {where} your verdict rests on."]
        return steps.check_claims(str(data.get("reason") or ""), quotes, sources).problems
    if defn.role == "editor":
        text = str(data.get("text") or "").strip()
        if not text:
            return ['"text" is empty: return the whole item, edited.']
        return [f"{problem} Do not add facts while editing." for problem in steps.new_facts(text, sources, "the original or its evidence")]
    return []


def _run_item(defn: MicroAgentDef, item: MicroItem, host: MicroHost, system: str, specs: dict[str, Any],
              policy: dict[str, Any], task: str, trace: list[dict[str, Any]]) -> dict[str, Any]:
    """One item: an optional tool call for evidence, then the answer, each checked and retried."""
    attempts = max(1, int(policy["attempts"]))
    record: dict[str, Any] = {"label": item.label, "status": PASS, "reason": "", "quotes": [], "problems": [], "attempts": 0}

    def note(step: str, attempt: int, **data: Any) -> None:
        trace.append({"item": item.label, "step": step, "attempt": attempt, **data})

    if item.verdict:  # decided in Python
        record.update(status=item.verdict, reason="the result names this tool, but it was not called in this turn",
                      decided_by="python")
        note("python_decides", 0, status=item.verdict, reason=record["reason"])
        return record
    ask = host.ask_for(defn.model or host.default_model)
    evidence = item.evidence
    record["tools_used"] = []
    found: list[str] = []  # fail_when findings: Python fails the item, the model is not asked
    passed: list[str] = []  # pass_when findings: when every rule is met and none failed, Python passes it
    # 1. The micro tools that serve its job run every time, in Python, before it answers.
    for tool in defn.always_run:
        entry = MICRO_TOOLS.get(tool)
        args = entry.auto_args(item) if entry and entry.auto_args else None
        if args is None:
            note("python_runs_tool", 0, tool=tool, skipped="nothing in this item for it to check")
            continue
        try:
            output = str(host.call_tool(tool, args))
            verdict = _micro_output_check(tool, specs.get(tool) or micro_tool_spec(tool), output)
        except Exception as exc:
            note("python_runs_tool", 0, tool=tool, args=args, error=str(exc))
            record["tools_used"].append({"tool": tool, "by": "python", "ok": False})
            if defn.strict:
                record.update(status=ERROR, reason=f"{tool} failed: {exc}")
                return record
            continue
        note("python_runs_tool", 0, tool=tool, args=args, output=_cap(output, ITEM_CHARS),
             status=verdict.status, problems=verdict.problems)
        record["tools_used"].append({"tool": tool, "by": "python", "ok": verdict.ok})
        findings = _fail_when_findings(defn, tool, output)
        if defn.strict and not verdict.ok and not findings:
            record.update(status=ERROR, reason=f"{tool} returned invalid output: {'; '.join(verdict.problems)}")
            return record
        evidence = "\n\n".join(part for part in (evidence, f"Tool result ({tool}, run by Python):\n{_cap(output, ITEM_CHARS)}") if part)
        found += findings
        passed += _fail_when_findings(defn, tool, output, defn.pass_when)
    if found:
        record.update(status=FAIL, reason="; ".join(found), decided_by="python")
        note("python_decides", 0, status=FAIL, reason=record["reason"])
        return record
    if defn.pass_when and len(passed) == len(defn.pass_when):
        record.update(status=PASS, reason="; ".join(passed), decided_by="python",
                      quotes=[finding.split(": ", 1)[-1] for finding in passed])
        note("python_decides", 0, status=PASS, reason=record["reason"])
        return record
    model_tools = [tool for tool in defn.tools if tool not in defn.always_run]
    messages = [{"role": "system", "content": system},
                {"role": "user", "content": item_message(defn, item.label, item.text, evidence, task)}]
    shown = 0

    def ask_json(step: str, attempt: int, schema: dict[str, Any]) -> dict[str, Any] | None:
        nonlocal shown
        sent = [dict(m) for m in messages[shown:]]
        try:
            data = ask(messages, schema)
        except ValueError as exc:
            note(step, attempt, sent=sent, error=f"not valid JSON: {exc}")
            shown = len(messages)
            return None
        messages.append({"role": "assistant", "content": json.dumps(data, ensure_ascii=False)})
        shown = len(messages)
        note(step, attempt, sent=sent, reply=data)
        return data

    problems: list[str] = []
    if model_tools:  # 2. one more piece of evidence with a tool it chooses
        messages[-1]["content"] = item_message(defn, item.label, item.text, evidence, task, then=(
            'First find evidence: reply with {"tool": "<name>", "args": {...}}.'))
        found = False
        for attempt in range(1, attempts + 1):
            data = ask_json("ask_tool", attempt, _tool_schema(model_tools))
            if data is None:
                problems = ["Your reply was not valid JSON."]
            else:
                tool, args = str(data.get("tool") or ""), data.get("args")
                spec = specs.get(tool)
                verdict = steps.check_input(spec, args, tool)
                note("check_input", attempt, status=verdict.status, problems=verdict.problems)
                problems = verdict.problems
                if verdict.ok:
                    try:
                        output = str(host.call_tool(tool, args))
                        note("call_tool", attempt, tool=tool, args=args, output=_cap(output, ITEM_CHARS))
                        verdict = _micro_output_check(tool, spec, output)
                        note("check_output", attempt, status=verdict.status, problems=verdict.problems)
                        problems = verdict.problems
                        record["tools_used"].append({"tool": tool, "by": "model", "ok": verdict.ok})
                        if verdict.ok:
                            evidence = "\n".join(part for part in (evidence, _cap(output, ITEM_CHARS)) if part)
                            found = True
                            break
                    except Exception as exc:
                        problems = [f"{tool} failed: {exc}"]
                        note("call_tool", attempt, tool=tool, args=args, error=str(exc))
            messages.append({"role": "user", "content": _reply(FAIL, problems, "Fix the tool call.")})
        if not found:
            record.update(status=policy["on_exhausted"], problems=problems, attempts=attempts,
                          reason="could not get evidence from its tool")
            return record
        messages.append({"role": "user", "content": f"Tool result (evidence):\n{_cap(evidence, ITEM_CHARS)}\n\n"
                                                    f"Now answer for the item. Reply with JSON only: {answer_shape(defn)}"})
    # Where quotes, links and numbers must come from: by default the item, its evidence and the task; with
    # quotes_from: evidence, only the evidence, so a checker's pass cannot rest on the sub-agent's own words.
    sources = (evidence if defn.role == "checker" and defn.quotes_from == "evidence"
               else "\n".join((item.text, evidence, task)))
    for attempt in range(1, attempts + 1):  # 3. the answer, checked
        data = ask_json("ask_answer", attempt, ANSWER_SCHEMAS[defn.role])
        problems = ["Your reply was not valid JSON."] if data is None else _answer_problems(defn, data, item, sources)
        note("check_answer", attempt, status=PASS if not problems else FAIL, problems=problems)
        record["attempts"] = attempt
        if not problems:
            if defn.role == "checker":
                record.update(status=data["verdict"], reason=str(data.get("reason") or ""),
                              quotes=[str(q) for q in data.get("quotes") or []])
            else:
                record.update(status=PASS, text=str(data["text"]).strip(),
                              changes=[str(c) for c in data.get("changes") or []])
            return record
        messages.append({"role": "user", "content": _reply(FAIL, problems, "Answer again, fixing exactly these problems.")})
    record.update(status=policy["on_exhausted"], problems=problems)
    return record


# --- Skill commands (a worker, or a checker that is a tester) ---------------------------------------------

def _skill_result(output: str) -> dict[str, Any]:
    try:
        data = json.loads(output)
    except (TypeError, json.JSONDecodeError):
        return {"status": "ERROR", "problem": "the skill call returned no JSON"}
    return data if isinstance(data, dict) else {"status": "ERROR", "problem": "the skill call returned no JSON object"}


def _ran(data: dict[str, Any]) -> bool:
    """The command ran: PASS, BLOCKED, or it started and then failed (a refused call did not run)."""
    return data.get("status") in ("PASS", "BLOCKED") or data.get("seconds") is not None


def _run_commands(defn: MicroAgentDef, host: MicroHost, task: str, work: str, policy: dict[str, Any],
                  result: MicroResult) -> tuple[dict[str, Any], str]:
    """Its commands, in order: the model writes each run_skill call, Python checks it is that command and has
    the host run it; a refused call is sent back (up to the policy's attempts). The status is decided in
    Python: pass only when every command printed PASS; it stops at the first one that did not.
    Returns (the item record, the commands' output as evidence)."""
    attempts = max(1, int(policy["attempts"]))
    record: dict[str, Any] = {"label": "its commands", "status": PASS, "reason": "", "quotes": [], "problems": [],
                              "attempts": 0, "decided_by": "python", "tools_used": []}
    lines: list[str] = []
    evidence: list[str] = []

    def note(step: str, attempt: int, **data: Any) -> None:
        result.trace.append({"item": record["label"], "step": step, "attempt": attempt, **data})

    try:
        ask = host.ask_for(defn.model or host.default_model)
        system = command_prompt(defn, host.skill_prompt(defn.skills, defn.commands))
    except Exception as exc:  # a host without skills
        record.update(status=ERROR, reason=f"its skills could not be loaded: {exc}")
        return record, ""
    for name in defn.commands:
        command = name.rpartition(":")[2].strip().removesuffix("()")
        messages = [{"role": "system", "content": system},
                    {"role": "user", "content": command_message(command, task, _cap(work, ITEM_CHARS), lines)}]
        data: dict[str, Any] | None = None
        problems: list[str] = []
        for attempt in range(1, attempts + 1):
            record["attempts"] += 1
            try:
                answer = ask(messages, ANSWER_SCHEMAS["worker"])
            except ValueError as exc:
                problems = [f"Your reply was not valid JSON: {exc}"]
                note("ask_call", attempt, error=problems[0])
                messages.append({"role": "user", "content": _reply(FAIL, problems, "Reply with JSON only.")})
                continue
            messages.append({"role": "assistant", "content": json.dumps(answer, ensure_ascii=False)})
            asked = str(answer.get("command") or "").strip().removesuffix("()")
            if asked != command:
                problems = [f'Run your command "{command}" now, not "{asked or "nothing"}".']
                note("check_call", attempt, call=answer, problems=problems)
            else:
                try:
                    output = str(host.run_skill(defn.id, defn.skills, defn.commands, str(answer.get("skill") or answer.get("script") or ""),
                                                command, answer.get("args") or {}))
                except Exception as exc:
                    output = json.dumps({"status": "ERROR", "problem": f"the host could not run it: {exc}"})
                found = _skill_result(output)
                note("run_skill", attempt, call=answer, output=_cap(output, ITEM_CHARS), status=found.get("status"))
                if _ran(found):
                    data = found
                    result.tool_results.append(("run_skill", output))
                    break
                problems = [str(found.get("problem") or "Novous refused the call.")]
            messages.append({"role": "user", "content": _reply(FAIL, problems, "Fix the call; reply with JSON only.")})
        record["tools_used"].append({"tool": f"run_skill {command}", "by": "model",
                                     "ok": bool(data) and data.get("status") == "PASS"})
        if data is None:
            record.update(status=FAIL, reason=f"it did not run {command}: {'; '.join(problems)}", problems=problems)
            return record, "\n\n".join(evidence)
        line = str(data.get("result") or "")
        shown = line or f"{command} -> {data.get('status')}: {data.get('problem') or 'no RESULT line'}"
        lines.append(shown)
        record["quotes"].append(shown)
        evidence.append(f"Tool result (run_skill {command}, run by Novous):\n{_cap(str(data.get('output') or shown), ITEM_CHARS)}")
        if data.get("status") != "PASS":
            record.update(status=FAIL, reason=shown)
            return record, "\n\n".join(evidence)
    record["reason"] = "; ".join(lines)
    return record, "\n\n".join(evidence)


def run_micro(defn: MicroAgentDef, items: list[MicroItem], host: MicroHost, task: str = "",
              policy: dict[str, Any] | None = None) -> MicroResult:
    policy = {**steps.POLICY, **defn.policy, **(policy or {})}
    started = time.perf_counter()
    specs = {tool: host.tool_spec(tool) for tool in defn.tools}
    system = build_prompt(defn, specs)
    result = MicroResult(defn.id, defn.name, defn.role)
    if defn.commands:  # 0. a worker or a tester runs its skill commands first; Python reads their status
        record, ran = _run_commands(defn, host, task, items[0].text if items else "", policy, result)
        result.items.append(record)
        if defn.role == "worker" or record["status"] != PASS:
            result.status = record["status"]
            result.seconds = round(time.perf_counter() - started, 1)
            return result
        items = [MicroItem(item.label, item.text, "\n\n".join(part for part in (ran, item.evidence) if part), item.verdict)
                 for item in items]
    if defn.role == "finder":
        ask = host.ask_for(defn.model or host.default_model)
        for item in items:
            run = steps.run_micro_tool(item.text, {t: s for t, s in specs.items() if s is not None}, ask,
                                       host.call_tool, policy, system=system)
            result.trace.extend({"item": item.label, **step} for step in run.trace)
            result.items.append({"label": item.label, "status": run.verdict.status, "reason": run.answer,
                                 "quotes": run.quotes, "problems": run.verdict.problems, "attempts": run.verdict.attempts})
            result.answer = run.answer
    else:
        for item in items:
            result.items.append(_run_item(defn, item, host, system, specs, policy, task, result.trace))
    if defn.strict and not result.items:
        result.items.append({"label": "input", "status": ERROR, "reason": "nothing to check",
                             "quotes": [], "problems": []})
    statuses = [item["status"] for item in result.items]
    result.status = (FAIL if FAIL in statuses else ERROR if ERROR in statuses
                     else UNCLEAR if UNCLEAR in statuses else PASS)
    if defn.role == "editor" and defn.input == "work" and result.status == PASS and result.items:
        result.text = result.items[0].get("text")
    result.seconds = round(time.perf_counter() - started, 1)
    return result


# --- Groups (a sub-agent's micro agents) and pairs (for the Lead) ---------------------------------

def _parallel(defns: list[MicroAgentDef], work, host: MicroHost) -> list[MicroResult]:
    if not defns:
        return []
    with ThreadPoolExecutor(max_workers=min(4, len(defns))) as pool:
        return list(pool.map(work, defns))


def run_group(defns: list[MicroAgentDef], host: MicroHost, work: str, task: str = "",
              tool_results: Iterable[tuple[str, str]] = (), known_tools: Iterable[str] = ()) -> GroupResult:
    """A sub-agent's micro agents on its result: its workers first, one at a time in their order (each
    sees what the ones before it ran), then the others in parallel, seeing the workers' commands too. A
    worker's or a checker's fail fails the group; after a failed worker the others do not run."""
    tool_results, known_tools = list(tool_results), list(known_tools)
    results: list[MicroResult] = []
    stopped: MicroResult | None = None
    for defn in [d for d in defns if d.role == "worker"]:
        done = run_micro(defn, split_items(defn, work, task, tool_results, known_tools), host, task)
        results.append(done)
        tool_results.extend(done.tool_results)
        if done.status != PASS:
            stopped = done
            break
    others = [d for d in defns if d.role != "worker"]
    if stopped is None:
        results += _parallel(others, lambda d: run_micro(d, split_items(d, work, task, tool_results, known_tools),
                                                         host, task), host)
    group = GroupResult(results=results)
    if stopped is not None and others:
        group.notes.append(f"[{', '.join(d.name for d in others)}] skipped: {stopped.name} did not pass.")
    definitions = {d.id: d for d in defns}
    for result in results:
        # A worker that did not pass did not do its job, whatever the reason: that fails the group too.
        strict = definitions[result.micro_id].strict
        if (result.role == "checker" and (result.status == FAIL or (strict and result.status != PASS))) \
                or (result.role == "worker" and result.status != PASS):
            group.problems.extend(f"[{result.name}] {item['label']}: {item.get('reason') or '; '.join(item['problems'])}"
                                  + (f" (quote: \"{item['quotes'][0]}\")" if item.get("quotes") else "")
                                  for item in result.items
                                  if item["status"] == FAIL or ((strict or result.role == "worker")
                                                               and item["status"] != PASS))
        elif result.status in (UNCLEAR, ERROR):
            group.notes.append(f"[{result.name}] {result.status}: "
                               + ("; ".join(result.reasons()) or "it could not decide from the evidence"))
        if result.role == "editor" and result.text and group.text is None:
            group.text = result.text
    group.status = FAIL if group.problems else PASS
    return group


def _same(a: MicroResult, b: MicroResult) -> bool:
    if a.status != b.status:
        return False
    if a.role == "finder" and b.role == "finder":
        x, y = " ".join(a.answer.lower().split()), " ".join(b.answer.lower().split())
        return bool(x and y) and (x in y or y in x)
    return True


def run_pair(defns: list[MicroAgentDef], host: MicroHost, task: str, work: str = "",
             tool_results: Iterable[tuple[str, str]] = (), known_tools: Iterable[str] = ()) -> PairResult:
    """Two micro agents in parallel on one task; Python compares them for the Lead."""
    if len(defns) != 2:
        raise ValueError("A micro pair has exactly two micro agents.")
    tool_results, known_tools = list(tool_results), list(known_tools)
    first, second = _parallel(defns, lambda d: run_micro(
        d, split_items(d, work or task, task, tool_results, known_tools), host, task), host)
    agree = _same(first, second)

    def line(result: MicroResult) -> str:
        said = result.answer or "; ".join(f"{i['label']}: {i['status']} — {i.get('reason') or '; '.join(i['problems'])}"
                                          for i in result.items) or "(nothing)"
        return f"{result.name} ({result.status}, {result.seconds}s): {said}"

    summary = (f"Micro pair {first.name} + {second.name}: they {'AGREE' if agree else 'DISAGREE'}.\n"
               f"- {line(first)}\n- {line(second)}")
    return PairResult(first, second, agree, summary)
