"""The run_part output modes and the two-layer checks. No Ollama.

Each test proves the Novus7 split: the **evidence layer** rejects invented content even with tolerance
maxed (anti-hallucination), while the **layout layer** accepts a correct-but-oddly-formatted answer when
the ``tolerance`` knob is set (no false reject). Plus the "small limits" (tool budget + timeout) fire.
"""

from __future__ import annotations

import time

import pytest

from parts import (
    Contract,
    PartBudgetError,
    PartContext,
    PartTask,
    PreparedOptions,
    Tolerance,
    options,
    run_part,
)
from parts.logic_parts import LoadedPart
from parts.modes import check_command, check_label, check_list, check_write
from parts.schemas_parts import Limits, PartDefinition


def _def(mode, **kw):
    base = dict(id="t", objective="do one thing", mode=mode,
                input_contract=Contract(kind="text"), output_contract=Contract(kind="text"),
                options="x", output_line="LINE", exit="NONE <why>")
    base.update(kw)
    return PartDefinition(**base)


# --- label mode --------------------------------------------------------------------------------

def test_label_accepts_a_valid_label_and_names_it():
    d = _def("label", labels=["KEEP", "DROP"])
    res = check_label("LABEL KEEP", PreparedOptions(), d, None)
    assert res.ok and res.accepted == [{"label": "KEEP"}]


def test_label_none_is_the_named_exit():
    d = _def("label", labels=["KEEP", "DROP"])
    res = check_label("NONE cannot tell", PreparedOptions(), d, None)
    assert res.none and "cannot tell" in res.none_reason


def test_label_layout_tolerance_accepts_a_synonym_and_odd_case():
    # Layout layer: an alias and lower case should be accepted, not falsely rejected.
    d = _def("label", labels=["KEEP", "DROP"],
             tolerance=Tolerance(label_aliases={"KEEP": ["relevant", "yes"]}))
    assert check_label("label: relevant", PreparedOptions(), d, None).accepted == [{"label": "KEEP"}]
    assert check_label("YES", PreparedOptions(), d, None).accepted == [{"label": "KEEP"}]


def test_label_evidence_layer_refuses_a_label_outside_the_set():
    # Evidence layer: a label the agent did not offer is refused no matter the tolerance.
    d = _def("label", labels=["KEEP", "DROP"],
             tolerance=Tolerance(label_aliases={"KEEP": ["anything"]}, fuzzy_quote=0.15))
    res = check_label("LABEL MAYBE", PreparedOptions(), d, None)
    assert not res.ok and "not an allowed label" in res.problems[0]


# --- list mode ---------------------------------------------------------------------------------

def test_list_accepts_the_right_count_stripping_bullets():
    d = _def("list", min_items=3, max_items=6)
    res = check_list("1. first\n2. second\n- third", PreparedOptions(), d, None)
    assert res.ok and [a["text"] for a in res.accepted] == ["first", "second", "third"]


def test_list_rejects_too_few_items():
    d = _def("list", min_items=3, max_items=6)
    res = check_list("only one", PreparedOptions(), d, None)
    assert not res.ok and "between 3 and 6" in res.problems[0]


def test_list_anchor_is_enforced_when_set():
    d = _def("list", min_items=2, max_items=5, anchor="measles")
    good = check_list("measles incubation\nmeasles symptoms", PreparedOptions(), d, None)
    bad = check_list("measles incubation\nflu symptoms", PreparedOptions(), d, None)
    assert good.ok and not bad.ok and "measles" in bad.problems[0]


def test_list_none_with_no_items_is_the_exit():
    d = _def("list", min_items=3, max_items=6)
    res = check_list("NONE cannot split this", PreparedOptions(), d, None)
    assert res.none and "cannot split" in res.none_reason


# --- write mode --------------------------------------------------------------------------------

def _sources():
    return options([{"id": "1", "passages": ["Measles incubates in about ten to fourteen days."]}])


def test_write_accepts_text_grounded_in_the_source():
    d = _def("write")
    res = check_write("Measles takes about ten to fourteen days to incubate.", _sources(), d, None)
    assert res.ok and res.accepted[0]["text"].startswith("Measles takes")


def test_write_evidence_layer_refuses_an_invented_number_even_with_tolerance_maxed():
    d = _def("write", tolerance=Tolerance(fuzzy_quote=0.15, normalize_whitespace=True))
    res = check_write("Measles affected 900 children in 2026.", _sources(), d, None)
    assert not res.ok and "Use only what the source says" in res.problems[0]


def test_write_none_is_the_named_exit():
    d = _def("write")
    res = check_write("NONE nothing to write", _sources(), d, None)
    assert res.none and "nothing to write" in res.none_reason


# --- command mode ------------------------------------------------------------------------------

class _FakeCtx:
    """A stand-in context whose tool() returns one canned run_skill output."""

    def __init__(self, output):
        self._output = output
        self.calls = []

    def tool(self, name, **args):
        self.calls.append((name, args))
        return self._output


def _commands():
    return options([{"id": "1", "passages": ["pytest", "ruff"]}])


def test_command_runs_and_passes():
    d = _def("command", skills=["project-tests"])
    ctx = _FakeCtx('{"status": "PASS", "result": "RESULT: PASS 3 passed"}')
    res = check_command("RUN pytest all", _commands(), d, ctx)
    assert res.ok and res.accepted[0]["command"] == "pytest"
    assert ctx.calls and ctx.calls[0][0] == "run_skill"


def test_command_that_does_not_pass_is_a_problem():
    d = _def("command", skills=["project-tests"])
    ctx = _FakeCtx('{"status": "ERROR", "result": "RESULT: FAIL"}')
    res = check_command("RUN pytest all", _commands(), d, ctx)
    assert not res.ok and "did not pass" in res.problems[0]


def test_command_outside_the_offered_set_is_refused():
    d = _def("command", skills=["project-tests"])
    res = check_command("RUN deploy prod", _commands(), d, _FakeCtx(""))
    assert not res.problems or "not an offered command" in res.problems[0]
    assert not res.ok


def test_command_none_is_the_named_exit():
    d = _def("command", skills=["project-tests"])
    res = check_command("NONE no command fits", _commands(), d, _FakeCtx(""))
    assert res.none and "no command fits" in res.none_reason


# --- small limits (enforced by run_part / PartContext) -----------------------------------------

def _stub_part(prepare, mode="pick", limits=None):
    definition = _def(mode, limits=limits or Limits())
    return LoadedPart(definition=definition, folder=None, prepare=prepare, assemble=None, check=None)


def test_tool_budget_is_enforced_and_becomes_an_error():
    def prepare(task, ctx):
        for _ in range(5):
            ctx.tool("x")
        return options([{"id": "1", "passages": ["a"]}])

    part = _stub_part(prepare, limits=Limits(max_tool_rounds=2))
    ctx = PartContext(ask=lambda s, u: "PICK 1 a", run_tool=lambda n, a: "")
    result = run_part(part, PartTask(question="q"), ctx)
    assert result.status == "error" and "budget" in result.problems[0]


def test_deadline_makes_a_later_tool_call_raise():
    ctx = PartContext(ask=lambda s, u: "", run_tool=lambda n, a: "")
    ctx.deadline = time.monotonic() - 1  # already past
    with pytest.raises(PartBudgetError):
        ctx.tool("x")


def test_timeout_during_the_loop_becomes_an_error():
    def prepare(task, ctx):
        return options([{"id": "1", "passages": ["a"]}])

    part = _stub_part(prepare, limits=Limits(timeout_s=1))

    def slow_ask(system, user):
        time.sleep(1.2)
        return "PICK 1 a"

    ctx = PartContext(ask=slow_ask)
    result = run_part(part, PartTask(question="q"), ctx)
    assert result.status == "error" and "timed out" in result.problems[0]
