# The Orchestrator Manager

One **Manager agent** controls the Leads of your squads. The Manager is the Lead pattern
([LEAD_ORCHESTRATION.md](LEAD_ORCHESTRATION.md)) one level up:

| | A Lead squad | The Manager |
| :--- | :--- | :--- |
| Chooses among | the squad's sub-agents | squads |
| One task is | one sub-agent turn | one whole squad run (that squad's Lead and members) |
| Its graph | the squad's pipeline (Squad Developer) | START → squad → … → FINISH (Orchestrator Manager) |
| Its prompt | the Lead's agent file in the squad's folder | `library/manager/orchestrator-manager.md` |

The pages split the work:

- **Squad Developer** (`/squad-developer`) builds Leads and their squads.
- **Orchestrator Manager** (`/orchestrator-manager`) organizes those squads under the Manager.

There is one Manager for the app.

```
              [ ★ Manager ]                     <- Orchestrator Manager
START -> [Literature review] -> [Webpage developer] -> FINISH
              each node is a squad: its Lead + members   <- Squad Developer
```

## The definition

The definition is two files in `library/manager/`. The library is scanned recursively, so
`subagent_runner.load_agent` finds the agent as it finds any other.

- **`manager.json`:**
  - `name`, `description`, `objective`;
  - `manager`: always `orchestrator-manager`;
  - `squads`: the node ids;
  - `pipeline`, in the same shape as a squad's pipeline:
    - `nodes`: `{agent: <squad id>, max_calls?, timeout_s?}`;
    - `edges`, `limits` and `layout`.
- **`orchestrator-manager.md`:** the Manager agent, in the same Markdown and frontmatter format as a Lead,
  with `tools: []`. It has frontmatter `id`, `name`, `description`, `model`, `environment: workspace`, then
  the prompt.

`orchestration/logic_manager.py` (`ManagerDefinition`) validates and saves the definition:

- **Graph rules:** squads' own `validate_pipeline`, with the Manager as the lead and the squad ids as the
  members. FINISH must be reachable, each squad appears once, and the Manager cannot be one of its own nodes.
- **Every squad in the graph exists and can run:**
  - it has a Lead, and `LeadPattern.pipeline_for` accepts its pipeline;
  - `code-squad` and `rag-squad` go through `ensure_runnable`.
- **A non-empty prompt.**
- **Names** without straight double quotes, backslashes or line breaks.
- **A valid model name.**

`PUT` reports every problem at once. The save writes the agent file first and `manager.json` last, and
restores both if either write fails.

**Defaults:**
- per squad node: `max_calls` 2 and `timeout_s` 1800;
- run limits: `max_cycles` 8, `max_invalid_retries` 2, `lead_timeout_s` 120 and `run_timeout_s` 7200.

**A squad deleted later** stays in `manager.json` and is reported as missing ("The squad 'x' no longer
exists; remove it from the graph."). Run stays blocked until it is removed. Squad Developer's Delete squad
warns when the squad is in the Manager's graph.

The prompt template, `orchestration/templates/manager_prompt.md`, is what **Load template** fills in.
It has Role, Purpose, Squads, Responsibilities, Execution Instructions, Boundaries and Communication.

- `[SQUADS]` becomes one line per squad in the graph, for example
  ``- **Literature Review** (`literature-review`): <objective>. Lead: <name>.``
- **Update squad list** rewrites only the prompt's `## Squads` section.

## A Manager run

`ManagerPattern(LeadPattern)` runs `_run_cycles`, `_decide`, `validate_decision`, the ledger,
consolidation and `_finish` unchanged.

**The decision.** It is JSON enforced by a schema, with the same fields as a Lead's:
`assessment`, `action` (`delegate` or `finish`), `agent`, `task`, `expected_output`, `outcome` and `note`.
- `agent` is a squad id, and its enum lists only the squads the graph allows next.
- `MANAGER_DECISION_PROTOCOL` and `MANAGER_CONSOLIDATION` reword the Lead's texts for squads.
- Novous rejects a move the graph does not allow and asks again, up to `max_invalid_retries`.

**What the Manager sees each cycle** is the Lead's sections, with two changes:
- **Squads**, a table, replaces "Squad agents":
  `| squad | what it does | lead | calls | last status |`.
- "Lead notes" is renamed **Manager notes**.

**One task is one squad run.** `_run_task`:
1. Builds a child `OrchestrationRequest`:
   - the squad's id;
   - `user_query` = the Manager's task;
   - a new trace id, made before the task entry is written so the entry can link to it;
   - `parameters`: the parent's, plus `manager`:
     `{task_id, expected_output, input, input_from}`. `input` is the latest successful squad's answer, up
     to 3,000 characters. After a successful squad, the handoff adds `handoff_folder`, `handoff_chars`
     and `previous_output_folder` to the brief, and `suggested_assets_folder` to the parameters (see
     [Handoff](#handoff)).
2. Registers the child for cancel and telemetry.
3. Runs it with `run_service.run_guarded` **on the Manager's own worker thread**. It must not use
   `run_service.start`: the run service has one worker, the Manager's run is on it, and queueing would
   deadlock.

How the child's status becomes the task's:

| Squad run | Task | Pipeline position |
| :--- | :--- | :--- |
| `success`, with an answer | `done`; the answer is the result | advances |
| `incomplete` | `failed`, with the squad's answer as the reason, so the Manager reads what is missing | stays |
| `error`, a crash, or an empty answer | `failed` | stays |
| `cancelled` by the node timeout (`timeout_s`, capped by the run's deadline) | `timed_out` | stays |
| `cancelled` by the user | the Manager run is cancelled | — |

**Cancel.**
- `POST /api/orchestration/runs/{manager trace}/cancel` cancels the Manager run and its active squad run.
- `ManagerRuns` keeps which child is active.
- A squad started after its parent was cancelled is cancelled at once.

**What a squad sees.** A squad run started by the Manager gets a **From the Manager** section after its
Objective. It holds the expected output, the input from the previous squad and, after a handoff, the
handoff folder.
- Until a task in the squad succeeds, its members' "Input from the previous step" falls back to that input.
- Its consolidation also gets the expected output.
- A squad run on its own has none of this.

## Contracts (Novous7 parts)

When a squad is built from Novous7 **parts**, the Manager also carries each squad's typed contract: its
first part's `input_contract` and its last part's `output_contract`. On a Manager edge from one squad to
the next, code refuses the handoff when the producer squad's output contract does not satisfy the consumer
squad's input — the same `parts.contracts(id)` check the Lead applies between adjacent members, one level
up. The brief that passes to the next squad carries the `produced_contract` so the edge is typed, not just
text. See [app_documentation/NOVOUS7_AGENT_PARTS_AND_MATRIX.md](../app_documentation/NOVOUS7_AGENT_PARTS_AND_MATRIX.md).

## Handoff

The first real two-squad run showed that text alone does not connect squads (see
[LESSONS_orchestration.md](LESSONS_orchestration.md), lesson 1). A squad's *answer* is its Lead's summary,
capped at 3,000 characters, while its *deliverable* (a review with its references, say) is a member's
result. Members that read content take it from a folder they ask the user for, not from text. So after
each successful squad, Novous hands its work to the next squad in two forms:

```
Literature Review run ─► last_work = review_writer's full review
        │  (Manager run, task T2 done)
        ▼
orchestration/data/manager_handoffs/<manager trace>/T2-literature-review/literature-review.md
        │
        ▼  next squad's run: parameters.suggested_assets_folder = that folder; brief.handoff_folder = same
Webpage Developer: design_architect → choose_assets_folder → window pre-filled → analyze_content reads the review
```

1. **The deliverable.**
   - Every Lead run's result carries `result_payload.last_work = {task_id, agent, text}`. It is the last
     member result that is not a check or a save (`LeadPattern.last_work`), up to 200,000 characters.
   - The Manager keeps it per task (`deliverables`), plus the squad's `output_folder` when it chose one.
   - A squad without `last_work` (not a Lead squad) hands over its answer.
2. **The handoff folder.**
   - When the Manager gives a squad a task after another squad's task succeeded, `ManagerPattern._handoff`
     writes `orchestration/data/manager_handoffs/<manager trace>/<T#>-<squad>/<squad>.md`.
   - The file holds only the deliverable. A header or metadata file would be read as content.
   - The Manager's scratchpad gets a note, "Handoff folder", with the path.
   - If the folder cannot be written, the note says why and the next squad gets the result as text only.
   - The folder is in `orchestration/data/`, which git ignores. Old handoff folders are not cleaned up
     yet; delete them when you like.
3. **What the next squad's Lead sees.** "From the Manager" adds:
   - "Handoff folder: <path>. It holds the previous squad's full result (<n> characters). When a member
     asks the user for a content folder, the window is pre-filled with it."
   - "The previous squad saved its files in <folder>", when the previous squad chose a project or output
     folder.
4. **The content window is pre-filled; you still choose.**
   - When a member calls `choose_assets_folder`, the window opens on the handoff folder (if it still
     exists) instead of the squad's last-used folder. The question adds "The Manager suggests <folder>: it
     holds the previous squad's result."
   - Click OK, browse to other content, or choose No content.
   - Accepting the handoff folder does not change the squad's remembered content folder, so its
     standalone runs don't default to an old handoff.
   - A run with a scripted `assets_folder` answers without a window, as before.

5. **As an artifact** (Novous5-v1). `_handoff` also stores the deliverable as a `manager_handoff` artifact
   in the Manager's run, derived from the squad's `last_work_artifact_id`. The next brief adds
   `input_artifact_id` (the first brief is unchanged). In the next squad's run, a member with `read_artifact`
   gets an `input_copy` of it and is told where the cut input continues. The Run Inspector follows the
   lineage across the runs.

**Not handed over yet (ideas):**
- a cumulative folder with every earlier squad's result, not only the previous one;
- pre-filling the project-folder window too (for example with the previous squad's output folder);
- letting the Manager choose what to hand over;
- pruning old handoff folders.

**Records.**
- The run's scratchpad and result use the squad label `orchestrator-manager` and the pattern `manager`.
- The Manager's run adds nothing to squad metrics.
- Each task entry ends with `Squad run: <trace>`, and the `TASK_STATUS` event carries `child_trace_id`.
- The live scratchpad shows the timeline as `C1 manager → T1 literature-review → …`. Each squad task has
  **Open squad run**, which opens that squad's own scratchpad and context window.

## Routes

All are under `/api/orchestration`:

| Method | Path | Does |
| :--- | :--- | :--- |
| GET | `/manager` | The definition, the agent, every squad (name, Lead, members, runnable or the reason not), missing squads, problems, defaults |
| PUT | `/manager` | Validates, then saves. 400 `{message, problems}` when invalid |
| GET | `/manager/template` | The prompt template |
| POST | `/manager/run/start` | `{user_query, parameters}` returns `{trace_id, squad_id}`. 400 when the Manager cannot run, 429 when busy |

`GET /runs/{trace}`, `GET /stream/{trace}` and `POST /runs/{trace}/cancel` work for Manager runs as for any
run.

## The page

`frontend/static/js/orchestrator_manager.js`, with `manager/manager_model.js` (pure, tested with node)
and `manager/manager_canvas.js`.

- **Left:** every squad, with its health and Lead.
  - **+ Add to graph** adds a squad as the last step.
  - **Open in Squad Developer ↗** opens that squad there.
- **Centre:**
  - the graph: drag nodes, drag from a node's ● handle to connect, select an arrow to delete it, and
    Connect mode for the keyboard;
  - the order strip, with ‹ ›;
  - Save, and the request box with ▶ Run.
- **Right:**
  - the Manager: name, description, model, objective, limits and prompt;
  - or a squad: its objective, Lead and members, read only, with max calls and timeout;
  - or an arrow.
- **Layout:** the steps keep a fixed spacing and the canvas grows wider, scrolling sideways, when the
  line of squads is long.

## Lessons from real runs

What real Manager runs taught, and which fixes are still open, is in
[LESSONS_orchestration.md](LESSONS_orchestration.md). The first two-squad run (2026-12-08) led to the
[Handoff](#handoff).

## Deferred

- Several squads at once (parallel branches).
- Novous steps (Ask the user, Save to file) in the Manager's graph.
- A Prompt Starter for the Manager's prompt.
- More than one Manager.
