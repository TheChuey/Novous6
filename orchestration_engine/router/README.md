# Router capability (skeleton)

**Status:** skeleton. The folder, interface and primary class exist so the Orchestration Engine has its six
capabilities in place; nothing is implemented, and nothing imports it yet.

**Planned role (Phase 4):** data routing between tasks, with input and output contracts and validation before a
payload moves on.

| File | Holds |
| --- | --- |
| `interface_router.py` | The doorway (exports nothing yet) |
| `router.py` | `DataRouter`, the primary class (docstring only) |

## Existing sources to bring in

| Source | What it does today |
| --- | --- |
| `novous_steps` | `StepInput` / `StepOutput` (the only typed step contract), `ToolSpec`, `check_input`, `check_output`, `check_claims`, `check_tool_call` |
| `orchestration/logic_orchestration.py` | `LeadPattern.validate_decision` and `_LeadState.allowed_next`: which agent may run next on the squad's graph |
| `squads` | `validate_pipeline`: the graph's own rules |

## Deferred

Advanced routing (conditional edges, multi-parent joins) waits until real orchestration workflows need it.
