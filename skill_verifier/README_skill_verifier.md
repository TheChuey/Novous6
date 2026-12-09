# skill_verifier/ — verifying squad skills

This component runs a skill's own test cases, `tests/cases.json` in the skill's folder
(`library/skills/scripts-skills/<section>/<name>/tests/cases.json`). It powers the **Test** button in
Inventory → Skills.

| File | What it holds |
| --- | --- |
| `interface_skill_verifier.py` | The doorway: the `POST /api/skills/{name}/test` route, and the public API `run_cases(skill, execute)` and `skill_tests`. |
| `schemas_skill_verifier.py` | `CaseResult`: one case's outcome (ok, RESULT status and line, problems, seconds). |
| `logic_skill_verifier.py` | `load_cases`, `run_case`, `run_cases`, and `SkillTests` (`skill_tests`), which finds a skill through orchestration's `skills_host` and runs its cases with CodeBuilder. |

## Route

- `POST /api/skills/{name}/test`: runs the skill's cases. The answer is
  `{skill, cases: [{name, ok, status, line, problems, seconds}], problems, passed, total}`, or 404 when
  there is no such skill.

## How a case runs

Each case runs like a real call, through squad_skills' `check_call` and then `run_in_place` (a
`works_in: output-folder` skill) or `run_staged_in`. It uses fresh run and staging folders that are deleted
afterwards, so the skill's own `input/` and `output/` working folders are never touched.

A case is:

```json
{"name": "...", "command": "...", "args": {},
 "input": "folder in tests/", "output": "folder in tests/", "no_assets": false,
 "expect": {"status": "PASS", "output_contains": ["..."], "files": ["..."]}}
```

- `input` (old name `assets`) and `output` are folders in the skill's `tests/`. They are copied into the run's
  assets and output folders before the command runs.
- `no_assets: true` runs the case as a run whose user gave no assets path.
- `expect.files` are paths that must exist in the output folder afterwards.

## Imports

`squad_skills.interface_squad_skills`, for the skill data, `check_call`, `run_in_place` and `run_staged_in`.
`orchestration.interface_orchestration`, for `skills_host`, which provides skill lookup and `execute`. Only
`server.py` imports this component.

## Tests

The tests live outside the app, in `Novous5-misc/tests`:
- `test_skill_testing.py`: the route and `skill_tests`.
- `test_squad_skills.py`: `run_cases` with a local run function.
- `test_squad_skills_runtime.py`: every built-in skill's cases through real CodeBuilder.
