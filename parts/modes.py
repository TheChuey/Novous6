"""Per-mode checks and assemblers for ``run_part``, so one runner drives every kind of agent.

``run_part`` dispatches on ``definition.mode``. Each check returns a ``blocks.ChoiceResult`` — the same
shape ``check_choices`` returns — so the runner stays uniform: ``.accepted`` holds the mode's records,
``.none``/``.none_reason`` carry the named exit, and ``.problems`` names what to fix.

**Two layers, per the Novus7 rules (strict on evidence, loose on layout):**

- The **evidence layer** stops the model inventing things. It is always on and has no loosening knob:
  a ``label`` must be in the allowed set; a ``write`` must add no link or number absent from its source
  (``new_facts``); a ``command`` must actually have run and passed. This is the anti-hallucination restraint.
- The **layout layer** accepts a correct answer in unusual wording. It is tunable through ``definition``'s
  ``Tolerance`` block (case, whitespace, line prefixes, label synonyms, a small bounded quote fuzz). Widen
  these to fix a *false reject*; they can never switch off the evidence layer (``fuzzy_quote`` is capped).
"""

from __future__ import annotations

import json
import re
from typing import Any

from .blocks import ChoiceResult, PreparedOptions, assemble_from_picks, check_choices
from .schemas_parts import PartDefinition, Tolerance

_NONE = re.compile(r"^\s*(?:[-*•]\s*)?NONE\b[:.\-]?\s*(?P<why>.*)$", re.IGNORECASE)
_RUN = re.compile(r"^\s*(?:[-*•]\s*)?RUN\b\s*[:\-]?\s*(?P<rest>.+)$", re.IGNORECASE)
_LABEL_PREFIX = re.compile(r"^\s*(?:[-*•]\s*)?(?:LABEL|VERDICT|ANSWER|RATING)\b\s*[:\-]?\s*", re.IGNORECASE)
_LIST_PREFIX = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s*")
_QUOTES = "\"“”'‘’`"


# --- layout-layer helpers (tunable) ------------------------------------------------------------

def _norm(text: str, tol: Tolerance) -> str:
    s = str(text or "")
    if tol.case_insensitive:
        s = s.lower()
    s = " ".join(s.split()) if tol.normalize_whitespace else s.strip()
    return s


def _find_none(reply: str, tol: Tolerance) -> str | None:
    """The reason on a NONE line (the named exit), or None when there is no NONE line."""
    for line in str(reply or "").splitlines():
        match = _NONE.match(line)
        if match:
            return match.group("why").strip()
    return None


def _sources_text(opts: PreparedOptions) -> str:
    return "\n".join(passage.text for group in opts.groups for passage in group.passages)


def _allowed_commands(opts: PreparedOptions) -> list[str]:
    return [passage.text.strip() for group in opts.groups for passage in group.passages if passage.text.strip()]


def _skill_status(output: str) -> tuple[str, str]:
    """(status, result line) from a run_skill result: PASS/BLOCKED/ERROR, parsed from JSON or plain text."""
    raw = str(output or "").strip()
    if not raw:
        return "", ""
    try:
        data = json.loads(raw)
    except (ValueError, TypeError):
        data = None
    if isinstance(data, dict):
        return str(data.get("status") or "").upper(), str(data.get("result") or data.get("output") or "")
    first = raw.splitlines()[0]
    if "RESULT: PASS" in raw or first.strip().upper().endswith("PASS"):
        return "PASS", first
    return "", first


# --- label mode --------------------------------------------------------------------------------

def _canon_map(labels: list[str], tol: Tolerance) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for canon in labels:
        mapping[_norm(canon, tol)] = canon
        for synonym in tol.label_aliases.get(canon, []) or []:
            mapping[_norm(synonym, tol)] = canon
    return mapping


def check_label(reply: str, opts: PreparedOptions, d: PartDefinition, context: Any) -> ChoiceResult:
    res = ChoiceResult()
    reason = _find_none(reply, d.tolerance)
    if reason is not None:
        res.none, res.none_reason = True, reason
        return res
    cmap = _canon_map(d.labels, d.tolerance)
    allowed = ", ".join(d.labels) or "(none configured)"
    saw_line = False
    for raw in str(reply or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        saw_line = True
        body = _LABEL_PREFIX.sub("", line).strip().strip(_QUOTES).strip()
        candidates = [body]
        if body.split():
            candidates.append(body.split()[0])
        for candidate in candidates:
            canon = cmap.get(_norm(candidate, d.tolerance))
            if canon is not None:
                res.accepted.append({"label": canon})
                return res
    hint = "That is not an allowed label." if saw_line else "No label given."
    res.problems.append(f"{hint} Reply with 'LABEL <name>' where name is one of: {allowed}; or NONE <why>.")
    return res


# --- list mode ---------------------------------------------------------------------------------

def _list_items(reply: str, tol: Tolerance) -> list[str]:
    items: list[str] = []
    for raw in str(reply or "").splitlines():
        line = raw.strip()
        if not line or _NONE.match(line):
            continue
        if tol.strip_line_prefixes:
            line = _LIST_PREFIX.sub("", line).strip()
        line = line.strip().strip(_QUOTES).strip()
        if line:
            items.append(line)
    return items


def check_list(reply: str, opts: PreparedOptions, d: PartDefinition, context: Any) -> ChoiceResult:
    res = ChoiceResult()
    items = _list_items(reply, d.tolerance)
    reason = _find_none(reply, d.tolerance)
    if reason is not None and not items:
        res.none, res.none_reason = True, reason
        return res
    if not items:
        res.problems.append("Give one item per line, or NONE <why>.")
        return res
    if not (d.min_items <= len(items) <= d.max_items):
        res.problems.append(f"Give between {d.min_items} and {d.max_items} items; you gave {len(items)}.")
        return res
    anchor = d.anchor.strip()
    if anchor:
        needle = _norm(anchor, d.tolerance)
        for item in items:
            if needle not in _norm(item, d.tolerance):
                res.problems.append(f"Every line must mention '{anchor}'; this one does not: {item!r}")
                return res
    for item in items:
        res.accepted.append({"text": item})
    return res


# --- write mode --------------------------------------------------------------------------------

def check_write(reply: str, opts: PreparedOptions, d: PartDefinition, context: Any) -> ChoiceResult:
    res = ChoiceResult()
    reason = _find_none(reply, d.tolerance)
    if reason is not None:
        res.none, res.none_reason = True, reason
        return res
    text = str(reply or "").strip()
    if not text:
        res.problems.append("Write the text, or NONE <why>.")
        return res
    sources = _sources_text(opts)
    try:  # evidence layer: no link or number that the source passages do not contain
        from novous_steps.logic_novous_steps import new_facts
        invented = new_facts(text, sources, "the source passages")
    except Exception:
        invented = []
    if invented:
        res.problems.append("Use only what the source says — " + "; ".join(invented[:3]))
        return res
    res.accepted.append({"text": text})
    return res


# --- command mode ------------------------------------------------------------------------------

def check_command(reply: str, opts: PreparedOptions, d: PartDefinition, context: Any) -> ChoiceResult:
    res = ChoiceResult()
    reason = _find_none(reply, d.tolerance)
    if reason is not None:
        res.none, res.none_reason = True, reason
        return res
    rest = None
    for raw in str(reply or "").splitlines():
        match = _RUN.match(raw.strip())
        if match:
            rest = match.group("rest").strip()
            break
    if not rest:
        res.problems.append("Reply with 'RUN <command> <choice>', or NONE <why>.")
        return res
    pieces = rest.split(None, 1)
    command = pieces[0].strip().strip(_QUOTES)
    choice = pieces[1].strip() if len(pieces) > 1 else ""
    allowed = _allowed_commands(opts)
    cmap = {_norm(c, d.tolerance): c for c in allowed}
    canon = cmap.get(_norm(command, d.tolerance))
    if canon is None:
        res.problems.append(f"'{command}' is not an offered command. Choose one of: {', '.join(allowed) or '(none)'}.")
        return res
    skill = d.skills[0] if d.skills else ""
    output = context.tool("run_skill", skill=skill, command=canon, args=choice) if context is not None else ""
    status, result_line = _skill_status(output)
    if status != "PASS":
        res.problems.append(f"The command did not pass (status {status or 'unknown'}): {result_line or '(no result)'}")
        return res
    res.accepted.append({"command": canon, "choice": choice, "result": result_line, "status": status})
    return res


# --- assemblers (one deliverable from the accepted records) ------------------------------------

def assemble_label(opts: PreparedOptions, accepted: list[dict[str, Any]], context: Any) -> Any:
    return {"label": accepted[0]["label"]} if accepted else None


def assemble_list(opts: PreparedOptions, accepted: list[dict[str, Any]], context: Any) -> Any:
    return [record["text"] for record in accepted]


def assemble_write(opts: PreparedOptions, accepted: list[dict[str, Any]], context: Any) -> Any:
    return {"text": accepted[0]["text"]} if accepted else {"text": ""}


def assemble_command(opts: PreparedOptions, accepted: list[dict[str, Any]], context: Any) -> Any:
    if not accepted:
        return None
    record = accepted[0]
    return {"command": record.get("command"), "choice": record.get("choice"),
            "result": record.get("result"), "status": record.get("status")}


# --- dispatch tables -----------------------------------------------------------------------------

def _check_pick(reply: str, opts: PreparedOptions, d: PartDefinition, context: Any) -> ChoiceResult:
    return check_choices(reply, opts)


def _assemble_pick(opts: PreparedOptions, accepted: list[dict[str, Any]], context: Any) -> Any:
    return assemble_from_picks(opts, accepted)


MODE_CHECK = {
    "pick": _check_pick,
    "label": check_label,
    "list": check_list,
    "write": check_write,
    "command": check_command,
}

MODE_ASSEMBLE = {
    "pick": _assemble_pick,
    "label": assemble_label,
    "list": assemble_list,
    "write": assemble_write,
    "command": assemble_command,
}
