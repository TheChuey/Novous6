# editor/ — project files

Novous6 has no Editor page. This component keeps the workspace file service that agents' file tools,
the code squad and the library use, and the read-only file viewer's one route.

| File | What it holds |
| --- | --- |
| `interface_editor.py` | The doorway: `GET /api/file/read` (the read-only viewer opened from Files, Runs and Inventory); the public API is `editor_files`. |
| `schemas_editor.py` | What the file service returns: `FileContent`, `FileWritten`, `PathDeleted`, `PathCreated`, `TreeNode`. |
| `logic_editor.py` | `EditorFileOperations` (`editor_files`: read, write, create, delete and the tree, rooted at the workspace, `file_manager/workspace/` (`PROJECT_ROOT`), with `library/` and the allowed roots). |

core_engine imports this component when it loads, so the editor reaches back to core_engine (for the
library sources) only lazily, inside the one method that needs it.
