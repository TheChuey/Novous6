# Novous6

Novous6 is a local-first workspace for building and running AI agent squads. It combines a FastAPI
backend with a browser interface for squad orchestration, building, tools, skills, knowledge retrieval,
scratchpad memory, and run inspection.

The application was previously developed as Novous5-v1. The checkout directory may still be named
`E:\Novous5-v1`; that legacy folder name does not change the app's Novous6 identity.

## Run locally

```powershell
python -m pip install -r requirements.txt
python server.py
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). Configure `PROJECT_MANAGER_HOST` and
`PROJECT_MANAGER_PORT` to change the default host and port.

Agent inference uses the configured Ollama models. Start Ollama and make sure the models selected in
Novous are available before running agents. The web interface and non-inference features can be explored
without running a squad.

## Main features

- **Orchestrator Manager** (`/orchestrator-manager`): coordinates squads through a Manager-defined graph.
- **Squad Developer** (`/squad-developer`): builds Leads, squads, agent definitions, and prompts.
- **Runs and Run Inspector** (`/run-inspector`): follow runs and inspect their timeline, context, scratchpad,
  artifacts, routing, and final answer.
- **Tools, Inventory, Skills, Knowledge, File Manager, and MCP Servers:** available from the Support menu.
- **Code execution:** squads run Python in an isolated child process through the code tools.

Runs are serialized to reduce local model contention. Ollama chat and embedding requests also share a
process-local inference lock; these controls do not coordinate with other Novous processes or external
Ollama clients.

## Project layout

Each top-level backend folder is a component. Components expose routes and public APIs through an
`interface_<component>.py`, define data contracts in `schemas_<component>.py`, and keep implementation
classes and service objects in `logic_<component>.py`. See
[Novous_Software_Architecture.md](Novous_Software_Architecture.md) for the full import, load-order, and
component rules.

| Path | Purpose |
| --- | --- |
| `core_engine/` | Agent runtime, model integration, tool catalog, and core APIs |
| `orchestration/` | Squad execution, the code-squad pipeline, Manager, and run telemetry |
| `orchestration_engine/` | Artifact, execution, and telemetry capabilities; context, scratchpad, and router are skeletons |
| `squads/` | Squad definitions, folder management, and Prompt Starter |
| `library/` | Agent, sub-agent, skill, and tool definitions |
| `frontend/` | Browser pages, styles, and JavaScript |
| `codebuilder/`, `code_sandbox/` | Isolated code execution and the Tool Workbench |
| `file_manager/`, `editor/` | Sandboxed workspace operations and read-only file viewing |
| `ragMemory/`, `scratchpadMemory/` | Knowledge retrieval and run-scoped memory |
| `app_documentation/` | AI guide, lessons/test history, and local generated snapshots |

## Tests and documentation

The automated tests and documentation generators are stored outside this checkout in
`E:\Novous5-misc`. Run the test suites from the app directory:

```powershell
python -m pytest E:\Novous5-misc\tests
node --test "E:\Novous5-misc\tests\test_*.mjs"
```

- [Novous6 AI application guide](app_documentation/Novous6_AI_Application_Guide.md)
- [Novous6 test results and lessons](app_documentation/Novous6_Test_Results_and_Lessons.md)
- [Novous orchestration design](orchestration/README_orchestration.md)
