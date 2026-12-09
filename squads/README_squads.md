# squads/ — squad design

Design-time composition of squads: blueprints (a lead, ordered members and their tools), squad folders
(`library/squads/<id>/squad.json` with the pipeline graph the Squad Developer builder draws), and the skills
routes the Inventory and the builder read, and the builder's Prompt Starter. Runs are not started here: they
go through `/api/orchestration/run/start`. The Manager that organizes squads above their Leads lives in
orchestration (`logic_manager.py`, see `orchestration/MANAGER_ORCHESTRATION.md`); its graph is checked with
this component's `validate_pipeline`.

| File | What it holds |
| --- | --- |
| `interface_squads.py` | The doorway. Four routers: `router` (`/api/squads-architect/*`), `folders_router` (`/api/squads/*`, `/api/novous-steps/*`), `skills_router` (`/api/skills/*`, `/api/skill-paths/*`) and `prompt_starter_router` (`/api/prompt-starter/*`); and the public API other components import (`squad_manager`, `squad_architect`, the pipeline functions). |
| `schemas_squads.py` | Request and response models: blueprints, members, tool assignments, squad folders, drafts, rename, and the Prompt Starter requests. |
| `logic_squads.py` | `SquadArchitect` (`squad_architect`): overview, blueprints, members, prompts and tools, and the folder use-cases (create, save with rollback, delete to trash, step code). |
| `logic_squad_folders.py` | `SquadManager` (`squad_manager`): reads and writes `squad.json`, drafts, rename, trash, legacy migration; `normalize_pipeline`, `derive_linear_pipeline`, `validate_pipeline`. Imports nothing from orchestration at module level, so orchestration can read squad folders lazily. |
| `logic_prompt_starter.py` | The Prompt Starter the builder uses: the Lead prompt templates, saved choices and templates, the `## Available Tools` section a save writes, and prompt generation with a local model. |
| `data/prompt_starter/` | Its templates and saved choices (data, not code). |

Other components reach this one only through `squads.interface_squads`; this component reaches
orchestration, core_engine, library, novous_steps and squad_skills only through their interfaces (and
modelProfiles lazily, for prompt generation).
