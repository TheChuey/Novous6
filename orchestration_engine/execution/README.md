# Execution capability

Agent and squad execution: Lead coordination, sequential runs and, later, DAG execution. In Phase 1 it owns
one new thing, the **code-built handoff record**. The Lead and sequential execution still live in
`orchestration/`, unchanged except where they call this capability.

| File | Holds |
| --- | --- |
| `interface_execution.py` | The doorway: `execution_engine`, `ExecutionEngine`, `HANDOFF_VERSION` |
| `execution.py` | `ExecutionEngine`, the primary class |

## Public methods (`execution_engine`)

| Method | Does |
| --- | --- |
| `build_handoff(task, *, run_id, receiving_agent, blocked, input_ref, tool_calls, tool_failures, artifacts, checks, skill_results, verified, child_trace_id, output_artifact_id, result_artifact_id, result_entry_id)` | The handoff record for one finished task, at most 20,000 characters. Pure: it stores nothing and calls no model. |
| `handoff_title(task)` | The scratchpad title, e.g. `T2 handoff (done)` |

## Contract: the handoff record

Built by code from what Novous recorded, never from the model's reply. Field names follow the Universal Agent
Handoff (UAH) where they mean the same thing.

| Field | From |
| --- | --- |
| `handoff_version` (`2.0`), `built_by` (`novous`) | Constants |
| `run_id`, `task_id`, `cycle`, `sending_agent`, `receiving_agent` | The task ledger (`receiving_agent` is `lead`) |
| `status` (`COMPLETED`, `INCOMPLETE`, `BLOCKED`, `FAILED`), `task_status` | The ledger status; `BLOCKED` when the member replied BLOCKED |
| `objective_summary`, `expected_output`, `started_at`, `ended_at`, `error` | The ledger |
| `input` | Which task's result the member was given: `{from_task, artifact_id, chars_shown, chars_total}` |
| `actions_performed` | The tool calls recorded during the task: `{tool, args}` (arguments cut to 300 characters) |
| `tool_failures` | `TOOL_CALL_END` events with an error during the task |
| `artifacts_created`, `supporting_evidence` | Artifacts stored during the task; those with a source URL |
| `checks` | Check entries (micro agents) posted for the task |
| `skill_results`, `verified` | The skill RESULT lines commands printed; the quotes passing evidence checkers made |
| `child_trace_id` | The squad run a Manager task started |
| `raw_content_reference`, `output_artifact_id`, `result_artifact_id`, `result_entry_id` | Where the full output and result are kept |

When the record would pass 20,000 characters, tool arguments are dropped first, then the longest lists are cut;
`omitted` says what.

## Integration

Imports no other Novous component and no other capability. `orchestration/logic_orchestration.py`
(`LeadPattern._delegate`) calls `build_handoff` after each task and posts the record to the squad scratchpad as
a `handoff` entry. The Run Inspector reads those entries.

## Migration

Moving `LeadPattern`, `SequentialPattern`, the Manager and the run service here waits until the shared
white-box tests (which reach into `orchestration.logic_orchestration`) can follow, behind compatibility
re-exports. DAG execution, conditional routing and parallel branches come after that (Phase 5).
