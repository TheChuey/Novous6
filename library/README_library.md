# Agent library

One folder for every prompt: primary agents are `.md` files, sub-agents are `.yaml` files.

- `squads/<squad>/` - the lead and members of one squad.
- `agents/<name>/` - a standalone agent plus the sub-agents it calls.
- `uncategorized/` - anything not filed yet (new prompts are saved here by default).

Ids are global. A sub-agent may be copied into every folder that uses it; when an agent
or squad runs, the copy in its own folder is used first ("nearest copy wins"). Add a
comment at the top of each copy saying who uses it.

Extra folders anywhere on disk can be added in `library_paths.json` (Inventory -> Sources).

## The library component

The Python next to these folders is the `library` component:

| File | What it holds |
| --- | --- |
| `interface_library.py` | The doorway: `/api/library` and `/api/subagent-library` routes, and the public API other components import (the catalogs, `sync_libraries_on_startup`). |
| `schemas_library.py` | `LibrarySourceEntry`, `LibraryPathsRequest`. |
| `logic_library.py` | `LibraryCatalog`: scans, flags what is new since the last sync, edits `library_paths.json`; `sync_libraries_on_startup`. |

The source resolver itself (built-in library plus extra sources, nearest copy of a definition, `prefer_folder`
for a squad run) is `core_engine/logic_library_sources.py`: the agent library in core_engine is built on it.
Other components get it as `library_sources` from `core_engine.interface_core_engine`.
