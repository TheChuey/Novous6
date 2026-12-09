"""Editor doorway: GET /api/file/read (the read-only file viewer) and the workspace file service.

Novous5 has no Editor page; agents' file tools, the code squad and the library use editor_files.

Public API (for other components):
    router            GET /api/file/read
    editor_files      read, write, create, delete and list files in the workspace
"""


from fastapi import APIRouter, HTTPException

from editor.logic_editor import editor_files

__all__ = ["editor_files", "router"]

router = APIRouter()


# --- REST endpoints --------------------------------------------------------

@router.get("/api/file/read")
def api_read_file(path: str):
    try:
        return editor_files.read_file_content(path)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
