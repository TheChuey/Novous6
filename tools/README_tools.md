# tools/ — first-party agent tools and tool plugins

| File | What it holds |
| --- | --- |
| `interface_tools.py` | The doorway: `/api/tools/*` (catalog, library, health, custom tool registration, the paged workspace map); the public API is `tool_registry`, `workspace_files`, `code_change_preview`, the tool errors, and `ask_user_window` (forwarded at call time to the plugin module, which the catalog may reload). |
| `schemas_tools.py` | The request models. |
| `logic_tools.py` | The first-party tools (scratchpads, `call_subagent`, knowledge, file tools) and the classes behind them: `WorkspaceFileTools`, `CodeChangePreview`, `ToolRegistryService`. |
| `web_tools.py`, `promoted_tools.py`, `topic_sources.py`, `research_checks.py` | Tool plugin modules (`topic_sources.py`: Topic Explorer's source list and checking tools; `research_checks.py`: the Research Squad's check tools): the tool catalog loads every `.py` here except the component's own files. `promoted_tools.py` is rewritten when a tested tool is promoted. |
| `data/` | Tool prompt wording and drafts (data, not code). |

Novous6 (`orchestration_engine` artifacts; introduced during Novous5-v1 development):

- `read_artifact(artifact_id, offset)` in `logic_tools.py` reads an artifact of the current squad run, 8,000
  characters at a time, and says how to read on. It is not given to any agent by default; a member that has it
  is told, where its input was cut, which artifact holds the rest.
- `web_tools.py` stores what it finds, whole, for the run it serves: `scrape_urls` each page (a PDF up to 300
  pages and 1,000,000 characters, while the model still gets the same first pages as before) and
  `factual_lookup` its uncut results. Outside a squad run nothing is stored, and storing never changes what
  the tool returns.
