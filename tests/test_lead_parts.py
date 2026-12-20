"""The orchestrator's part path: LeadPattern._run_part_member, the per-item loop, and the contract
check between two part members. The model turn and the tool are stubbed, so no Ollama or network."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

import orchestration.logic_orchestration as lo
from parts import read_definition
from parts.schemas_parts import Contract, Limits, PartDefinition

NORMAL_FIND = (
    '{"url": "https://who.int/measles", "title": "Measles - WHO", "chars": 120, '
    '"terms": ["incubation", "period", "measles"], '
    '"passages": [{"at": 10, "text": "The incubation period of measles is about 10 to 14 days.", '
    '"matched": ["incubation", "period", "measles"]}]}'
)


@pytest.fixture
def patched(monkeypatch):
    """Stub the model (always 'PICK 1 a'), the tool (returns a recorded find_in_page), and the sinks."""
    monkeypatch.setattr(lo, "serialized_ollama_chat",
                        lambda **kw: {"message": {"content": "PICK 1 a"}})
    monkeypatch.setattr(lo.tool_catalog, "get_tools", lambda names: [lambda **a: NORMAL_FIND])
    monkeypatch.setattr(lo.telemetry_bus, "log_event", lambda *a, **k: None)
    monkeypatch.setattr(lo.squad_scratchpad, "post", lambda *a, **k: {"id": "e1"})
    monkeypatch.setattr(lo.codebuilder_run_state, "is_cancelled", lambda tid: False)


def _state(members, part_defs, deliverables=None, params=None, objective="Find the measles incubation period"):
    return SimpleNamespace(
        run=SimpleNamespace(trace_id="tr_test",
                            request=SimpleNamespace(parameters=params or {})),
        objective=objective,
        members=members,
        part_members=set(members),
        part_defs=part_defs,
        part_deliverables=deliverables or {},
        member_models={m: "" for m in members},
        nodes={},
        deadline=lo.time.monotonic() + 600,
    )


def _fake_part(part_id, in_kind, out_kind):
    return PartDefinition(
        id=part_id, objective="x", input_contract=Contract(kind=in_kind),
        output_contract=Contract(kind=out_kind), options="x", output_line="PICK 1 <letter>",
        exit="NONE <why>", limits=Limits(),
    )


def test_run_part_member_single_input_from_parameters(patched):
    pattern = lo.LeadPattern()
    pdef = read_definition("page-reader")
    state = _state(["page-reader"], {"page-reader": pdef},
                   params={"url": "https://who.int/measles"})
    task = {"id": "T1", "agent": "page-reader", "task": "What is the incubation period of measles?"}
    output, error = pattern._run_part_member(state, task, previous=None)
    assert error is None
    assert "incubation period of measles" in output
    assert state.part_deliverables["T1"][0]["url"] == "https://who.int/measles"


def test_per_item_loop_reads_one_url_each_from_the_previous_deliverable(patched):
    pattern = lo.LeadPattern()
    pdef = read_definition("page-reader")
    # The previous "find" step delivered two URLs; the Page Reader should run once per URL.
    prev_records = [{"url": "https://who.int/measles"}, {"url": "https://who.int/measles2"}]
    state = _state(["web-searcher", "page-reader"],
                   {"page-reader": pdef, "web-searcher": _fake_part("web-searcher", "query", "url")},
                   deliverables={"T1": prev_records})
    task = {"id": "T2", "agent": "page-reader", "task": "What is the incubation period?"}
    output, error = pattern._run_part_member(state, task, previous={"id": "T1", "agent": "web-searcher"})
    assert error is None
    # Both URLs were visited (the stub tool returns the same page), so two records.
    assert len(state.part_deliverables["T2"]) == 2


def test_contract_mismatch_between_parts_is_refused(patched):
    pattern = lo.LeadPattern()
    pdef = read_definition("page-reader")  # needs 'url'
    # Previous part produces 'passages', which does not satisfy 'url'.
    state = _state(["note-writer", "page-reader"],
                   {"page-reader": pdef, "note-writer": _fake_part("note-writer", "passage", "note")},
                   deliverables={"T1": [{"note": "something"}]})
    task = {"id": "T2", "agent": "page-reader", "task": "read it"}
    output, error = pattern._run_part_member(state, task, previous={"id": "T1", "agent": "note-writer"})
    assert output is None
    assert isinstance(error, RuntimeError) and "Contract mismatch" in str(error)


def test_part_items_maps_contract_kind_to_fields():
    pattern = lo.LeadPattern()
    passage_part = _fake_part("note-writer", "passage", "note")
    state = _state(["x", "note-writer"], {"note-writer": passage_part},
                   deliverables={"T1": [{"quote": "a quote", "url": "u"}, {"quote": "another"}]})
    items = pattern._part_items(state, passage_part, previous={"id": "T1", "agent": "x"})
    # Items carry the value under several aliases (passage/passages/text) so any prepare finds it.
    assert items == [
        {"passage": "a quote", "passages": ["a quote"], "text": "a quote", "url": "u"},
        {"passage": "another", "passages": ["another"], "text": "another", "url": ""},
    ]


def test_research_lite_squad_is_runnable_with_part_members():
    from orchestration.interface_orchestration import squad_registry, run_service
    from orchestration.schemas_orchestration import OrchestrationRequest
    squads = {s["squad_id"]: s for s in squad_registry.list_squads()}
    assert "research-lite" in squads
    squad = {**squads["research-lite"], "id": "research-lite"}
    assert squad["subagents"] == ["web-searcher", "page-reader"]
    run_service.check_runnable(squad)                      # members (parts), lead and pipeline all resolve
    pipeline = lo.LeadPattern.pipeline_for(squad)
    req = OrchestrationRequest(user_query="q", squad_id="research-lite", primary_agent="research-lite-lead")
    state = lo._LeadState(lo._PatternRun(req, "research-lite"), squad, pipeline)
    assert state.part_members == {"web-searcher", "page-reader"}


def test_tool_lock_blocks_a_url_other_than_the_items(patched):
    pattern = lo.LeadPattern()
    pdef = read_definition("page-reader")
    state = _state(["page-reader"], {"page-reader": pdef})
    context = pattern._part_context(state, "page-reader", "m", {"url": "https://who.int/measles"})
    blocked = context.run_tool("find_in_page", {"url": "https://evil.example/other"})
    assert "may only read" in blocked
    allowed = context.run_tool("find_in_page", {"url": "https://who.int/measles"})
    assert "incubation" in allowed
