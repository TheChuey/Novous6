"""The Lead's part-to-part chaining: every mode's deliverable must normalise into records the next
part can read as items. Regression for 'only research-lite (all pick) worked' — list/write/label
parts returned shapes the chainer dropped or crashed on.

``_part_records`` reads only ``pdef.output_contract.kind`` and ``_part_items`` only
``pdef.input_contract.kind``; the mode affects neither. So the list/write/passages cases use a synthetic
``PartDefinition`` with the right contracts (the list/write agents that once exercised them were pruned
from the inventory), while the surviving-consumer cases still load a real part package.
"""

from __future__ import annotations

from types import SimpleNamespace

from orchestration.logic_orchestration import LeadPattern
from parts import PartResult, read_definition
from parts.schemas_parts import Contract, Limits, PartDefinition


def _result(status, deliverable):
    return PartResult(part_id="x", status=status, deliverable=deliverable)


def _def(in_kind="text", out_kind="text", mode="pick"):
    """A minimal in-memory part definition carrying just the contracts the chainer reads."""
    return PartDefinition(
        id="synthetic", objective="x", mode=mode,
        input_contract=Contract(kind=in_kind), output_contract=Contract(kind=out_kind),
        options="x", output_line="LINE <x>", exit="NONE <why>", limits=Limits(),
    )


# --- _part_records: deliverable -> chainable records -------------------------------------------

def test_list_mode_strings_become_records_tagged_with_the_output_kind():
    pdef = _def(out_kind="query", mode="list")  # list mode delivers bare strings
    records = LeadPattern._part_records(pdef, _result("success", ["q one", "q two"]))
    assert records == [{"query": "q one", "text": "q one"}, {"query": "q two", "text": "q two"}]


def test_write_mode_dict_is_tagged_with_kind_and_text():
    pdef = _def(out_kind="note", mode="write")  # write mode delivers one dict
    records = LeadPattern._part_records(pdef, _result("success", {"text": "a grounded note"}))
    assert records == [{"text": "a grounded note", "note": "a grounded note"}]


def test_pick_mode_list_of_dicts_is_unchanged():
    pdef = read_definition("web-searcher")  # output kind: url
    deliverable = [{"url": "https://a", "title": "A"}]
    assert LeadPattern._part_records(pdef, _result("success", deliverable)) == deliverable


def test_nothing_found_yields_no_records():
    pdef = _def(out_kind="query", mode="list")
    assert LeadPattern._part_records(pdef, _result("nothing_found", None)) == []


# --- _part_items: previous records -> next part's input items -----------------------------------

def _state(prev_id, records):
    return SimpleNamespace(
        part_deliverables={prev_id: records},
        run=SimpleNamespace(request=SimpleNamespace(parameters={})),
        objective="the question",
    )


def _items(pdef, prev_agent, records):
    lead = SimpleNamespace(_PART_ITEM_CAP=10)
    state = _state("t-prev", records)
    previous = {"id": "t-prev", "agent": prev_agent}
    return LeadPattern._part_items(lead, state, pdef, previous)


def test_query_records_feed_a_query_consumer():
    items = _items(read_definition("web-searcher"), "query-writer", [{"query": "measles", "text": "measles"}])
    assert items == [{"query": "measles"}]


def test_passages_records_feed_a_passage_consumer_via_text():
    items = _items(_def(in_kind="passage", out_kind="note"), "page-reader",
                   [{"quote": "ten to fourteen days", "url": "u"}])
    assert items and items[0]["text"] == "ten to fourteen days" and items[0]["passage"] == "ten to fourteen days"


def test_note_records_feed_a_section_consumer():
    items = _items(_def(in_kind="note", out_kind="section"), "note-writer",
                   [{"text": "a note", "note": "a note"}])
    assert items and items[0]["text"] == "a note"


def test_document_id_records_feed_the_doc_reader():
    items = _items(read_definition("knowledge-doc-reader"), "knowledge-searcher",
                   [{"document_id": "hr/leave.md", "text": "snippet"}])
    assert items == [{"document_id": "hr/leave.md"}]


def test_non_dict_records_are_skipped_not_crashed():
    # A stray string record (older shape) must not raise AttributeError.
    items = _items(read_definition("web-searcher"), "query-writer", ["loose string", {"query": "ok"}])
    assert items == [{"query": "ok"}]
