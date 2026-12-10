# Novous5

Novous5 is a local-first workspace for building and running AI agent squads.
It combines a FastAPI backend with a browser-based interface, the squad pipeline
graph and builder, skills, tools, knowledge retrieval and scratchpad memory.
It is NovousV3 cut down to the squad pipeline and the tabs that support it, with
every backend component split into interface, schemas and logic files
(see [ARCHITECTURE.md](ARCHITECTURE.md)).

**Novous5-v1** (`E:\Novous5-v1`, git branch `v1`) is the rebuild in progress. It adds the Orchestration
Engine (`orchestration_engine/`): stored artifacts, code-built handoff records, a persistent run archive
with every exact model request, and the Run Inspector page. `E:\Novous5` stays the baseline.

## Run locally

```bash
python -m pip install -r requirements.txt
python server.py
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). The default host and port
can be changed with `PROJECT_MANAGER_HOST` and `PROJECT_MANAGER_PORT`.

To run Novous5-v1 next to the baseline app (PowerShell), give it its own port and leave RAG-Memory to the
baseline:

```powershell
cd E:\Novous5-v1
$env:PROJECT_MANAGER_PORT='8001'; $env:NOVOUS_RAG_AUTOSTART='0'; $env:NOVOUS_RAG_STOP_WITH_NOVOUS='0'; python server.py
```

Then open [http://127.0.0.1:8001](http://127.0.0.1:8001). Both apps share one Ollama, the sandbox and the
RAG-Memory folder: never run squads in both at once, and never reset the sandbox from one while the other
is in use.

Agent inference uses the configured Ollama models. Start Ollama and make sure
the models selected in Novous are available before running agents. The web
interface and non-inference features can be explored without running a squad.

## What’s included

The two main pages are the tabs at the top; the other sections open from the **Support ▾** menu on
either page.

- **Orchestrator Manager** (`/orchestrator-manager`): organizes your squads under one Manager agent that
  controls their Leads. Add squads to the Manager's graph (START → squad → … → FINISH), draw the moves it
  may make, and give it a request: the Manager gives one squad's Lead a task at a time, passes each result
  on, and writes the final answer. See
  [orchestration/MANAGER_ORCHESTRATION.md](orchestration/MANAGER_ORCHESTRATION.md).
- **Squad Developer** (`/squad-developer`): builds Leads and their squads. It saves the squad, its agents
  and their prompts; its Prompt Starter helps write those prompts.

Around them (Runs, Tools, Inventory, Knowledge, File Manager and MCP Servers are in the Support menu):

- **Runs:** Follow squad runs live, read their scratchpads and view the files they changed.
- **Run Inspector** (Novous5-v1, `/run-inspector`, opens in a new tab from the Support menu, the Runs view
  and the squad scratchpad): one run's timeline, context windows (prepared and exactly as sent),
  scratchpad, artifacts and data routing, and its final answer full-screen. It keeps working after a
  restart.
- **Skills:** Fixed Python scripts that an agent runs with the `run_skill` tool instead of writing code.
  Each skill is one `library/skills/<name>.md` plus its folder `library/skills/scripts-skills/<section>/<name>/`;
  `library/skills/TOC.md` lists them all by section (the `checks` section holds the anti-hallucination
  checks). An agent runs only the skills injected into its prompt. Each run asks in two windows where its
  output goes and which folder holds the assets the agents build with (see `library/skills/README.md`).
- **Code:** Squads run Python in an isolated process (the `run_python_code` tool, the code squad's
  plan, build, test and fix pipeline, and skill commands).
- **Tools and Inventory:** The tool catalog, the Tool Workbench for building and promoting tools,
  and the inventory of agents, skills and tools. Categories group tools by purpose; they do not
  change tool permissions.
- **Knowledge and memory:** Search indexed knowledge sources and use scratchpads
  for agent notes and run-scoped handoffs.
- **Files and MCP servers:** Manage sandboxed files (with a read-only viewer) and connect
  MCP servers whose tools join the tool library.

Squad runs are serialized to reduce local model contention. Ollama chat and
embedding requests also share a process-local inference lock. These controls
do not coordinate with other Novous processes or external Ollama clients.

## Project layout

| Path | Purpose |
| --- | --- |
| `core_engine/` | Agent runtime, tools, model integration, and core APIs |
| `orchestration/` | Squad execution, the code-squad pipeline, the Manager (`logic_manager.py`, prompt template in `templates/`), and run telemetry |
| `orchestration_engine/` | Novous5-v1: the Orchestration Engine's six capabilities (artifacts, execution, telemetry with the Run Inspector; context, scratchpad and router are skeletons). See [ARCHITECTURE.md](ARCHITECTURE.md), "Orchestration Engine". |
| `squads/` | Squad definitions, squad-folder management and the builder's Prompt Starter |
| `library/` | Agent (`.md`) and sub-agent (`.yaml`) definitions in `squads/`, `agents/` and `uncategorized/` subfolders; `manager/` holds the Manager (`manager.json` and its agent file) once it is saved |
| `ragMemory/` | Doorway to the standalone RAG-Memory app (`rag_folder` in `path_change/paths.json`, now `C:\Rag-memory`): same knowledge functions and `/api/rag/*` routes, served by its daemon |
| `path_change/` | `paths.json`: the one file with the folder locations (sandbox, RAG-Memory folder and data, extra file-manager folders); change a path here when you move one |
| `mcpServers/` | MCP client: connects to independent MCP servers and adds their tools to the tool library |
| `scratchpadMemory/` | Agent, coding, and squad-run scratchpads |
| `codebuilder/` | The code-running engine squads use |
| `code_sandbox/` | The sandbox Python that squads run code in, and the Tool Workbench (build, try and promote tools) |
| `skill_verifier/` | Skill verification: runs a skill's `tests/cases.json` (the Test button in Inventory → Skills) |
| `file_manager/` | Sandboxed file operations; its `workspace/` folder is the File Manager's default root, where agents' file tools save by default, and holds `project.json` |
| `frontend/` | Browser interface: `pages/orchestrator_manager.html` and `pages/squad_developer.html`, each with its own CSS (`static/css/`) and JavaScript (`static/js/orchestrator_manager.js` with `static/js/manager/`, `squad_developer.js`); `static/js/app.js` is the header, Support menu and support sections both share |
| `app_documentation/` | Application overview, the lessons learned (`LESSONS_LEARNED.md`, with an index of each component's `LESSONS_<component>.md`) and generated snapshots |

Files that the running app does not need live next to it, in `E:\Novous5-misc`:
- `tests/`: the automated tests
- `scripts/`: the documentation generators
- `sandbox/`: the Python environment squads run code in, set by `sandbox_root` in `path_change/paths.json`
- `workspace-leftovers/`: unused files from the old `workspace/`

## Tests

The tests live in `E:\Novous5-misc\tests`. Run them from the app folder:

```bash
cd E:\Novous5        # or E:\Novous5-v1: the shared tests serve both apps
python -m pytest E:\Novous5-misc\tests
node --test "E:/Novous5-misc/tests/test_*.mjs"
```

The component rules and what Novous5 removed are in [ARCHITECTURE.md](ARCHITECTURE.md).
The orchestration component has additional design and API notes in
[orchestration/README_orchestration.md](orchestration/README_orchestration.md).
The maintained application overview is in
[app_documentation/README.md](app_documentation/README.md).
