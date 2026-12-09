# tools/ — first-party agent tools and tool plugins

| File | What it holds |
| --- | --- |
| `interface_tools.py` | The doorway: `/api/tools/*` (catalog, library, health, custom tool registration, the paged workspace map); the public API is `tool_registry`, `workspace_files`, `code_change_preview`, the tool errors, and `ask_user_window` (forwarded at call time to the plugin module, which the catalog may reload). |
| `schemas_tools.py` | The request models. |
| `logic_tools.py` | The first-party tools (scratchpads, `call_subagent`, knowledge, file tools) and the classes behind them: `WorkspaceFileTools`, `CodeChangePreview`, `ToolRegistryService`. |
| `web_tools.py`, `promoted_tools.py` | Tool plugin modules: the tool catalog loads every `.py` here except the component's own files. `promoted_tools.py` is rewritten when a tested tool is promoted. |
| `data/` | Tool prompt wording and drafts (data, not code). |
