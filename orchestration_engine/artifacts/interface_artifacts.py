"""Artifacts capability: the doorway.

Public API (``__all__``): ``artifact_manager`` (the one ``ArtifactManager``), ``ArtifactManager``, ``KINDS``,
``READ_LIMIT`` and ``router``.

Routes (read-only; storing happens in code, never over HTTP):
    GET /api/artifacts/runs/{run_id}?kind=&tag=&task_id=&agent=   a run's artifacts, oldest first
    GET /api/artifacts/{artifact_id}                               metadata and children
    GET /api/artifacts/{artifact_id}/content?offset=&limit=        one page of content (limit <= 50,000)
    GET /api/artifacts/{artifact_id}/lineage                       ancestors and children
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query

from orchestration_engine.artifacts.artifacts import KINDS, MAX_READ_LIMIT, READ_LIMIT, ArtifactManager

artifact_manager = ArtifactManager()

router = APIRouter(prefix="/api/artifacts", tags=["artifacts"])


@router.get("/runs/{run_id}")
def list_run_artifacts(run_id: str, kind: str = "", tag: str = "", task_id: str = "", agent: str = ""):
    if not artifact_manager.valid_run_id(run_id):
        raise HTTPException(status_code=400, detail="Invalid run id.")
    return {"run_id": run_id,
            "artifacts": artifact_manager.query(run_id, kind=kind, tag=tag, task_id=task_id, agent=agent)}


@router.get("/{artifact_id}")
def get_artifact(artifact_id: str):
    meta = artifact_manager.get(artifact_id)
    if meta is None:
        raise HTTPException(status_code=404, detail="No artifact with this id.")
    return {"artifact": meta, "children": artifact_manager.children(meta["artifact_id"])}


@router.get("/{artifact_id}/content")
def get_artifact_content(artifact_id: str, offset: int = Query(0, ge=0),
                         limit: int = Query(READ_LIMIT, ge=1, le=MAX_READ_LIMIT)):
    page = artifact_manager.read(artifact_id, offset=offset, limit=limit)
    if page is None:
        raise HTTPException(status_code=404, detail="No artifact with this id.")
    return page


@router.get("/{artifact_id}/lineage")
def get_artifact_lineage(artifact_id: str):
    lineage = artifact_manager.lineage(artifact_id)
    if lineage is None:
        raise HTTPException(status_code=404, detail="No artifact with this id.")
    return lineage


__all__ = ["artifact_manager", "ArtifactManager", "KINDS", "READ_LIMIT", "router"]
