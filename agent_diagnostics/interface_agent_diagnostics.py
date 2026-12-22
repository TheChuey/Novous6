"""Diagnostic case and run API; exports router and diagnostics service."""

from fastapi import APIRouter, HTTPException
import httpx
import ollama

from pydantic import BaseModel, Field

from .logic_agent_diagnostics import check_model, describe, diagnostics, refine_suggestions, suggest
from .parts_diagnostics import list_parts, part_code, run_part_cases, run_part_once
from .schemas_agent_diagnostics import DiagnosticCase, DiagnosticSelection, ModelCheck, SuggestionRefinement
from parts.logic_parts import PartError


class PartTry(BaseModel):
    """One ad-hoc run of a part: a question, the single input, and an optional model."""

    question: str = ""
    input: dict = Field(default_factory=dict)
    model: str = ""


class PartRun(BaseModel):
    """Run a part's recorded cases. ``replay`` feeds each case's recorded model_reply instead of the live
    model (deterministic, one run); otherwise the live model answers ``repeats`` times."""

    model: str = ""
    repeats: int | None = None
    replay: bool = False

__all__ = ["diagnostics", "router"]

router = APIRouter(prefix="/api/agent-diagnostics", tags=["Agent diagnostics"])


@router.post("/describe")
def describe_agent(selection: DiagnosticSelection):
    try:
        return describe(selection)
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/suggestions")
def suggest_cases(selection: DiagnosticSelection):
    try:
        return diagnostics.assist(suggest, selection)
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except (TimeoutError, httpx.HTTPError, ollama.ResponseError) as exc:
        raise HTTPException(502, f"Could not generate suggestions: {exc}") from exc


@router.post("/model-check")
def model_check(request: ModelCheck):
    try:
        return diagnostics.assist(check_model, request)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except (TimeoutError, httpx.HTTPError, ollama.ResponseError) as exc:
        raise HTTPException(502, f"Could not check the model: {exc}") from exc


@router.post("/suggestions/refine")
def refine_cases(request: SuggestionRefinement):
    try:
        return diagnostics.assist(refine_suggestions, request)
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except (TimeoutError, httpx.HTTPError, ollama.ResponseError) as exc:
        raise HTTPException(502, f"Could not regenerate suggestions: {exc}") from exc


@router.get("/cases")
def list_cases():
    return {"cases": diagnostics.cases()}


@router.get("/cases/{identifier}")
def get_case(identifier: str):
    try:
        return diagnostics.load("cases", identifier)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.post("/cases")
def save_case(case: DiagnosticCase):
    return diagnostics.save_case(case)


@router.post("/runs")
def start_run(case: DiagnosticCase):
    try:
        return diagnostics.start(case)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.get("/runs")
def list_runs():
    return {"runs": diagnostics.runs()}


@router.get("/runs/{identifier}")
def get_run(identifier: str):
    try:
        return diagnostics.get_run(identifier)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.post("/runs/{identifier}/cancel")
def cancel_run(identifier: str):
    try:
        diagnostics.cancel(identifier)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"status": "cancelling"}


# --- Novus7 parts: run an agent package's recorded cases through run_part ----------------------

@router.get("/parts")
def parts_list():
    """Every part in library/agents/ with its contracts, reliability bar and case names."""
    return {"parts": list_parts()}


@router.get("/parts/{part_id}/code")
def parts_code(part_id: str):
    """The part's agent.yaml and Python modules, read-only, for the "View Python code" viewer."""
    try:
        return part_code(part_id)
    except PartError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.post("/parts/{part_id}/run")
def parts_run(part_id: str, request: PartRun | None = None):
    """Run a part's cases: live against the model (default) or by replaying each case's recorded reply."""
    req = request or PartRun()
    try:
        return run_part_cases(part_id, model=req.model, repeats=req.repeats, replay=req.replay)
    except PartError as exc:
        raise HTTPException(400, str(exc)) from exc
    except (TimeoutError, httpx.HTTPError, ollama.ResponseError) as exc:
        raise HTTPException(502, f"Could not run the part's cases: {exc}") from exc


@router.post("/parts/{part_id}/try")
def parts_try(part_id: str, request: PartTry):
    """Run one part once, live, on a question and input you supply — testing an agent by hand."""
    try:
        return run_part_once(part_id, question=request.question, input_data=request.input, model=request.model)
    except PartError as exc:
        raise HTTPException(400, str(exc)) from exc
    except (TimeoutError, httpx.HTTPError, ollama.ResponseError) as exc:
        raise HTTPException(502, f"Could not run the part: {exc}") from exc
