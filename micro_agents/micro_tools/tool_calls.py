"""Tool calls: catch a sub-agent that invents or misreports its tool use.

Each tool is one self-contained function: ``ctx`` (the run's evidence, given by the host and never
shown to the model) plus string arguments, returning JSON text. Standard library and
novous_steps.interface_novous_steps only.
"""
from __future__ import annotations

import json
import re

from novous_steps import interface_novous_steps as steps

CATEGORY = "Tool calls"
ARG_CHARS = 200      # long arguments (a file's content) are shortened: they name the call, they are not evidence
OUTPUT_CHARS = 300   # the start of what the tool returned, so a checker can compare a claim with it


def _short(value, limit: int) -> str:
    text = " ".join(str(value).split())
    return text if len(text) <= limit else f"{text[:limit]}… ({len(text)} characters)"


def _plain(content) -> str:
    """A tool's output as readable text: a JSON object as 'key: value; ...' with its strings decoded (no
    escaped backslashes or newlines), so a checker can quote it as the tool printed it."""
    try:
        data = json.loads(content)
    except (json.JSONDecodeError, TypeError):
        return str(content or "")
    if not isinstance(data, dict):
        return steps.evidence_text(content)
    parts = []
    for key, value in data.items():
        if value in (None, "", [], {}):
            continue
        shown = value if isinstance(value, (str, int, float, bool)) else steps.evidence_text(json.dumps(value))
        parts.append(f"{key}: {shown}")
    return "; ".join(parts)


def audit_tool_calls(ctx) -> str:
    """List the sub-agent's tool calls in this turn and check each against its tool's docstring.

    For every call: its arguments (long values shortened), whether they fit the tool's documented
    parameters and choices, whether the output has the documented "Returns JSON" shape (an empty
    result or an error fails), and the start of the output itself as readable text. Returns JSON:
    {calls: [{tool, args, input_ok, output_ok, output, problems}], error?}.
    """
    out = {"calls": []}
    calls = [r for r in ctx.turn if "scratchpad" not in r.tool]
    if not calls:
        out["error"] = "The sub-agent called no tools in this turn."
        return json.dumps(out, ensure_ascii=False)
    for result in calls[:12]:
        try:
            args = json.loads(result.args) if result.args else {}
        except json.JSONDecodeError:
            args = {"raw": result.args}
        shown = ({key: value if not isinstance(value, str) else _short(value, ARG_CHARS) for key, value in args.items()}
                 if isinstance(args, dict) else args)
        output = _short(_plain(result.content), OUTPUT_CHARS)
        spec = ctx.tool_spec(result.tool)
        if spec is None:
            out["calls"].append({"tool": result.tool, "args": shown, "input_ok": False, "output_ok": False,
                                 "output": output, "problems": [f"{result.tool} is not a known tool."]})
            continue
        inp = steps.check_input(spec, args, result.tool) if result.args else None
        outp = steps.check_output(spec, result.content)
        problems = ([] if inp is None else inp.problems) + outp.problems
        if inp is None:
            problems.insert(0, "Its arguments were not recorded, so only the output was checked.")
        out["calls"].append({"tool": result.tool, "args": shown, "input_ok": inp.ok if inp else None,
                             "output_ok": outp.ok, "output": output, "problems": problems})
    return json.dumps(out, ensure_ascii=False)


def check_claimed_tools(ctx, text: str) -> str:
    """Find tools the text says were used but that were not called in this turn.

    text: the sub-agent's result. A tool counts as claimed when its exact name appears in the text.
    Returns JSON: {claimed: [str], called: [str], invented: [str], error?}.
    """
    text = str(text or "")
    out = {"claimed": [], "called": [], "invented": []}
    if not text.strip():
        out["error"] = "Give the text to check."
        return json.dumps(out, ensure_ascii=False)
    called = sorted({r.tool for r in ctx.turn if "scratchpad" not in r.tool})
    claimed = sorted({tool for tool in ctx.known_tools if re.search(rf"\b{re.escape(tool)}\b", text)})
    out.update(claimed=claimed, called=called, invented=[tool for tool in claimed if tool not in called])
    return json.dumps(out, ensure_ascii=False)


def check_result_counts(ctx, text: str) -> str:
    """Check counts the text gives for tool results ("found 5 papers") against what the tools returned.

    text: the sub-agent's result. A count is a number (or one to twenty) before a word such as
    results, papers, sources, articles, pages, studies, links or references; it must equal the
    length of the main list (results, pages, ...) of one of this turn's tool results. Returns JSON:
    {claims: [{phrase, count, actual, ok}], error?}.
    """
    words = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
             "sixteen seventeen eighteen nineteen twenty").split()
    nouns = r"(?:results?|papers?|sources?|articles?|pages?|studies|study|links?|references?|items?|entries|hits?)"
    text = str(text or "")
    out = {"claims": []}
    if not text.strip():
        out["error"] = "Give the text to check."
        return json.dumps(out, ensure_ascii=False)
    actual = []
    for result in ctx.turn:
        try:
            data = json.loads(result.content)
        except (json.JSONDecodeError, TypeError):
            continue
        if isinstance(data, dict):
            lists = [value for value in data.values() if isinstance(value, list)]
            if lists:
                actual.append(len(lists[0]))
        elif isinstance(data, list):
            actual.append(len(data))
    pattern = re.compile(rf"\b(\d{{1,3}}|{'|'.join(words)})\s+(?:\w+\s+)?{nouns}\b", re.IGNORECASE)
    for match in pattern.finditer(text):
        raw = match.group(1).lower()
        count = int(raw) if raw.isdigit() else words.index(raw)
        out["claims"].append({"phrase": match.group(0), "count": count, "actual": actual,
                              "ok": bool(actual) and count in actual + [sum(actual)]})
    return json.dumps(out, ensure_ascii=False)


def check_search_results(ctx) -> str:
    """Check that this turn's web search (or database lookup) returned at least one result.

    Returns JSON: {error: str}. A missing, malformed, or unsuccessful search is an error. A factual_lookup
    counts: a topic plan's lookup:<db> sources are searched with it.
    """
    for result in ctx.turn:
        if result.tool not in ("internet_Search_URL_finder", "factual_lookup"):
            continue
        try:
            data = json.loads(result.content)
        except (json.JSONDecodeError, TypeError):
            continue
        if isinstance(data, dict) and not data.get("error") and isinstance(data.get("results"), list) and data["results"]:
            return json.dumps({"error": ""})
    return json.dumps({"error": "No successful internet_Search_URL_finder result was recorded in this turn."})


def check_page_results(ctx) -> str:
    """Check that this turn's webpage reader returned at least one non-empty page.

    Returns JSON: {error: str}. A missing, malformed, or unsuccessful scrape is an error.
    """
    for result in ctx.turn:
        if result.tool != "scrape_urls":
            continue
        try:
            data = json.loads(result.content)
        except (json.JSONDecodeError, TypeError):
            continue
        if isinstance(data, dict) and not data.get("error") and isinstance(data.get("pages"), list):
            if any(isinstance(page, dict) and str(page.get("text") or "").strip() for page in data["pages"]):
                return json.dumps({"error": ""})
    return json.dumps({"error": "No non-empty scrape_urls page was recorded in this turn."})


TOPIC_TOOLS = ("check_topic_readings", "check_topic_breakdown", "choose_topic_sources")


def check_topic_plan(ctx) -> str:
    """Check that the last Topic Explorer tool called this turn (check_topic_readings, check_topic_breakdown
    or choose_topic_sources) accepted the agent's lines (ok: true), and that a turn which checked readings
    made at most one factual_lookup, on Wikipedia (Topic Explorer plans; it does not search).

    Returns JSON: {error: str, found?: str}. No call, or a last call that rejected the lines, is an
    error; found says what was accepted, in words a checker can quote.
    """
    calls = [result for result in ctx.turn if result.tool in TOPIC_TOOLS]
    if not calls:
        return json.dumps({"error": f"No {', '.join(TOPIC_TOOLS[:-1])} or {TOPIC_TOOLS[-1]} result was recorded in this turn."})
    last = calls[-1]
    try:
        data = json.loads(last.content)
    except (json.JSONDecodeError, TypeError):
        data = {}
    if not isinstance(data, dict) or data.get("ok") is not True:
        problems = data.get("problems") if isinstance(data, dict) else None
        return json.dumps({"error": f"The last {last.tool} call rejected the lines"
                                    + (f": {'; '.join(map(str, problems))[:300]}" if problems else ".")},
                          ensure_ascii=False)
    if last.tool == "check_topic_readings":
        lookups = []
        for result in ctx.turn:
            if result.tool != "factual_lookup":
                continue
            try:
                args = json.loads(result.args) if isinstance(result.args, str) and result.args.strip() else result.args
            except (json.JSONDecodeError, TypeError):
                args = {}
            lookups.append(str((args or {}).get("source") or "wikipedia").strip().lower() if isinstance(args, dict) else "wikipedia")
        if len(lookups) > 1 or any(source != "wikipedia" for source in lookups):
            return json.dumps({"error": f"factual_lookup was called {len(lookups)} times ({', '.join(lookups)}): Topic "
                                        "Explorer does not search, so make one definition lookup with source "
                                        "wikipedia, no more."})
        readings = (data.get("interpretation") or {}).get("readings") or []
        found = f"check_topic_readings returned ok: true with {len(readings)} reading{'s' if len(readings) != 1 else ''}."
    elif last.tool == "check_topic_breakdown":
        readings = (data.get("plan") or {}).get("readings") or []
        subtopics = sum(len(reading.get("subtopics") or []) for reading in readings)
        found = f"check_topic_breakdown returned ok: true with {len(readings)} readings and {subtopics} subtopics."
    else:
        chosen = data.get("choices") or {}
        found = f"choose_topic_sources returned ok: true with sources for {len(chosen)} subtopic{'s' if len(chosen) != 1 else ''}."
    return json.dumps({"error": "", "found": found})


# (function, the arguments Python fills when it runs the tool by itself, or None when it cannot)
TOOLS = [
    (audit_tool_calls, lambda item: {}),
    (check_claimed_tools, lambda item: {"text": item.text} if item.text.strip() else None),
    (check_result_counts, lambda item: {"text": item.text} if item.text.strip() else None),
    (check_search_results, lambda item: {}),
    (check_page_results, lambda item: {}),
    (check_topic_plan, lambda item: {}),
]
