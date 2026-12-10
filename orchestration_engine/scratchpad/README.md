# Scratchpad capability (skeleton)

**Status:** skeleton. The folder, interface and primary class exist so the Orchestration Engine has its six
capabilities in place; nothing is implemented, and nothing imports it yet.

**Planned role (Phase 3):** agent communication and persistent scratchpads, plus the shared Universal Agent
Handoff (UAH) contract.

| File | Holds |
| --- | --- |
| `interface_scratchpad.py` | The doorway (exports nothing yet) |
| `scratchpad.py` | `ScratchpadManager`, the primary class (docstring only) |

## Existing sources to bring in

| Source | What it does today |
| --- | --- |
| `scratchpadMemory/` | The four stores: agent, coding, squad (one record per run) and chat. The squad scratchpad holds the kinds plan, code, test, fix, summary, note, context, decision, task, result, check and (since v1) handoff. |
| `tools/logic_tools.py` | The agents' `write_*` / `read_*` scratchpad tools |
| `execution` | The code-built handoff record, posted as `handoff` entries. Phase 3 makes it the shared UAH contract. |

## Rules for the move

- Keep the existing data format and history.
- No scoped (shared, private, global) partitions or read-back protocol until a real run shows the need.
