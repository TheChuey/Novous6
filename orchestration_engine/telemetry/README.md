# Telemetry capability

Execution events, run history, the exact model requests and the Run Inspector. In Phase 1 the live telemetry
bus and its SSE stream stay in `orchestration/`; the bus forwards every event here, so a run can be inspected
after the server restarts or reloads.

| File or folder | Holds |
| --- | --- |
| `interface_telemetry.py` | The doorway: `telemetry_suite`, `TelemetrySuite`, `INSPECTOR_DIR`, `router` |
| `telemetry.py` | `TelemetrySuite`, the primary class |
| `run_inspector/` | The Run Inspector page: `run_inspector.html`, `css/`, `js/` (served at `/run-inspector/static`) |
| `data/` | The archive (gitignored): `runs/<run_id>/events.jsonl`, `result.json`, `meta.json`, `requests.jsonl` |

## Public methods (`telemetry_suite`)

| Method | Does |
| --- | --- |
| `record_event(event)` | Appends one bus event (streamed tokens are skipped). `RUN_STARTED` and `RUN_COMPLETE` update `meta.json`. |
| `record_result(run_id, result)` | Writes the run's final result |
| `read_result(run_id)`, `read_events(run_id, after)` | Read them back (events in sequence order) |
| `run_info(run_id)`, `list_runs()` | A run's meta; archived runs, newest first |
| `record_request(run_id, call_key, request, *, agent, task_id, round_index)` | Archives one model request and returns its id (`R1`, `R2`, …) |
| `list_requests(run_id)`, `read_request(run_id, request_id)` | Summaries; the exact request rebuilt from its chain |

## Contracts

- **Exact requests.** `request` is what went to Ollama: `{model, messages, tools, options, format}` (the call's
  timeout is left out). Ollama message objects are saved with `model_dump`.
  - The first call of a turn is kept whole.
  - A later call with the same `call_key` (the same agent turn) keeps only the messages added since, plus `base`
    (the id it extends) and `base_messages`. `inherits` names the fields that did not change.
  - `read_request` rebuilds the full list, so the record is exact without repeating the conversation.
- **Run meta** (`meta.json`): `run_id`, `squad_id`, `pattern`, `status`, `started_at`, `finished_at`, `query`,
  `has_result`, `updated_at`.
- **Size.** The archive keeps the newest 300 runs and deletes older run folders when a new run starts.

## Routes

| Route | Returns |
| --- | --- |
| `GET /run-inspector` | The Run Inspector page |
| `GET /api/telemetry/runs` | `{runs}` |
| `GET /api/telemetry/runs/{run_id}` | `{run, result}` |
| `GET /api/telemetry/runs/{run_id}/events?after=` | `{run_id, events}` |
| `GET /api/telemetry/runs/{run_id}/requests` | `{run_id, requests}` (summaries) |
| `GET /api/telemetry/runs/{run_id}/requests/{request_id}` | The exact request with `chain` |

## Integration

Imports no other Novous component and no other capability.

- **Orchestration.** The telemetry bus calls `record_event`, the run-results store calls `record_result` and
  falls back to `read_result`, and agent turns and Lead calls record their requests. The `request_id` travels
  on `CONTEXT_USAGE`.
- **The Run Inspector page** reads these routes. It also reads the artifacts and scratchpad routes and joins them
  in the browser (`run_inspector/js/model.js`), so no capability calls another.

## Run Inspector

A page of its own at `/run-inspector`, opened in a new tab: from the Support menu (Orchestrator Manager and Squad
Developer), from **Inspect run** in the Runs view and from the squad scratchpad dialog.

- **URL.** `?run=<trace id>&agent=<agent>&step=<step id>&tab=execution|context|scratchpad|artifacts|routing&view=final`.
  Reloading or sharing the URL reopens the same view.
- **Layout.** The left column is the run picker and the timeline (Lead cycles, member tasks, the final answer). It
  starts at 20% of the window and can be dragged between 12% and 40%. Double-click the bar to restore 20/80, press
  Enter on it (or ‹) to hide the column, and use the arrow keys, Home and End to resize. The width is remembered
  in `localStorage` (`novous.runInspector.layout`).
- **Selection.** Picking a step selects its agent too. The agent stays selected across the tabs.
- **Tabs.**

  | Tab | Shows |
  | --- | --- |
  | Execution | The run overview (what was recorded, steps, execution trace, events), or one step: decisions, the task, tool calls, the handoff record, checks, the result |
  | Context Window | Framework-prepared (the scratchpad's context entry: sections and estimated tokens) next to Exact submitted (the archived request, round by round) |
  | Scratchpad | The run's entries, by agent, task and type |
  | Artifacts | The run's artifacts, a paged viewer and each artifact's lineage |
  | Data Routing | Per cycle: proposed, approved or rejected, executed. Per task: what it was given (from which task, characters shown of total, the full text's artifact). The path from the request to the final answer. |

- **Final answer.** A full-window view with Copy, Save .md, Save .html, Print / PDF and Back to Execution. It shows
  the scratchpad's "Final answer" entry, or the archived result when that entry was shortened, and says which.
  Printing (also Ctrl+P from any tab) prints only the answer.
- **Provenance.** Every joined item is labelled **recorded** (stored as it happened), **reconstructed** (put
  together from recorded pieces, for example tool calls matched to a task by order, since tasks run one at a time)
  or **not recorded**. Older runs have only their scratchpad. Micro-agent model calls are not archived yet.
- **Live runs.** A running run follows the SSE stream (`/api/orchestration/stream/{run_id}`), deduplicated by
  sequence number, and refetches the scratchpad, requests and artifacts shortly after each event.
- **Self-contained.** `css/run_inspector.css` copies the app's colour tokens and loads no global CSS. The JS
  imports only DOM-free or self-contained modules from `/static/js`: `markdown.js`, `squad_context_model.js`,
  `squads/run_client.js`, `api.js` and `scratchpad_reader.js`.

| Module (`run_inspector/js/`) | Does |
| --- | --- |
| `run_inspector.js` | The shell: URL state, the resizable column, loading, live updates, tabs |
| `model.js` | The joins (pure, tested with node: `test_run_inspector_model.mjs`) |
| `dom.js` | Small DOM helpers shared by the views |
| `execution.js`, `context_window.js`, `scratchpad.js`, `artifacts.js`, `data_routing.js`, `final_answer.js` | One view each |
