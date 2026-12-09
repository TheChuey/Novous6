"""ragMemory doorway: Novous's compatibility layer for the standalone RAG-Memory application, and the one
module other components import from this component.

The RAG engine, its knowledge data, its MCP server and its desktop manager live in their
own application (by default ``C:\\Rag-memory``), which runs as a background daemon. This
module keeps the functions and routes Novous has always used, with the same signatures,
return shapes and exception types, and forwards them to that daemon over REST:

* Python functions for tools and orchestration: ``list_knowledge_sources``,
  ``selected_source_id``, ``search_knowledge``, ``list_documents``, ``read_document``,
  ``add_text``, ``add_source``, ``start_scan``, ``scan_status``.
* ``router``: ``/api/rag/*`` proxied to the daemon, so the Knowledge tab works unchanged,
  plus ``GET /api/rag/connection`` (which implementation Novous is using, and its health).
* ``start_document_scanner``: called at Novous startup; connects to the daemon in the
  background and starts it (detached, once) when it is not running.

Which implementation is used (first match wins):

1. ``configure(...)`` (tests and embedding applications);
2. ``NOVOUS_RAG_URL`` (+ ``NOVOUS_RAG_TOKEN``): any daemon, never auto-started;
3. ``NOVOUS_RAG_IMPLEMENTATION``: an id from the RAG-Memory Manager registry;
4. the registry's active implementation (``%APPDATA%\\RagMemory\\implementations.json``);
5. ``C:\\Rag-memory`` on port 8765.

Set ``NOVOUS_RAG_AUTOSTART=0`` to never start a daemon from Novous.

Lifetime: Novous registers itself as the local daemon's owner, so RAG-Memory stops about
20 seconds after Novous stops (an auto-reload comes back sooner and keeps it running).
Set ``NOVOUS_RAG_STOP_WITH_NOVOUS=0`` to leave RAG-Memory running after Novous exits.
``stop_service`` / ``start_service`` (the Knowledge tab's Stop RAG / Start RAG buttons)
stop it on demand; after a stop Novous does not auto-start it again until Start.
"""


from __future__ import annotations

from pathlib import Path

import httpx
from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool

from ragMemory.logic_ragMemory import (
    LONG_TIMEOUT,
    SHORT_TIMEOUT,
    _http,
    add_source,
    add_text,
    configure,
    connection_info,
    default_branch,
    default_branch_id,
    ensure_running,
    list_documents,
    list_knowledge_sources,
    open_manager,
    read_document,
    resolve_target,
    scan_status,
    search_knowledge,
    selected_source_id,
    start_document_scanner,
    start_scan,
    start_service,
    stop_service,
)
from ragMemory.schemas_ragMemory import RagTarget

__all__ = ["RagTarget", "router", "add_source", "add_text", "configure", "connection_info", "default_branch", "default_branch_id", "ensure_running", "list_documents", "list_knowledge_sources", "open_manager", "read_document", "resolve_target", "scan_status", "search_knowledge", "selected_source_id", "start_document_scanner", "start_scan", "start_service", "stop_service"]

router = APIRouter()


# --- routes: /api/rag/* proxied to the daemon -----------------------------------------

_HOP_HEADERS = {"content-length", "transfer-encoding", "connection", "content-encoding", "keep-alive"}
_BLOCKED_PATHS = {"shutdown"}  # The daemon is stopped from its own manager, not from Novous's web UI.


@router.get("/api/rag/connection")
def api_rag_connection():
    return connection_info()


_LOCAL_CLIENTS = {"127.0.0.1", "::1", "localhost"}


@router.post("/api/rag/manager/open")
def api_open_rag_manager(request: Request):
    """Open the RAG-Memory Manager window; only for a browser on this same computer."""
    if (request.client.host if request.client else "") not in _LOCAL_CLIENTS:
        raise HTTPException(status_code=403, detail="The RAG-Memory Manager can only be opened from this computer.")
    try:
        return open_manager()
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except OSError as exc:
        raise HTTPException(status_code=500, detail=f"Could not start the RAG-Memory Manager: {exc}") from exc


def _require_local_client(request: Request) -> None:
    if (request.client.host if request.client else "") not in _LOCAL_CLIENTS:
        raise HTTPException(status_code=403, detail="RAG-Memory can only be started or stopped from this computer.")


@router.post("/api/rag/service/stop")
def api_stop_rag_service(request: Request):
    """Stop RAG-Memory (the Knowledge tab's Stop RAG button)."""
    _require_local_client(request)
    try:
        return {**stop_service(), "connection": connection_info()}
    except PermissionError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except (RuntimeError, ValueError) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/api/rag/service/start")
async def api_start_rag_service(request: Request):
    """Start RAG-Memory (the Knowledge tab's Start RAG button)."""
    _require_local_client(request)
    try:
        health = await run_in_threadpool(start_service)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return {"running": True, "health": health, "connection": connection_info()}


def _forward(method: str, path: str, query: list[tuple[str, str]], body: bytes, content_type: str) -> Response:
    target = resolve_target()
    headers = {"Content-Type": content_type} if content_type else {}
    timeout = LONG_TIMEOUT if path in {"documents", "search", "documents/read"} else SHORT_TIMEOUT

    def send() -> httpx.Response:
        return _http(resolve_target()).request(method, f"/api/rag/{path}", params=query, content=body,
                                               headers=headers, timeout=timeout)

    try:
        response = send()
    except httpx.TransportError:
        try:
            ensure_running()
            response = send()
        except Exception as exc:  # noqa: BLE001 - reported to the browser as 503
            log = Path(target.home or target.folder or ".") / "data" / "logs" / "daemon.log"
            detail = f"RAG-Memory is not running at {target.url} ({exc})."
            if target.kind == "local":
                detail += f" Start it from the RAG-Memory Manager or see {log}."
            raise HTTPException(status_code=503, detail=detail) from exc
    passthrough = {key: value for key, value in response.headers.items() if key.lower() not in _HOP_HEADERS}
    return Response(content=response.content, status_code=response.status_code, headers=passthrough)


@router.api_route("/api/rag/{path:path}", methods=["GET", "POST", "PUT", "DELETE", "PATCH"])
async def api_rag_proxy(path: str, request: Request):
    if path.strip("/") in _BLOCKED_PATHS:
        raise HTTPException(status_code=403, detail="Stop RAG-Memory from its own manager window.")
    body = await request.body()
    return await run_in_threadpool(
        _forward, request.method, path, list(request.query_params.multi_items()), body,
        request.headers.get("content-type", ""),
    )
