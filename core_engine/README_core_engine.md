# core_engine/ — the agent runtime

The agent library, the Think-Act-Observe agent loop, the tool catalog and its built-in tools, the model
limits and installed-model list, agent scaffolding and system state. Novous6 has no chat: agents run inside
squads (`orchestration`).

| File | What it holds |
| --- | --- |
| `interface_core_engine.py` | The doorway: the agent, project, health and model routes (`GET /api/models`), and the public API every other component imports (`Agent`, `agent_library`, `apply_model_limits`, `model_catalog`, `tool_catalog`, `tool`, `serialized_ollama_chat`, the session helpers, `PROFILE_HOOKS` / `TOOL_RESULT_HOOKS`, `context_window`, `library_sources`...). |
| `schemas_core_engine.py` | `AgentProfile` and the request models of the core routes. |
| `logic_core_engine.py` | The classes: `AgentLibrary`, `Agent`, `ToolCatalog` (with the built-in tools), `apply_model_limits`, `ModelCatalog`; then, in their own sections, `AgentManagementService` (agent scaffolding) and `ProjectStateService` / `SystemHealthService` (system state). Singletons: `agent_library`, `tool_catalog`, `model_catalog`, `agent_management`, `project_state`, `system_health`. |
| `logic_context_window.py` | Context-window accounting: how many tokens a model call uses, per part. |
| `logic_library_sources.py` | Where agent definitions live: the built-in `library/` plus extra sources, the nearest copy of a definition, `prefer_folder` for a squad run. `AgentLibrary` is built on it. |

The tool catalog loads `tools/logic_tools.py` and the plugin files in `tools/` itself (plugin loading by
module name, not an import of another component's internals), and MCP tools through
`mcpServers.interface_mcpServers`. core_engine imports editor and modelProfiles when it loads; it reaches
orchestration, codebuilder, tools and ragMemory only lazily (inside the built-in tools), because those
components import core_engine.

`Agent.on_request` (Novous5-v1) is an optional callback, like `on_round`: before each model call it receives the
request (`{model, messages, tools, options, format}`) and the round, and may return a request id that
`on_round` then reports. Orchestration sets it to archive exact requests; a failing callback never stops the
turn. core_engine imports nothing from `orchestration_engine`.
