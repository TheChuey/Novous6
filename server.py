"""Novous server: mounts every component's router and serves the frontend.

Each backend component is a package with ``interface_<component>.py`` (its doorway: routes and public API),
``schemas_<component>.py`` and ``logic_<component>.py``; this file imports interfaces only
(see Novous_Software_Architecture.md).
"""
import os
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlencode

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from core_engine.interface_core_engine import router as core_router
from editor.interface_editor import router as editor_router
from file_manager.interface_file_manager import router as file_manager_router
from library.interface_library import router as library_router, subagent_router as subagent_library_router
from mcpServers.interface_mcpServers import router as mcp_router
from modelProfiles.interface_modelProfiles import router as model_profiles_router
from orchestration.interface_orchestration import router as orchestration_router
from ragMemory.interface_ragMemory import router as rag_router
from scratchpadMemory.interface_scratchpadMemory import router as scratchpad_router
from squads.interface_squads import folders_router as squad_folders_router
from squads.interface_squads import router as squads_router
from squads.interface_squads import prompt_starter_router
from squads.interface_squads import skills_router as squad_skills_router
from code_sandbox.interface_code_sandbox import router as code_sandbox_router
from skill_verifier.interface_skill_verifier import router as skill_verifier_router
from tools.interface_tools import router as tools_router
from agent_diagnostics.interface_agent_diagnostics import router as agent_diagnostics_router
from project_launcher.interface_project_launcher import router as project_launcher_router
# The Orchestration Engine's capabilities (artifacts, telemetry, ...) through its root interface.
from orchestration_engine import interface as orchestration_engine

@asynccontextmanager
async def lifespan(app: FastAPI):
    migrate_sandbox_environment()
    yield


app = FastAPI(title="Novous6", version="6.0.0", lifespan=lifespan)


def migrate_sandbox_environment():
    """Startup: move legacy state into place, then start the background workers."""
    import threading

    from library.interface_library import sync_libraries_on_startup
    from mcpServers.interface_mcpServers import start as start_mcp_clients
    from orchestration.interface_orchestration import squad_registry
    from ragMemory.interface_ragMemory import start_document_scanner
    from scratchpadMemory.interface_scratchpadMemory import code_scratchpad, scratchpad
    from squads.interface_squads import squad_manager
    from code_sandbox.interface_code_sandbox import sandbox_env

    scratchpad.migrate_legacy()
    code_scratchpad.migrate_legacy()
    squad_registry.migrate_legacy()
    # Squad folders moved from workspace/squads/ into library/squads/ (one squad.json each).
    squad_manager.migrate_legacy()
    # Register library/ agents and sub-agents (all subfolders) plus the extra paths in library_paths.json.
    sync_libraries_on_startup()
    threading.Thread(target=sandbox_env.migrate_legacy, daemon=True).start()
    # RAG runs as its own application (C:\Rag-memory); connect to it, starting it once if needed.
    start_document_scanner()
    # Connect to the MCP servers in mcpServers/mcp_servers.json; their tools join the catalog.
    start_mcp_clients()


# Mount Component Backend Routers
app.include_router(tools_router)
app.include_router(agent_diagnostics_router)
app.include_router(core_router)
app.include_router(editor_router)
app.include_router(squad_folders_router)
app.include_router(squad_skills_router)
app.include_router(skill_verifier_router)
app.include_router(code_sandbox_router)
app.include_router(file_manager_router)
app.include_router(model_profiles_router)
app.include_router(orchestration_router)
app.include_router(rag_router)
app.include_router(mcp_router)
app.include_router(scratchpad_router)
app.include_router(squads_router)
app.include_router(prompt_starter_router)
app.include_router(library_router)
app.include_router(subagent_library_router)
app.include_router(project_launcher_router)
for engine_router in orchestration_engine.routers:
    app.include_router(engine_router)

class RevalidateFrontendAssets:
    """Make browsers re-check pages, scripts and styles on every load, so UI updates show
    up without a hard refresh (unchanged files still come back as cheap 304s). API routes,
    including the SSE streams, pass through untouched."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["path"].startswith("/api/"):
            await self.app(scope, receive, send)
            return

        async def send_with_header(message):
            if message["type"] == "http.response.start":
                headers = [(k, v) for k, v in message.get("headers", []) if k.lower() != b"cache-control"]
                message["headers"] = headers + [(b"cache-control", b"no-cache")]
            await send(message)

        await self.app(scope, receive, send_with_header)


app.add_middleware(RevalidateFrontendAssets)


# Serve Static Assets (CSS, JS)
app.mount("/static", StaticFiles(directory=Path("frontend") / "static"), name="static")
# The Run Inspector's own HTML, CSS and JavaScript (orchestration_engine/telemetry/run_inspector/); the page
# itself is GET /run-inspector, a telemetry route.
app.mount("/run-inspector/static", StaticFiles(directory=orchestration_engine.inspector_static_dir),
          name="run-inspector-static")

# Mount Page Routes: the two main pages, each with its own HTML, CSS and JavaScript. The support sections
# (Tools, Inventory, Runs, File Manager, Knowledge, MCP Servers) open inside either page from its Support menu.
@app.get("/orchestrator-manager")
def orchestrator_manager_page():
    return FileResponse("frontend/pages/orchestrator_manager.html")

@app.get("/squad-developer")
def squad_developer_page():
    return FileResponse("frontend/pages/squad_developer.html")

@app.get("/agent-diagnostics")
def agent_diagnostics_page():
    return FileResponse("frontend/pages/agent_diagnostics.html")

@app.get("/")
def index_page(request: Request):
    # Old one-page links (/?tab=...) keep working: Squad Folders (tab=dashboard) is now Squad Developer,
    # everything else opens on Orchestrator Manager with its query (e.g. ?tab=tools&tool=x).
    params = dict(request.query_params)
    if params.get("tab") == "dashboard":
        params.pop("tab")
        page = "/squad-developer"
    else:
        page = "/orchestrator-manager"
    query = urlencode(params)
    return RedirectResponse(page + (f"?{query}" if query else ""), status_code=307)

@app.get("/inventory")
def inventory_page():
    return FileResponse("frontend/pages/inventory.html")

@app.api_route("/test", methods=["GET", "POST"])
def test_page():
    return FileResponse("frontend/pages/testing.html")

if __name__ == "__main__":
    import uvicorn
    host = os.getenv("PROJECT_MANAGER_HOST", "127.0.0.1")
    port = int(os.getenv("PROJECT_MANAGER_PORT", "8000"))
    # Open streams (squad runs) are cut after 5 s on Ctrl+C instead of blocking shutdown.
    # Both skill catalogs contain run data; changes there must not restart an active squad.
    # uvicorn matches excluded folders as absolute paths.
    root = Path(__file__).resolve().parent
    skill_folders = [root / "library" / "skills" / "scripts-skills"]
    uvicorn.run("server:app", host=host, port=port, reload=True, timeout_graceful_shutdown=5,
                reload_excludes=[str(folder) for folder in skill_folders if folder.is_dir()] or None)
