"""skill_verifier doorway: verifying squad skills, and the one module other components import from it.

Route (Inventory -> Skills, the Test button):
    POST /api/skills/{name}/test    run the skill's tests/cases.json, each case in throwaway run folders that
                                    are deleted afterwards: {skill, cases: [{name, ok, status, line, problems,
                                    seconds}], problems, passed, total}

Public API for other components:
    run_cases(skill, execute) -> (case results as dicts, problems)
    skill_tests                     test_skill(name) -> the route's answer, or None for an unknown skill;
                                    run(skill) -> (case results as dicts, problems), with CodeBuilder
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException

from skill_verifier import logic_skill_verifier as logic
from skill_verifier.logic_skill_verifier import skill_tests

__all__ = ["router", "run_cases", "skill_tests"]

router = APIRouter(tags=["Skills"])


def run_cases(skill: logic.Skill, execute: logic.Execute) -> tuple[list[dict[str, Any]], list[str]]:
    """Run tests/cases.json; each case gets fresh throwaway run folders (deleted afterwards) and goes through
    the skill's input/ and output/ working folders like a real call."""
    results, problems = logic.run_cases(skill, execute, logic.squad_skills.check_call)
    return [result.as_dict() for result in results], problems


@router.post("/api/skills/{name}/test")
def api_test_skill(name: str):
    """Run the skill's tests/cases.json, each case in throwaway run folders that are deleted afterwards."""
    answer = skill_tests.test_skill(name)
    if answer is None:
        raise HTTPException(status_code=404, detail=f"There is no skill '{name}'.")
    return answer
