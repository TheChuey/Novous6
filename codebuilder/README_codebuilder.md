# codebuilder/ — the code-running engine

Novous6 has no Code Builder page, terminal or `/api/codebuilder/*` routes. This component keeps the engine
that squads run code through: the `run_python_code` tool, the code squad (code-planer, code-builder, tester,
code-troubleshooter) and skill commands.

| File | What it holds |
| :-- | :-- |
| `interface_codebuilder.py` | The doorway (no routes). Public API: `execute_python_code`, `CodeExecutionRequest`, `CodeExecutionResult`, `DiagnosticItem`. |
| `schemas_codebuilder.py` | Request and result models, `DiagnosticItem`, `StuckInfo` (pydantic only). |
| `logic_codebuilder.py` | The engine: isolated child-process runs and stuck handling. `execute_python_code` (buffered), `run_stream` (the event stream it reads), `cancel_run`, `resolve_python`. |
| `markdown/CODEBUILDER-MASTER.md` | Reference: the tool catalog, agent-facing tools and tool promotion. |

The engine imports no other component at load time. It reaches `code_sandbox` lazily, only to find the
sandbox interpreter (`$NOVOUS2_PYTHON` overrides it).

## Agent tools

`run_python_code`, `preview_editor_code` and `inspect_http_routes` are core built-in tools (provider
`codebuilder`) defined in `core_engine/logic_core_engine.py`. `run_python_code` reaches the engine through
`codebuilder.interface_codebuilder`. The `codebuilder` agent environment (`environment: codebuilder` in an
agent's front matter) gives the coding agents these tools by default.

## When code gets stuck

Both modes run in a child process under one supervisor, so user code can never freeze the server.

| Situation | What happens |
| :-- | :-- |
| Infinite loop / long `sleep` / blocking call | Killed at the deadline. `faulthandler` reports the line it was stuck on. |
| Unbounded `print` loop | Stopped at 64 KiB (`output_limit`) instead of spinning until timeout. |
| `input()` | stdin is closed: immediate `EOFError`, no hang. |
| Code spawned child processes | The whole process tree is killed (`taskkill /T` on Windows, process group elsewhere). |
| Stream abandoned | Closing the generator kills the run; a watchdog kills it at `timeout + 1s` regardless. |
| Caller wants to stop it | `cancel_run(run_id)` (the id is in the stream's `start` event). |
| Agent runs hanging code | `run_python_code` returns `timed_out` + `stuck {reason, line, source, hint}` so the model can fix it. |

`timeout_seconds` is clamped to 0.1–480 s. `safe` mode keeps stdout and stderr apart; `risky` mode merges
them in order.

## Tests

The engine tests are the `# --- engine` sections of `Novous5-misc/tests/test_tools_and_components.py`
(from the app folder: `python -m pytest E:\Novous5-misc\tests\test_tools_and_components.py -q`; no Ollama
required).
