# Context capability (skeleton)

**Status:** skeleton. The folder, interface and primary class exist so the Orchestration Engine has its six
capabilities in place; nothing is implemented, and nothing imports it yet.

**Planned role (Phase 2):** context accounting and preparation. It will hold what an agent's prompt contains
and how much of the model's window each part takes: system and role, tool catalog, task and handoff,
scratchpad and evidence, reply reserve.

| File | Holds |
| --- | --- |
| `interface_context.py` | The doorway (exports nothing yet) |
| `context.py` | `ContextManager`, the primary class (docstring only) |

## Existing sources to bring in

| Source | What it does today |
| --- | --- |
| `core_engine/logic_context_window.py` | Token estimates (characters / 3.5, calibrated by Ollama's measured counts) and window levels. Its `build_report` and `summarize` have no callers. |
| `LeadPattern._post_context` and `_context_usage` (`orchestration/logic_orchestration.py`) | The context entries the scratchpad's Context window view shows; `CONTEXT_USAGE` events for the live gauge |

## Deferred

Segment budgets and capping (the blueprint's 15/20/35/15/15 split) wait until a real run shows the window is
the limit. The 2026-12-09 Literature Review runs peaked at 14% of 32k.
