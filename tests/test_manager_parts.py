"""The Manager's Novus7 additions: squad contracts derived from part members, and the edge check that
refuses a graph where one squad's output does not satisfy the next squad's input."""

from __future__ import annotations

from orchestration.logic_manager import ManagerDefinition, MANAGER_ID


def _pipeline(a="alpha", b="beta"):
    return {
        "nodes": [{"agent": a}, {"agent": b}],
        "edges": [["START", a], [a, b], [b, "FINISH"]],
        "limits": {},
    }


def _squad(squad_id, in_kind, out_kind):
    return {"id": squad_id, "name": squad_id, "runnable": True, "problem": "",
            "input_contract": in_kind, "output_contract": out_kind}


def test_squad_contracts_come_from_first_and_last_part_members():
    # research-lite: web-searcher (input query) -> page-reader (output passages)
    assert ManagerDefinition.squad_contracts(["web-searcher", "page-reader"]) == ("query", "passages")
    # a squad with no part members has no contracts
    assert ManagerDefinition.squad_contracts(["rag-retriever"]) == ("", "")


def test_problems_flags_a_contract_mismatch_on_an_edge():
    squads = {"alpha": _squad("alpha", "query", "url"), "beta": _squad("beta", "passage", "note")}
    problems = ManagerDefinition.problems(
        "Manager", "desc", "", "a prompt", _pipeline(), squads)
    assert any("Contract mismatch on alpha -> beta" in p for p in problems)
    assert any("produces 'url'" in p and "needs 'passage'" in p for p in problems)


def test_problems_accepts_a_matching_contract_edge():
    squads = {"alpha": _squad("alpha", "query", "url"), "beta": _squad("beta", "url", "passages")}
    problems = ManagerDefinition.problems(
        "Manager", "desc", "", "a prompt", _pipeline(), squads)
    assert not any("Contract mismatch" in p for p in problems)


def test_problems_ignores_edges_where_a_squad_has_no_contract():
    # beta has no part members (no contracts): the edge is not constrained.
    squads = {"alpha": _squad("alpha", "query", "url"), "beta": _squad("beta", "", "")}
    problems = ManagerDefinition.problems(
        "Manager", "desc", "", "a prompt", _pipeline(), squads)
    assert not any("Contract mismatch" in p for p in problems)
