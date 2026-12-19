"""HTTP interface for the project launcher: ``POST /api/project-manager/start``."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from project_launcher import logic_project_launcher as launcher

router = APIRouter(prefix="/api/project-manager", tags=["Project Manager"])


@router.post("/start")
def start_project_manager():
    """Launch the Novous Project Manager desktop app on the Novous6 host (or report it is already open)."""
    try:
        return launcher.launch()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except OSError as exc:  # pragma: no cover - defensive
        raise HTTPException(status_code=500, detail=str(exc)) from exc
