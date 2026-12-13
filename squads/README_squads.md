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

## Research Squad example

`library/squads/research-squad/` contains a partial, application-built Research Squad. It has a Lead and
Discovery, Extraction, Document Processing, Analysis, and Verification sub-agents. Its pipeline allows
the Lead to skip document processing, run Discovery again right after itself, or return to Discovery after
Verification. Discovery permits eight calls. Its `topic_plan_calls` node setting (at most one node per squad,
never a Novous step) makes it the member that receives Topic Explorer's TOPIC PLAN, with that many exact calls
per task. The Lead splits the plan by naming subtopic ids (`orchestration/logic_topic_plan.py`). Like
`search_retry_micro`, the builder preserves the setting, but you set it in the pipeline definition. Its optional `search_retry_micro` node setting invokes the query-rephrasing worker after an explicit
no-usable-sources response backed by a completed search; up to three retries use synonyms, a use case and
an industry context. The orchestrator passes the validated query to Discovery and checks the recorded
search call. Checker failures and unavailable or incomplete searches do not trigger this mechanism.
Run and per-agent limits still apply. The setting is preserved by the builder but is configured in the
pipeline definition; the worker runs its query-only skill in temporary folders.
The folder demonstrates how squad definitions, agent YAML/Markdown files, tools, and pipeline edges are
saved together.

A live test reached every member, but Verification failed and the final status was `incomplete`. The
Research Squad should not be described as complete until browser rendering, PDF/DOCX processing, OCR,
citation verification, automatic evidence-directed routing, and the reusable research skills are available
and tested. Strict micro checkers run after agent turns, but do not guarantee that every final claim is
supported or that a URL appearing in a tool result is accessible.
No separate research component or duplicate orchestration manager was added.
