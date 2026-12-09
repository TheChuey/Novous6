"""Novous steps logic: the functions behind ``interface_novous_steps``.

Sections (each was its own module before Novous5):

- toolspec  read what a tool promises from its signature and docstring: the choices a parameter accepts
            and the documented return shape (``Returns JSON: {...}``). The host passes the docstring and the
            parameters, so this module never imports a tool.
- checks    deterministic checks of a tool call, each returning a Verdict: ``check_input`` (the arguments
            match the signature and docstring), ``check_output`` (the output matches the documented shape),
            ``check_claims`` (what a model says it found is really in the tool's output).
- bridge    the exchange between a micro agent (a small LLM) and Python: ask for a tool call, check the
            input, call the tool, check the output, ask for the answer, check its quotes; failed checks are
            sent back until the policy's attempts run out. Also runs a pipeline step under the error policy.

The pipeline steps themselves are plugin modules in ``steps/``. Standard library only; nothing from Novous.
"""

from __future__ import annotations

import json
import re
import unicodedata
from typing import Any, Iterable

from .schemas_novous_steps import Ask, BridgeRun, CallTool, ERROR, FAIL, Field, PASS, POLICY, StepInput, StepOutput, ToolCall, ToolSpec, Verdict


# === toolspec ========================================================================================

CHOICE_WORD = re.compile(r"^[a-z][a-z0-9_-]*$")


def _without_brackets(text: str) -> str:
    """Text with every (...) group removed, nested ones too."""
    out, depth = [], 0
    for ch in text:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        elif depth == 0:
            out.append(ch)
    return "".join(out)


def choices_for(param: str, doc: str) -> list[str]:
    """The values the docstring lists for ``param``; [] when it lists none."""
    match = re.search(rf"(?m)(?:^|(?<=\.\s))[ \t]*{re.escape(param)}\b[^:\n.]{{0,40}}:", doc)
    if not match:
        return []
    rest = _without_brackets(doc[match.end():])
    sentence = re.split(r"\.(?:\s|$)", rest, maxsplit=1)[0]
    words = []
    for part in re.split(r",", " ".join(sentence.split())):
        part = re.sub(r"^(?:or|and)\s+", "", part.strip()).strip()
        if not part:
            continue
        if not CHOICE_WORD.match(part):
            return []  # prose such as "a JSON list", not a list of values
        words.append(part)
    return words if len(words) >= 2 else []


def _shape_text(doc: str) -> str | None:
    """The {...} after "Returns JSON:", with balanced braces; None when the docstring has none."""
    match = re.search(r"Returns JSON:\s*", doc)
    if not match or match.end() >= len(doc) or doc[match.end()] != "{":
        return None
    depth = 0
    for index in range(match.end(), len(doc)):
        depth += {"{": 1, "}": -1}.get(doc[index], 0)
        if depth == 0:
            return doc[match.end():index + 1]
    return None


def parse_shape(text: str) -> dict[str, Field]:
    """'{a, b?, c: [{d, e?}]}' -> {'a': Field(), 'b': Field(optional=True), 'c': Field(is_list=True, items=...)}."""
    pos = 0

    def skip() -> None:
        nonlocal pos
        while pos < len(text) and text[pos] in " \t\r\n":
            pos += 1

    def obj() -> dict[str, Field]:
        nonlocal pos
        skip()
        if pos >= len(text) or text[pos] != "{":
            raise ValueError("expected {")
        pos += 1
        keys: dict[str, Field] = {}
        while True:
            skip()
            if pos < len(text) and text[pos] == "}":
                pos += 1
                return keys
            match = re.compile(r"[A-Za-z_][\w-]*").match(text, pos)
            if not match:
                raise ValueError(f"expected a key at {pos}")
            name, pos = match.group(), match.end()
            optional = pos < len(text) and text[pos] == "?"
            pos += optional
            skip()
            items, is_list = None, False
            if pos < len(text) and text[pos] == ":":
                pos += 1
                skip()
                if text.startswith("[", pos):
                    is_list, pos = True, pos + 1
                    skip()
                    if text.startswith("{", pos):
                        items = obj()
                    depth = 1  # skip to the list's closing bracket
                    while pos < len(text) and depth:
                        depth += {"[": 1, "]": -1}.get(text[pos], 0)
                        pos += 1
                elif text.startswith("{", pos):
                    obj()  # a nested object: its keys are not checked
                else:
                    while pos < len(text) and text[pos] not in ",}":
                        pos += 1
            keys[name] = Field(optional=optional, items=items, is_list=is_list)
            skip()
            if pos < len(text) and text[pos] == ",":
                pos += 1

    return obj()


def spec_from(name: str, doc: str, params: Iterable[tuple[str, bool]]) -> ToolSpec:
    """A ToolSpec from a tool's docstring and its (parameter name, required) pairs."""
    doc = str(doc or "")
    shape_text = _shape_text(doc)
    try:
        returns = parse_shape(shape_text) if shape_text else None
    except ValueError:
        returns = None
    return ToolSpec(
        name=name,
        summary=doc.strip().splitlines()[0] if doc.strip() else "",
        params={param: {"required": bool(required), "choices": choices_for(param, doc)} for param, required in params},
        returns=returns,
    )


# === checks ==========================================================================================

URL_RE = re.compile(r"https?://[^\s\"'<>()\[\]]+", re.IGNORECASE)
# Numbers worth checking: three digits or more (years, figures). A count such as "3 papers" is
# derived by the model, so it is not in the output text and is not checked here.
NUMBER_RE = re.compile(r"(?<![\w.])\d{3,}(?:[.,]\d+)*(?![\w])")
SHOW = 120


def _verdict(problems: list[str]) -> Verdict:
    return Verdict(PASS if not problems else FAIL, problems)


def _short(value: Any) -> str:
    text = " ".join(str(value).split())
    return text[:SHOW] + ("…" if len(text) > SHOW else "")


def normalise(text: Any) -> str:
    """For comparing: accents and case dropped, curly quotes straightened, white space collapsed, and
    backslash escapes undone, so a quote of E:\\OLD\\x matches a tool's JSON output of E:\\\\OLD\\\\x."""
    value = unicodedata.normalize("NFKD", str(text or ""))
    value = "".join(ch for ch in value if not unicodedata.combining(ch)).lower()
    value = value.translate(str.maketrans({"“": '"', "”": '"', "‘": "'", "’": "'", "–": "-", "—": "-"}))
    value = re.sub(r"\\+([\\\"'/])", r"\1", value)  # \\ \" \' \/ (however often escaped) -> the character
    return " ".join(value.split())


def plain_url(url: str) -> str:
    return re.sub(r"^https?://(www\.)?", "", url.strip().rstrip(".,;:").lower()).rstrip("/")


# --- Input --------------------------------------------------------------------------------------

def check_input(spec: ToolSpec | None, args: Any, tool: str = "") -> Verdict:
    if spec is None:
        return _verdict([f"There is no tool named '{tool}'. Use one of the listed tools."])
    if not isinstance(args, dict):
        return _verdict([f"The arguments for {spec.name} must be an object with named values, not {_short(args)}."])
    problems = []
    for name, info in spec.params.items():
        value = args.get(name)
        if info.get("required") and (value is None or str(value).strip() == ""):
            problems.append(f"{spec.name} needs the argument '{name}'.")
        choices = info.get("choices") or []
        if value not in (None, "") and choices and str(value).strip().lower() not in choices:
            problems.append(f"'{name}' was '{_short(value)}'; {spec.name} accepts only: {', '.join(choices)}.")
    for name in args:
        if name not in spec.params:
            problems.append(f"{spec.name} has no argument '{name}'; its arguments are: {', '.join(spec.params) or 'none'}.")
    return _verdict(problems)


# --- Output -------------------------------------------------------------------------------------

def check_output(spec: ToolSpec, output: str) -> Verdict:
    """Against the docstring's "Returns JSON" shape; with no documented shape only an empty output fails."""
    text = str(output or "")
    if not text.strip():
        return _verdict([f"{spec.name} returned nothing."])
    if spec.returns is None:
        return _verdict([])
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return _verdict([f"{spec.name} should return JSON but returned: {_short(text)}"])
    if not isinstance(data, dict):
        return _verdict([f"{spec.name} should return a JSON object but returned: {_short(text)}"])
    if data.get("error"):
        return _verdict([f"{spec.name} returned an error: {_short(data['error'])}"])
    problems = [f"{spec.name}'s output has no '{key}', which its docstring promises."
                for key, field in spec.returns.items() if not field.optional and key not in data]
    lists = [(key, field) for key, field in spec.returns.items() if field.is_list]
    if lists:
        # The first documented list is the tool's main result (results, pages, ...).
        key, field = lists[0]
        items = data.get(key)
        if isinstance(items, list) and not items:
            problems.append(f"{spec.name} returned no results ('{key}' is empty).")
        elif isinstance(items, list) and field.items:
            for index, item in enumerate(items[:10]):
                missing = [name for name, sub in field.items.items()
                           if not sub.optional and not (isinstance(item, dict) and name in item)]
                if missing:
                    problems.append(f"{spec.name}'s {key}[{index}] has no {', '.join(missing)}.")
    return _verdict(problems)


# --- Claims -------------------------------------------------------------------------------------

def _strings(value: Any) -> Iterable[str]:
    if isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)
    elif value is not None:
        yield str(value)


def evidence_text(output: str) -> str:
    """A tool output as plain text: JSON values joined (escapes decoded), or the text itself."""
    try:
        return "\n".join(_strings(json.loads(output)))
    except (json.JSONDecodeError, TypeError):
        return str(output or "")


def check_claims(answer: str, quotes: list[str], output: str) -> Verdict:
    """Every quote, and every URL and number in the answer and quotes, is in the tool's output."""
    evidence = evidence_text(output)
    plain = normalise(evidence)
    problems = []
    quotes = [str(q) for q in quotes or [] if str(q).strip()]
    if str(answer or "").strip() and not quotes:
        problems.append("Give at least one quote: the exact words from the tool result your answer rests on.")
    for quote in quotes:
        # Models often wrap a quote in quotation marks or shorten it with "…": the marks are not
        # part of the quote, and each piece around an ellipsis must be in the result.
        pieces = [normalise(piece) for piece in re.split(r"\s*(?:…|\.\.\.)\s*", quote.strip().strip("\"“”'‘’").strip())]
        if not all(piece in plain for piece in pieces if piece):
            problems.append(f"The quote \"{_short(quote)}\" is not in the tool result; quote its exact words.")
    problems.extend(new_facts(f"{answer}\n" + "\n".join(quotes), evidence, "the tool result"))
    return _verdict(problems)


def new_facts(text: str, sources: str, where: str = "the sources") -> list[str]:
    """Links and numbers (three digits or more) in ``text`` that ``sources`` does not contain."""
    plain = normalise(sources)
    urls = {plain_url(url) for url in URL_RE.findall(sources)}
    problems = []
    for url in dict.fromkeys(URL_RE.findall(text)):
        if plain_url(url) not in urls and plain_url(url) not in plain:
            problems.append(f"The link {url} is not in {where}.")
    for number in dict.fromkeys(NUMBER_RE.findall(URL_RE.sub(" ", text))):
        if number not in sources and number.replace(",", "") not in sources:
            problems.append(f"The number {number} is not in {where}.")
    return problems


# --- Test conditions: what a run should have done -------------------------------------------------

def check_expectations(expect: dict[str, Any], status: str, tool: str, args: dict[str, Any] | None,
                       answer: str) -> Verdict:
    """Compare one micro agent run with a test condition. Every key is optional:

        tool             the tool it should call
        args             {name: text}: each argument should contain that text (case and accents ignored)
        answer_contains  [text, ...]: each should be in the answer
        status           the verdict the run should end with (pass, fail or error)
    """
    expect = expect or {}
    problems = []
    if expect.get("tool") and expect["tool"] != tool:
        problems.append(f"Expected the tool {expect['tool']}, but it called {tool or 'no tool'}.")
    for name, wanted in (expect.get("args") or {}).items():
        got = (args or {}).get(name)
        if got is None:
            problems.append(f"Expected the argument '{name}' to contain '{wanted}', but it was not given.")
        elif normalise(wanted) not in normalise(got):
            problems.append(f"Expected the argument '{name}' to contain '{wanted}', but it was '{_short(got)}'.")
    for wanted in expect.get("answer_contains") or []:
        if str(wanted).strip() and normalise(wanted) not in normalise(answer):
            problems.append(f"Expected the answer to contain '{wanted}', but it was '{_short(answer) or '(none)'}'.")
    if expect.get("status") and expect["status"] != status:
        problems.append(f"Expected the run to end with {expect['status']}, but it ended with {status}.")
    return _verdict(problems)


# === bridge ==========================================================================================

RESULT_CHARS = 6000

SYSTEM = ("You are a micro agent: you do one small task with one tool call and answer from the tool's result only. "
          "Reply with JSON only, in exactly the shape asked for.")


def call_schema(specs: dict[str, ToolSpec]) -> dict[str, Any]:
    return {"type": "object", "required": ["tool", "args"], "properties": {
        "tool": {"type": "string", "enum": sorted(specs)},
        "args": {"type": "object"}}}


ANSWER_SCHEMA = {"type": "object", "required": ["answer", "quotes"], "properties": {
    "answer": {"type": "string"},
    "quotes": {"type": "array", "items": {"type": "string"}}}}


def tool_lines(specs: dict[str, ToolSpec]) -> str:
    lines = []
    for spec in specs.values():
        args = []
        for name, info in spec.params.items():
            note = "required" if info.get("required") else "optional"
            if info.get("choices"):
                note += f", one of: {', '.join(info['choices'])}"
            args.append(f"{name} ({note})")
        lines.append(f"- {spec.name}: {spec.summary} Arguments: {'; '.join(args) or 'none'}.")
    return "\n".join(lines)


def reply(status: str, problems: list[str], result: str = "") -> str:
    """Python's one message shape back to the micro agent."""
    capped = result[:RESULT_CHARS] + ("…" if len(result) > RESULT_CHARS else "")
    return json.dumps({"status": status, "problems": problems, "result": capped}, ensure_ascii=False)


def run_micro_tool(task: str, specs: dict[str, ToolSpec], ask: Ask, call_tool: CallTool,
                   policy: dict[str, Any] | None = None, system: str = SYSTEM) -> BridgeRun:
    """``system``: the micro agent's own prompt (the micro_agents component passes a definition's)."""
    policy = {**POLICY, **(policy or {})}
    attempts = max(1, int(policy["attempts"]))
    run = BridgeRun(Verdict())
    messages = [{"role": "system", "content": system or SYSTEM},
                {"role": "user", "content": f"Task: {task}\n\nTools:\n{tool_lines(specs)}\n\n"
                                            'Reply with {"tool": "<name>", "args": {...}} to run one tool.'}]

    def note(step: str, attempt: int, **data: Any) -> None:
        run.trace.append({"step": step, "attempt": attempt, **data})

    shown = 0  # messages already shown in the trace: each ask shows only what is new since the last reply

    def ask_json(step: str, attempt: int, schema: dict[str, Any]) -> dict[str, Any] | None:
        nonlocal shown
        sent = [dict(message) for message in messages[shown:]]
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

    def send_back(problems: list[str], result: str = "", then: str = "") -> None:
        messages.append({"role": "user", "content": reply("fail", problems, result) + (f"\n\n{then}" if then else "")})

    def give_up(problems: list[str], attempt: int) -> BridgeRun:
        run.verdict = Verdict(policy["on_exhausted"], problems, attempt)
        return run

    # 1-4: the tool call, its input and its output.
    problems: list[str] = []
    output = ""
    for attempt in range(1, attempts + 1):
        data = ask_json("ask_call", attempt, call_schema(specs))
        if data is None:
            problems = ["Your reply was not valid JSON."]
            send_back(problems, then='Reply with {"tool": "<name>", "args": {...}}.')
            continue
        tool, args = str(data.get("tool") or ""), data.get("args")
        verdict = check_input(specs.get(tool), args, tool)
        note("check_input", attempt, status=verdict.status, problems=verdict.problems)
        if not verdict.ok:
            problems = verdict.problems
            send_back(problems, then="Fix the tool call.")
            continue
        try:
            output = str(call_tool(tool, args))
            run.call = ToolCall(tool, args, output)
            note("call_tool", attempt, tool=tool, args=args, output=output[:RESULT_CHARS])
        except Exception as exc:
            run.call = ToolCall(tool, args, error=str(exc))
            note("call_tool", attempt, tool=tool, args=args, error=str(exc))
            problems = [f"{tool} failed: {exc}"]
            send_back(problems, then="Try the call again, with other arguments if they caused it.")
            continue
        verdict = check_output(specs[tool], output)
        note("check_output", attempt, status=verdict.status, problems=verdict.problems)
        if not verdict.ok:
            problems = verdict.problems
            send_back(problems, output, then="Try the call again with other arguments, such as a broader query.")
            continue
        break
    else:
        return give_up(problems, attempts)

    # 5-6: the answer and its quotes against the real output.
    messages.append({"role": "user", "content": reply(PASS, [], output) + "\n\nAnswer the task from this result only. "
                     'Reply with {"answer": "...", "quotes": ["exact words from the result your answer rests on"]}.'})
    for attempt in range(1, attempts + 1):
        data = ask_json("ask_answer", attempt, ANSWER_SCHEMA)
        if data is None:
            problems = ["Your reply was not valid JSON."]
            send_back(problems, then='Reply with {"answer": "...", "quotes": [...]}.')
            continue
        run.answer = str(data.get("answer") or "")
        run.quotes = [str(q) for q in data.get("quotes") or []] if isinstance(data.get("quotes"), list) else []
        verdict = check_claims(run.answer, run.quotes, output)
        note("check_claims", attempt, status=verdict.status, problems=verdict.problems)
        if not verdict.ok:
            problems = verdict.problems
            send_back(problems, then="Answer again, quoting only exact words from the result.")
            continue
        run.verdict = Verdict(PASS, [], attempt)
        return run
    return give_up(problems, attempts)


def run_step(step: Any, step_input: StepInput, policy: dict[str, Any] | None = None) -> StepOutput:
    """A Python pipeline step under the policy: an exception is retried; after the last attempt the
    step reports an error instead of raising. A failed result (ok False) is not retried: that is the
    work failing, and the squad's own loop sends it back."""
    policy = {**POLICY, **(policy or {})}
    attempts = max(1, int(policy["attempts"]))
    last: Exception | None = None
    for _ in range(attempts):
        try:
            return step.run(step_input)
        except Exception as exc:
            last = exc
    return StepOutput(False, f"The {step.NAME} step stopped with an error after {attempts} attempt"
                             f"{'s' if attempts != 1 else ''}: {last}", error=policy["on_exhausted"] == ERROR)
