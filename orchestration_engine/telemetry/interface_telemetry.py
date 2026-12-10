"""Telemetry capability: the doorway.

Public API (``__all__``): ``telemetry_suite`` (the one ``TelemetrySuite``), ``TelemetrySuite``,
``INSPECTOR_DIR`` (the Run Inspector's static files) and ``router``.

Routes:
    GET /run-inspector                                     the Run Inspector page (its files: /run-inspector/static)
    GET /api/telemetry/runs                                archived runs, newest first
    GET /api/telemetry/runs/{run_id}                       {run, result}: the run's meta and its archived result
    GET /api/telemetry/runs/{run_id}/events?after=         archived events after a sequence number
    GET /api/telemetry/runs/{run_id}/requests              one summary per recorded model request
    GET /api/telemetry/runs/{run_id}/requests/{request_id} the exact request, rebuilt from its chain
"""
from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse

from orchestration_engine.telemetry.telemetry import TelemetrySuite

INSPECTOR_DIR = Path(__file__).resolve().parent / "run_inspector"

telemetry_suite = TelemetrySuite()

router = APIRouter(tags=["telemetry"])


def _known(run_id: str) -> None:
    if not telemetry_suite.valid_run_id(run_id):
        raise HTTPException(status_code=400, detail="Invalid run id.")


@router.get("/run-inspector", include_in_schema=False)
def run_inspector_page():
    return FileResponse(INSPECTOR_DIR / "run_inspector.html")


@router.get("/api/telemetry/runs")
def list_runs():
    return {"runs": telemetry_suite.list_runs()}


@router.get("/api/telemetry/runs/{run_id}")
def get_run(run_id: str):
    _known(run_id)
    info, result = telemetry_suite.run_info(run_id), telemetry_suite.read_result(run_id)
    if info is None and result is None:
        raise HTTPException(status_code=404, detail="This run is not in the archive.")
    return {"run": info or {"run_id": run_id}, "result": result}


@router.get("/api/telemetry/runs/{run_id}/events")
def get_run_events(run_id: str, after: int = Query(0, ge=0)):
    _known(run_id)
    return {"run_id": run_id, "events": telemetry_suite.read_events(run_id, after)}


@router.get("/api/telemetry/runs/{run_id}/requests")
def list_run_requests(run_id: str):
    _known(run_id)
    return {"run_id": run_id, "requests": telemetry_suite.list_requests(run_id)}


@router.get("/api/telemetry/runs/{run_id}/requests/{request_id}")
def get_run_request(run_id: str, request_id: str):
    _known(run_id)
    request = telemetry_suite.read_request(run_id, request_id)
    if request is None:
        raise HTTPException(status_code=404, detail="No recorded request with this id.")
    return request


__all__ = ["telemetry_suite", "TelemetrySuite", "INSPECTOR_DIR", "router"]
