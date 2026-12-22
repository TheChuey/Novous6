"""Unit tests for the Novus7 parts runtime: the three blocks and run_part. No Ollama: the model turn
is a stub that returns fixed lines."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from parts import (
    Contract,
    PartContext,
    PartTask,
    PreparedOptions,
    assemble_from_picks,
    check_choices,
    is_part,
    load_part,
    options,
    read_definition,
    run_part,
)
from parts.logic_parts import LoadedPart, PartError
from parts.schemas_parts import Limits, PartDefinition

ROOT = Path(__file__).resolve().parents[1]


# --- blocks.options ---------------------------------------------------------------------------

def test_options_numbers_groups_and_letters_passages():
    opts = options([{"title": "Page", "url": "u", "passages": ["first", "second"]}])
    assert len(opts.groups) == 1
    group = opts.groups[0]
    assert group.id == "1"
    assert [p.letter for p in group.passages] == ["a", "b"]
    assert "1 — Page" in opts.render() and "a) first" in opts.render()


def test_options_drops_empty_and_respects_char_cap():
    opts = options([{"passages": ["", "   ", "kept"]}], cap_chars=4)
    # "kept" (4 chars) fits; empties are dropped.
    texts = [p.text for p in opts.groups[0].passages]
    assert texts == ["kept"]


def test_options_empty_when_no_passages():
    assert options([{"passages": []}]).empty


# --- blocks.check_choices ----------------------------------------------------------------------

def _two_passage_opts():
    return options([{"id": "1", "url": "u", "title": "T", "passages": ["alpha", "beta"]}])


def test_check_choices_accepts_pick_and_skip():
    opts = _two_passage_opts()
    result = check_choices("PICK 1 a\nSKIP 1 the rest is off-topic", opts)
    assert result.ok
    assert result.accepted[0]["text"] == "alpha"
    assert result.skipped[0]["why"].startswith("the rest")


def test_check_choices_accepts_none_as_the_exit():
    result = check_choices("NONE nothing on the page fits", _two_passage_opts())
    assert result.ok and result.none and "nothing" in result.none_reason


def test_check_choices_names_unknown_group_and_letter():
    opts = _two_passage_opts()
    assert any("no group '9'" in p for p in check_choices("PICK 9 a", opts).problems)
    assert any("no passage 'z'" in p for p in check_choices("PICK 1 z", opts).problems)


def test_check_choices_rejects_a_reply_with_no_line():
    assert check_choices("I think the first one is good.", _two_passage_opts()).problems


def test_check_choices_flags_duplicate_picks():
    assert any("duplicate" in p for p in check_choices("PICK 1 a\nPICK 1 a", _two_passage_opts()).problems)


# --- blocks.assemble_from_picks ----------------------------------------------------------------

def test_assemble_pulls_quote_url_title_from_options_not_the_model():
    opts = _two_passage_opts()
    accepted = check_choices("PICK 1 a", opts).accepted
    records = assemble_from_picks(opts, accepted)
    assert records == [{"group_id": "1", "letter": "a", "quote": "alpha", "url": "u", "title": "T", "page": ""}]


# --- Contract ----------------------------------------------------------------------------------

def test_contract_satisfies_same_kind_or_any():
    assert Contract(kind="passages").satisfies(Contract(kind="passages"))
    assert Contract(kind="passages").satisfies(Contract(kind="any"))
    assert not Contract(kind="passages").satisfies(Contract(kind="url"))


# --- run_part with a stub model ----------------------------------------------------------------

def _stub_part(reply_lines, retries=1):
    """A tiny in-memory part: two passages, assemble = records, no extra check."""
    definition = PartDefinition(
        id="stub", objective="pick", input_contract=Contract(kind="text"),
        output_contract=Contract(kind="passages"), options="letters", output_line="PICK 1 <letter>",
        exit="NONE <why>", limits=Limits(retries=retries),
    )

    def prepare(task, context):
        return options([{"id": "1", "url": "u", "title": "T", "passages": ["alpha", "beta"]}])

    def assemble(opts, accepted, context):
        return assemble_from_picks(opts, accepted)

    return LoadedPart(definition=definition, folder=ROOT, prepare=prepare, assemble=assemble, check=None)


def test_run_part_success_builds_the_deliverable_from_picks():
    part = _stub_part(["PICK 1 a"])
    ctx = PartContext(ask=lambda system, user: "PICK 1 a")
    result = run_part(part, PartTask(question="q"), ctx)
    assert result.status == "success"
    assert result.deliverable[0]["quote"] == "alpha"
    assert result.retries_used == 0


def test_run_part_none_is_nothing_found():
    part = _stub_part([])
    ctx = PartContext(ask=lambda system, user: "NONE nothing fits")
    result = run_part(part, PartTask(question="q"), ctx)
    assert result.status == "nothing_found"
    assert result.deliverable == []


def test_run_part_retries_once_then_succeeds():
    part = _stub_part([], retries=1)
    replies = iter(["I like the first one", "PICK 1 b"])
    ctx = PartContext(ask=lambda system, user: next(replies))
    result = run_part(part, PartTask(question="q"), ctx)
    assert result.status == "success" and result.retries_used == 1
    assert result.deliverable[0]["quote"] == "beta"


def test_run_part_unfixable_reply_is_error():
    part = _stub_part([], retries=1)
    ctx = PartContext(ask=lambda system, user: "no idea")
    result = run_part(part, PartTask(question="q"), ctx)
    assert result.status == "error" and result.problems


def test_run_part_empty_options_is_nothing_found():
    definition = PartDefinition(
        id="stub", objective="pick", input_contract=Contract(kind="text"),
        output_contract=Contract(kind="passages"), options="x", output_line="PICK 1 <letter>", exit="NONE <why>",
    )
    part = LoadedPart(definition=definition, folder=ROOT,
                      prepare=lambda task, ctx: PreparedOptions(),
                      assemble=lambda opts, acc, ctx: [], check=None)
    asked = []
    ctx = PartContext(ask=lambda system, user: asked.append(1) or "PICK 1 a")
    result = run_part(part, PartTask(question="q"), ctx)
    assert result.status == "nothing_found"
    assert asked == []  # the model is never called when there are no options


def test_run_part_extra_check_can_fail_the_pick():
    part = _stub_part(["PICK 1 a"])
    part.check = lambda accepted, ctx, opts: ["alpha is not really supported"]
    ctx = PartContext(ask=lambda system, user: "PICK 1 a")
    result = run_part(part, PartTask(question="q"), ctx)
    assert result.status == "error" and "not really supported" in result.problems[0]


# --- part_code: the "View Python code" payload ------------------------------------------------

def test_part_code_lists_yaml_and_modules():
    from agent_diagnostics.parts_diagnostics import part_code

    result = part_code("page-reader")
    names = [f["path"].rsplit("/", 1)[-1] for f in result["files"]]
    assert names[0] == "agent.yaml"          # agent.yaml always first
    assert "prepare.py" in names
    assert "assemble.py" in names            # page-reader ships its own assemble
    assert "check.py" in names               # and its own check
    assert all(entry["code"] for entry in result["files"])
    assert result["id"] == "page-reader"


def test_part_code_notes_mode_defaults_when_modules_absent():
    from agent_diagnostics.parts_diagnostics import part_code

    result = part_code("file-finder")
    names = [f["path"].rsplit("/", 1)[-1] for f in result["files"]]
    assert "prepare.py" in names
    assert "check.py" not in names           # file-finder has no extra check module
    assert "mode check" in result["note"]


def test_part_code_unknown_part_raises():
    from agent_diagnostics.parts_diagnostics import part_code

    with pytest.raises(PartError):
        part_code("no-such-part")
