# Novous6 AI application guide

## Purpose

Novous6 is a local-first workspace for building and running AI agent squads. A FastAPI server provides
the application API and serves a browser interface. Ollama supplies local model inference; squads,
skills, tools, knowledge retrieval, and scratchpad memory support agent work.

The codebase was developed as Novous5-v1 and retains some legacy folder names and historical references.
The current product name is Novous6.

## Run and use the application

From the repository root:

```powershell
python -m pip install -r requirements.txt
python server.py
```

Open `http://127.0.0.1:8000`. `PROJECT_MANAGER_HOST` and `PROJECT_MANAGER_PORT` configure the bind host
and port. Start Ollama and make sure the selected models are installed before starting an agent run;
the browser UI and non-inference features work without running a squad.

Use the **Orchestrator Manager** page to define a graph that coordinates squads. Use **Squad Developer**
to create Leads, squads, and their prompts. The **Support** menu opens Runs, Tools, Inventory, Knowledge,
File Manager, and MCP Servers. Run Inspector (`/run-inspector`) shows a run's timeline, context,
scratchpad, artifacts, routing, and final answer. Squad Python runs use the isolated code execution
component.

## Software structure

Each top-level backend package is a component. The component's `interface_<component>.py` is its public
doorway: it defines routes (when needed) and the API other components may import. Data contracts belong
in `schemas_<component>.py`. Implementation classes and their module-level service objects belong in
`logic_<component>.py`; optional `logic_<topic>.py` modules split out a bounded concern. There is no
separate object-creation module in the current convention.

Components should import another component only through that component's interface. The full component
map, dependency/load-order rules, orchestration engine pattern, and historical refactor notes are in
[Novous_Software_Architecture.md](../Novous_Software_Architecture.md).

| Folder | Responsibility |
| --- | --- |
| `core_engine/` | Agent runtime, model integration, tool catalog, and core APIs |
| `orchestration/` | Squad execution, Manager, pipelines, and run telemetry |
| `orchestration_engine/` | Artifact, execution, and telemetry capabilities; context, scratchpad, and router skeletons |
| `squads/` | Squad definitions, folder operations, and Prompt Starter |
| `library/` | Agent, sub-agent, skill, and tool definitions |
| `frontend/` | Browser pages, styles, and JavaScript |
| `codebuilder/`, `code_sandbox/` | Isolated code execution and the Tool Workbench |
| `editor/`, `file_manager/` | Workspace services and read-only file viewing |
| `ragMemory/`, `scratchpadMemory/` | Knowledge retrieval and agent/run memory |
| `mcpServers/`, `modelProfiles/`, `skill_verifier/` | MCP connections, model settings, and skill testing |

## Tests and project documentation

In this checkout, automated tests and some documentation-generation scripts live outside the repository
under `E:\Novous5-misc`. Run tests from the application root:

```powershell
python -m pytest E:\Novous5-misc\tests
node --test "E:\Novous5-misc\tests\test_*.mjs"
```

The adjacent [Novous6 test results and lessons](Novous6_Test_Results_and_Lessons.md) records verified
test runs and durable findings. Generate the local, source-only code snapshot with
`python app_documentation/generate_code_snapshot.py`. Its output is excluded from Git; review it before
sharing. Once generated, it is available at
[Novous6 complete code snapshot](docs/NOVOUS6_COMPLETE_CODE_SNAPSHOT.md).
