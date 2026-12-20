# Novous7 software architecture: components and interfaces

> **Novous6 → Novous7 (2026-12-19).** The product was renamed to Novous7 for the agent rebuild described in
> [Novus7/](Novus7/). This rename covers documentation and the visible page titles only: Python/JavaScript
> identifiers, module names, on-disk filenames (such as `Novous6_AI_Application_Guide.md`) and saved run data
> keep their existing names. The pre-Novous7 agents and squads are archived under `library/_archive/`, which
> the loader skips; `code-squad` and `rag-squad` stay live. The new agent *parts* runtime lives in `parts/`.

Novous7 is the current product name for the Novous5-v1 codebase. Its two main pages are Orchestrator
Manager (one Manager agent organizing the squads) and Squad Developer (builds Leads and squads); Tools,
Inventory, Runs, File Manager, Knowledge and MCP Servers open from their Support menu. Its backend is
organized so that every component follows one pattern, and components talk to each other only through
their interfaces. `test_architecture.py` (in `Novous5-misc/tests`) checks these rules on every test run.
The current server has 173 HTTP routes counted as `len(app.routes)` (the Novous5 baseline had 162,
NovousV3 had 225); see "What Novous5 removed" for that historical comparison.

Novous7 includes the **Orchestration Engine** (`orchestration_engine/`), introduced during Novous5-v1
development: six capabilities with a pattern of their own, checked by `test_engine_architecture.py`. See
"Orchestration Engine" below.

## The rules

1. **A component is a top-level package** (`core_engine/`, `orchestration/`, `squads/`...).
2. **Its files** (about 5 to 7):

   | File | Holds |
   | --- | --- |
   | `interface_<component>.py` | The doorway: the component's HTTP routes (if it has any) and its **public API**, listed in `__all__` and in the module docstring. Never a bare `interface.py` (only `orchestration_engine/` has one, at its root). |
   | `schemas_<component>.py` | The data definitions: Pydantic request/response models, dataclasses, TypedDicts, enums, protocols, constants that describe data. |
   | `logic_<component>.py` | The classes that do the work, and their module singletons. |
   | `logic_<topic>.py` | Optional, at most two: a separate part with its own rules (e.g. `squads/logic_prompt_starter.py`, the builder's Prompt Starter). |
   | `README_<component>.md` | What the files hold and what the interface offers. |
   | `__init__.py` | A docstring only. It imports nothing, so loading one module never loads the whole component. |

   The logic module owns both implementation classes and their module-level service objects; the component
   pattern does not use a separate object-creation module.

3. **Components talk through interfaces.** Code in one component imports another component only as
   `from <other>.interface_<other> import ...` (or `from <other> import interface_<other> as <name>`), never
   its `logic_` or `schemas_` modules. Inside a component, the interface imports its own logic and schemas.
4. **Plugin and data folders are allowed** and do not count as component files:
   `novous_steps/steps/` (one module per pipeline step), `micro_agents/micro_tools/` (one module per micro-tool
   category), `squad_skills/scripts/` (windows run as separate processes), `tools/web_tools.py`,
   `tools/promoted_tools.py`, `tools/topic_sources.py` and `tools/research_checks.py` (tool plugins the tool
   catalog loads by file), `codebuilder/markdown/`,
   `file_manager/workspace/` (the workspace: the File Manager's default root, where agents' file tools save by
   default, with `project.json`), `path_change/paths.json` (the folder locations, edited by hand), and the
   `data/` folders (for example `squads/data/prompt_starter/`).
5. **Tests are white-box and live outside the app**, in `E:\Novous5-misc\tests`. They may import any module, so
   they can patch internals. Run them from the app folder: `python -m pytest E:\Novous5-misc\tests`.

## Load order and lazy imports

An interface import is a normal Python import, so two components that need each other would form a cycle
when the server loads. The rule: a component imports the components **below** it at the top of the file, and
reaches the components **above** it only inside a function (a lazy import, marked with a comment).

```
novous_steps   squad_skills   modelProfiles   scratchpadMemory   path_change      (import no Novous component)
ragMemory    -> path_change (the RAG-Memory folder)
codebuilder  -> lazy: code_sandbox (the sandbox interpreter)
micro_agents -> novous_steps
editor       -> path_change; lazy: core_engine (library sources)
core_engine  -> editor, modelProfiles; lazy -> orchestration, codebuilder, tools, ragMemory
file_manager -> editor, path_change
library      -> core_engine
mcpServers   -> lazy: core_engine
tools        -> core_engine, editor, file_manager, ragMemory, scratchpadMemory; lazy -> orchestration
code_sandbox -> core_engine, modelProfiles, tools, path_change
orchestration -> core_engine, novous_steps, micro_agents, squad_skills, modelProfiles, ragMemory,
                 scratchpadMemory; lazy -> squads, codebuilder, tools, file_manager
squads       -> core_engine, library, novous_steps, squad_skills, orchestration; lazy -> modelProfiles
skill_verifier -> squad_skills, orchestration
agent_diagnostics -> core_engine, micro_agents, novous_steps, orchestration, squads
server.py    -> every interface, and orchestration_engine.interface (its routers and the Run Inspector files)

orchestration_engine/<capability>  imports no Novous component and no other capability
orchestration_engine/interface.py  -> the capability interfaces only
tools         -> (adds) orchestration_engine artifacts   (web_tools stores what it finds; the read_artifact tool)
orchestration -> (adds) orchestration_engine artifacts, execution, telemetry
core_engine      imports no capability: Agent.on_request is a plain callback orchestration sets
```

Two lookups happen at call time on purpose:

- `tools.interface_tools.ask_user_window` forwards to `tools/promoted_tools.py` when called: the tool catalog
  re-executes plugin files (promoting a tool rewrites that one), so a reference taken at import time could
  be stale.
- `core_engine`'s tool catalog loads `tools.logic_tools` and the plugin files in `tools/` by module name. That
  is plugin loading (the catalog collects the `@tool` functions), not one component using another's logic.

## Components

| Component | Files | Interface offers (beyond its routes) |
| --- | --- | --- |
| `core_engine` | interface, schemas, logic_core_engine, logic_context_window, logic_library_sources, README | `Agent`, `AgentProfile`, `agent_library`, `agent_management`, `apply_model_limits`, `model_catalog`, `tool_catalog`, `tool`, `serialized_ollama_chat`, session helpers, hooks, `context_window`, `library_sources` |
| `orchestration` | interface, schemas, logic_orchestration, logic_manager (the Manager), README, LEAD_ORCHESTRATION.md, MANAGER_ORCHESTRATION.md, LESSONS_orchestration.md (+ `templates/`) | `squad_registry`, `run_service`, `run_results`, `LeadPattern`, `SequentialPattern`, `ManagerPattern`, `manager_definition`, `manager_runs`, `skills_host`, `micro_host`, `subagent_runner`, `telemetry_bus`, ... |
| `squads` | interface (four routers), schemas, logic_squads, logic_squad_folders, logic_prompt_starter, README (+ `data/prompt_starter/`) | `squad_manager`, `squad_architect`, `normalize_pipeline`, `derive_linear_pipeline`, `validate_pipeline` |
| `library` | interface, schemas, logic_library, README (+ the library data folders) | `library_catalog`, `subagent_catalog`, `all_sources`, `sync_libraries_on_startup` |
| `micro_agents` | interface, schemas, logic, README, `micro_tools/` | definitions, prompts, micro tools, `run_micro` / `run_group` / `run_pair` |
| `novous_steps` | interface, schemas, logic, README, `steps/` | `STEPS`, `run_step`, `tool_spec`, `check_tool_call`, `run_micro_tool`, ... |
| `squad_skills` | interface, schemas, logic_squad_skills, logic_destination, README, `scripts/` | skills library, calls, runner, prompts, folder windows |
| `codebuilder` | interface, schemas, logic_codebuilder (the engine), README, `markdown/` | `execute_python_code`, `CodeExecutionRequest`, `CodeExecutionResult`, `DiagnosticItem` (no routes) |
| `tools` | interface, schemas, logic_tools, README, plugins `web_tools.py`, `promoted_tools.py` | `tool_registry`, `workspace_files`, `code_change_preview`, `ask_user_window` |
| `code_sandbox` | interface, schemas, logic_code_sandbox, logic_tool_drafts, README | `sandbox_env` |
| `skill_verifier` | interface, schemas, logic, README | `run_cases`, `skill_tests` (route: `POST /api/skills/{name}/test`) |
| `agent_diagnostics` | interface, schemas, logic, README (+ `data/`) | `diagnostics` and standalone agent diagnostic routes |
| `editor` | interface, schemas, logic, README | `editor_files` (its `PROJECT_ROOT` is the workspace, `file_manager/workspace/`) |
| `file_manager` | interface, schemas, logic, README (+ `workspace/`) | `file_backend` |
| `ragMemory` | interface, schemas, logic (the daemon's REST client), README | knowledge functions, `default_branch`, `start_document_scanner` |
| `mcpServers` | interface, schemas, logic, README | `start`, `catalog_tools` |
| `modelProfiles` | interface, schemas, logic, README | `model_profiles` |
| `scratchpadMemory` | interface, schemas, logic, README | the four scratchpads, `available_scratchpad_pairs`, `match_scratchpad_entries` |
| `path_change` | interface, schemas, logic, README (+ `paths.json`, the folder locations) | `app_paths` (no routes) |

## Orchestration Engine

`orchestration_engine/` is where orchestration is being rebuilt, one capability at a time. Each capability
owns one job and can be read, tested and replaced on its own. The first three capabilities were built during
Novous5-v1 development; the other three are skeletons marking later phases.

```
orchestration_engine/
  __init__.py        a docstring only
  interface.py       re-exports the capability interfaces; routers; inspector_static_dir
  artifacts/         ArtifactManager    Phase 1: content-addressed storage, ids, paged reads, lineage
  execution/         ExecutionEngine    Phase 1: the code-built handoff record
  telemetry/         TelemetrySuite     Phase 1: run archive, exact model requests, the Run Inspector page
  context/           ContextManager     skeleton (Phase 2)
  scratchpad/        ScratchpadManager  skeleton (Phase 3)
  router/            DataRouter         skeleton (Phase 4)
```

**The capability pattern** (checked by `test_engine_architecture.py`):

1. A capability is a folder with exactly four files: `__init__.py` (a docstring only), `interface_<cap>.py` (the
   doorway: routes and the public API in `__all__`), `<cap>.py` (one primary class) and `README.md` (purpose,
   public methods, contracts, integration). Data and static folders (`data/`, `telemetry/run_inspector/`) hold no
   Python.
2. A capability imports no other capability and no Novous component. Where two capabilities meet, the caller
   joins them: orchestration passes artifact ids to the execution capability, and the Run Inspector page joins the
   telemetry, artifacts and scratchpad routes in the browser.
3. Code outside the engine imports only `orchestration_engine.interface` or
   `orchestration_engine.<cap>.interface_<cap>`.
4. The bare `interface.py` and `README.md` are allowed here only.
5. Data folders (`orchestration_engine/*/data/`) are gitignored. A storage failure never breaks a run: every call
   from orchestration and tools is wrapped.

**What each capability takes over, and when:**

| Capability | Existing source | Phase 1 | Later |
| --- | --- | --- | --- |
| Artifacts | New. Reports (`_save_file`), Manager handoff `.md` files, raw content in `tools/web_tools.py` | Store, metadata, paged content, lineage. Pages, PDFs, lookups, task results and outputs, reports, Manager handoffs and Manager input copies are registered; the existing files are still written. | — |
| Execution | `orchestration/logic_orchestration.py` (`LeadPattern`, `SequentialPattern`, run service, subagent runner), `logic_manager.py` | The handoff record. Lead and sequential execution stay in `orchestration/`. | Move the patterns in behind re-exports once the shared tests can follow; DAG, conditional routing, parallel branches (Phase 5). |
| Telemetry | `TelemetryBus`, `run_results`, the SSE stream (orchestration); the scratchpad context view and Runs view (frontend) | Run archive (events, results, exact requests), its API, the Run Inspector page. The bus stays in orchestration and forwards every event. | Move the bus and SSE in. |
| Context | `core_engine/logic_context_window.py`; Lead `_post_context` / `_context_usage` | Skeleton | Phase 2: bring in the accounting; segment budgets only when a run needs them |
| Scratchpad | `scratchpadMemory/` (four stores; agent tools in `tools/logic_tools.py`) | Skeleton; the squad scratchpad gains the `handoff` kind | Phase 3: move in, keep the data format, make the handoff record the shared contract |
| Router | `novous_steps` (`StepInput`/`StepOutput`, `ToolSpec`, `check_tool_call`), Lead `validate_decision` / `allowed_next`, `squads` `validate_pipeline` | Skeleton | Phase 4: interface and schema contracts |

**Why the Lead code has not moved yet:** the shared tests (`E:/Novous5-misc/tests`) serve the Novous5
baseline and Novous7 and reach into `orchestration.logic_orchestration` in 18 files. Moving it needs compatibility
re-exports and tests that pass on both apps.

## What Novous5 removed

| Removed | What stays |
| --- | --- |
| Code Builder tab and page (`/codebuilder`), its routes (`/api/codebuilder/*`), the sandbox terminal, script files, structured edits and the folder allow-list | The code-running engine (`codebuilder/logic_codebuilder.py`): squads run code through it with the `run_python_code` tool, the code squad and skill commands. The `codebuilder` agent environment stays for the coding agents. |
| Chat Console (`/chat`), `/api/chat/*`, sessions export, the chat service and the questionnaire bridge | Agents still run inside squads (`orchestration`). `GET /api/models` lists installed models (`model_catalog`). |
| Chat Agent (the Prompt Starter tab) and the Squad Development studio (`squad_developement/`, `/api/squad-development/*`) | The Prompt Starter the Squad Developer builder uses moved to `squads/logic_prompt_starter.py` at `/api/prompt-starter/*`. |
| Editor tab and page (`/editor`), file write/create/delete routes, the editor WebSocket and session bus | `GET /api/file/read` and a read-only file viewer that opens from Files, Runs and Inventory. `editor_files` serves agents' file tools. |
| Terminal tab (`/terminal`), Agents tab, Models tab (profile saving: `PUT`/`DELETE /api/model-profiles/...`) | `GET /api/model-profiles`; saved profiles in `modelProfiles/data/model_profiles.json` are edited by hand. |
| Test suites (`/api/testing/suites/*`, saved suites), the map page route (`/api/tools/map-page`), `POST`/`DELETE /api/orchestration/subagents` | The Tool Workbench and sandbox routes. |
| Agent tools `send_code_to_editor`, `run_code_in_editor`, `ask_user_questions` | 37 built-in tools (`ask_user_window` is the pop-up questionnaire); Novous5-v1 adds `read_artifact`, 38 in all. |

## What moved (NovousV3 -> Novous5)

| NovousV3 | Novous5 |
| --- | --- |
| `micro_agents/interface.py`, `contract.py`, `definitions.py` + `prompt.py` + `runner.py`, `micro_tools/__init__.py` registry | `interface_micro_agents.py`, `schemas_micro_agents.py`, `logic_micro_agents.py` |
| `novous_steps/interface.py`, `contract.py`, `toolspec.py` + `checks.py` + `bridge.py` | `interface_novous_steps.py`, `schemas_novous_steps.py`, `logic_novous_steps.py` |
| `squad_skills/interface.py`, `contract.py`, `library.py` + `toc.py` + `checks.py` + `runner.py` + `prompt.py`, `destination.py` | `interface_squad_skills.py`, `schemas_squad_skills.py`, `logic_squad_skills.py`, `logic_destination.py` |
| `squads/interface_squads.py` + `interface_squad_folders.py` + `interface_squad_skills.py`; `schemas_squads.py` + `schemas_squad_folders.py` | `squads/interface_squads.py`; `squads/schemas_squads.py` |
| `squad_developement/prompt_starter.py` and its templates | `squads/logic_prompt_starter.py`, `squads/data/prompt_starter/` |
| `core_engine/logic_agent_management.py`, `logic_system_state.py` | sections of `core_engine/logic_core_engine.py` |
| `core_engine/logic_library_catalog.py`; library request models in `schemas_core_engine.py` | `library/logic_library.py`; `library/schemas_library.py` |
| `ragMemory/interface_ragMemory.py` (routes and client together) | `interface_ragMemory.py`, `schemas_ragMemory.py`, `logic_ragMemory.py` |
| `codebuilder/execution.py` | `codebuilder/logic_codebuilder.py` |
| `modelProfiles` request model in its interface | `modelProfiles/schemas_modelProfiles.py` (now the saved and effective profile shapes) |
| `README.md` / `README-scratchpad.md` in components | `README_<component>.md` |
