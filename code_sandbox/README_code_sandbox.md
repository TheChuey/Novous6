# code_sandbox/ — sandbox and Tool Workbench

| File | What it holds |
| --- | --- |
| `interface_code_sandbox.py` | The doorway: `/api/testing/tool-workbench/*` and `/api/sandbox/*`; the public API is `sandbox_env` (the codebuilder engine runs code with the sandbox interpreter). |
| `schemas_code_sandbox.py` | The request models. |
| `logic_code_sandbox.py` | `SandboxEnvManager` (`sandbox_env`: the sandbox virtualenv), `ToolWorkbench` (`tool_workbench`: test, generate and promote tools). |
| `logic_tool_drafts.py` | `ToolDraftStore` (`tool_drafts`): the Tool Wizard's unsaved drafts (kept in `tools/data/tool_drafts.json`). |

The sandbox's folder is `sandbox_root` in `path_change/paths.json` (here `E:\Novous5-misc\sandbox`), or
`file_manager/workspace/sandbox` when that setting is missing. It is read when the server starts. Without a
venv there, code runs with the server's own Python, so after changing the setting call `POST /api/sandbox/reset`
to create it.
