# Path change

One file holds the folder locations Novous uses outside its own code: `path_change/paths.json`
(gitignored, private to this computer). If you move one of these folders, change its path here.

```json
{
  "sandbox_root": "E:\\Novous5-misc\\sandbox",
  "rag_folder": "C:\\Rag-memory",
  "rag_home": ""
}
```

| Key | What it locates | Read by | When a change applies |
| --- | --- | --- | --- |
| `sandbox_root` | Folder holding the sandbox Python (`venv/`) that the Tool Workbench and squads' code runs use. Empty or unusable: `file_manager/workspace/sandbox`. | `code_sandbox` (and `codebuilder` through it) | After a server restart |
| `rag_folder` | The RAG-Memory app folder (its `ragmemory.json` gives the port; the daemon is started from here). Empty: the RAG-Memory Manager's choice (`%APPDATA%\RagMemory\implementations.json`), else `C:\Rag-memory`. | `ragMemory` | On the next RAG call |
| `rag_home` | Where that RAG-Memory keeps its data (the database). Empty: the same as `rag_folder`. | `ragMemory` | On the next RAG call |
| `file_manager_roots`, `active_file_manager_root` | Extra folders the Files tab and the agents' file tools may use, and the selected one. Written by the Files tab; leave them out to use only `file_manager/workspace`. | `file_manager`, `editor` | On the next file operation |

- Paths are absolute. Environment variables (`%USERPROFILE%`) and `~` are expanded.
- Set at least `rag_folder` to change where RAG-Memory is. `NOVOUS_RAG_URL` and `NOVOUS_RAG_IMPLEMENTATION`, when
  set, still win over this file (see `ragMemory/README_ragMemory.md`).
- If you move the sandbox, move the old `sandbox` folder to the new path too. Otherwise code runs with the
  server's own Python until you call `POST /api/sandbox/reset` (or install a package in the Tool Workbench),
  which creates an empty venv there; then reinstall its packages.
- Folders inside the app (`file_manager/workspace/`, `library/`, the `data/` folders) are not listed: they
  move with the app folder.

Files: `logic_path_change.py` (`AppPaths`, singleton `app_paths`: `read()` the whole file, `get(key)` one
path, both re-read on every call), `schemas_path_change.py` (`PathsFile`, the file's shape),
`interface_path_change.py` (exports `app_paths`; no routes).
