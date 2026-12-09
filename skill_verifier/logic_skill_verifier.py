"""skill_verifier logic: run a skill's tests/cases.json, each case in throwaway folders.

A case runs like a real call (squad_skills' check_call, then run_in_place or run_staged_in) with fresh run and
staging folders that are deleted afterwards, so the skill's existing working folders are never touched. The
code runs through the host's execute function (Novous: CodeBuilder, through orchestration's skills_host).
"""
from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path
from typing import Any, Callable

from orchestration.interface_orchestration import skills_host
from squad_skills import interface_squad_skills as squad_skills
from skill_verifier.schemas_skill_verifier import CaseResult

Skill = squad_skills.Skill
Folders = squad_skills.Folders
Execute = squad_skills.Execute


def load_cases(skill: Skill) -> tuple[list[dict[str, Any]], list[str]]:
    path = Path(skill.folder, "tests", "cases.json")
    if not path.is_file():
        return [], ["The skill has no tests/cases.json."]
    try:
        cases = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return [], [f"tests/cases.json cannot be read: {exc}"]
    if not isinstance(cases, list) or not all(isinstance(case, dict) for case in cases):
        return [], ["tests/cases.json must be a list of cases."]
    return cases, []


def _copy_tree(source: Path, target: Path) -> None:
    if source.is_dir():
        shutil.copytree(source, target, dirs_exist_ok=True)


def run_case(skill: Skill, case: dict[str, Any], execute: Execute, check: Callable[..., Any]) -> CaseResult:
    """One case, run like a real call with throwaway run and staging folders, then check its output.

    A case is {"name", "command", "args"?, "input"?, "output"?, "no_assets"?, "expect":
    {"status", "output_contains"?, "files"?}}; "input" (old name "assets") and "output" are folders in the
    skill's tests/ copied into the run's assets and output folders first; "no_assets": true runs it as a
    run whose user gave no assets path."""
    name = str(case.get("name") or case.get("command") or "case")
    call, problems = check([skill], skill.id, str(case.get("command") or ""), case.get("args") or {})
    if call is None:
        return CaseResult(name, False, squad_skills.ERROR, "", problems)
    work = Path(tempfile.mkdtemp(prefix="novous-skill-case-"))
    try:
        tests = Path(skill.folder, "tests")
        run = Folders(output=str(work / "output"), assets="" if case.get("no_assets") else str(work / "assets"),
                      skill=skill.folder)
        Path(run.output).mkdir()
        if run.assets:
            Path(run.assets).mkdir()
        given = case.get("input") or case.get("assets")
        if given:
            _copy_tree(tests / str(given), Path(run.assets))
        if case.get("output"):
            _copy_tree(tests / str(case["output"]), Path(run.output))
        if skill.in_place:
            result = squad_skills.run_in_place(call, run, execute)
        else:
            staging = Folders(str(work / "staging" / "output"), str(work / "staging" / "input"),
                              skill.resource_folder or skill.folder)
            result = squad_skills.run_staged_in(call, run, execute, staging)
        expect = case.get("expect") or {}
        problems = []
        if expect.get("status") and result.status != str(expect["status"]).upper():
            problems.append(f"status {result.status}, expected {str(expect['status']).upper()}"
                            + (f" ({result.problem})" if result.problem else ""))
        wanted = expect.get("output_contains") or []
        for text in [wanted] if isinstance(wanted, str) else wanted:
            if str(text) not in result.output:
                problems.append(f"the output does not contain {text!r}")
        for rel in expect.get("files") or []:
            if not Path(run.output, rel).is_file():
                problems.append(f"the output folder has no {rel}" + ("" if skill.in_place
                                                                     else " (it was not copied back from output/)"))
        return CaseResult(name, not problems, result.status, result.line, problems, result.seconds)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def run_cases(skill: Skill, execute: Execute, check: Callable[..., Any]) -> tuple[list[CaseResult], list[str]]:
    """Every case uses throwaway folders and leaves the skill's existing working folders untouched."""
    if skill.problems:
        return [], [f"The skill has problems: {'; '.join(skill.problems)}"]
    cases, problems = load_cases(skill)
    return [run_case(skill, case, execute, check) for case in cases], problems


class SkillTests:
    """Tests the skills in Novous's skills library with the host's execute function (CodeBuilder)."""

    def run(self, skill: Skill) -> tuple[list[dict[str, Any]], list[str]]:
        """Run one skill's cases: (case results as dicts, problems)."""
        results, problems = run_cases(skill, skills_host.execute, squad_skills.check_call)
        return [result.as_dict() for result in results], problems

    def test_skill(self, name: str) -> dict[str, Any] | None:
        """The answer of POST /api/skills/{name}/test, or None when there is no such skill."""
        found = skills_host.skill(name)
        if found is None:
            return None
        cases, problems = self.run(found)
        return {"skill": found.id, "cases": cases, "problems": problems,
                "passed": sum(1 for case in cases if case["ok"]), "total": len(cases)}


skill_tests = SkillTests()
