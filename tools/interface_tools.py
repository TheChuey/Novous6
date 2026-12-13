"""tools doorway: the /api/tools/* routes (catalog, library, health, custom tool registration and the paged
workspace map), and the one module other components import from tools.

Public API for other components:
    tool_registry, workspace_files, code_change_preview, ToolConflictError, ToolNotFoundError, ToolReadOnlyError
    ask_user_window(questions)        the pop-up questionnaire (a tool in the promoted_tools.py plugin module)
    research_checks()                 the Research Squad's check functions (the research_checks.py plugin module)
"""

from fastapi import APIRouter, HTTPException

from core_engine.interface_core_engine import tool_catalog
from tools.logic_tools import (
    ToolConflictError,
    ToolNotFoundError,
    ToolReadOnlyError,
    code_change_preview,
    tool_registry,
    workspace_files,
)
from tools.schemas_tools import RegisterToolRequest, ToolPromptRequest, ToolTitleRequest, UpdateToolRequest

__all__ = ["ToolConflictError", "ToolNotFoundError", "ToolReadOnlyError", "ask_user_window", "code_change_preview",
           "research_checks", "router", "tool_registry", "workspace_files"]


def research_checks():
    """The plugin module tools/research_checks.py (check_web_lines, accepted_sources, accepted_notes, ...),
    taken at call time for the same reason as ask_user_window: the catalog may re-execute plugin files."""
    from tools import research_checks as current

    return current


def ask_user_window(questions: str) -> str:
    """Show the pop-up questionnaire on the user's PC and return the answers as JSON text.

    Forwards to the plugin module tools/promoted_tools.py at call time: the tool catalog re-executes plugin
    files (a promoted tool rewrites that file), so a reference taken at import time could be stale."""
    from tools.promoted_tools import ask_user_window as current

    return current(questions)


router = APIRouter()


@router.get("/api/tools")
def api_list_tools():
    rep = tool_registry.catalog_report()
    return {
        "tools": tool_registry.list_tools(),
        "providers": tool_registry.provider_bindings(),
        "warnings": rep.get("warnings", []),
    }


@router.get("/api/tools/library")
def api_tool_library():
    return {"tools": tool_registry.list_tools_directory()}


@router.get("/api/tools/health")
def api_tools_health():
    errors = tool_catalog.get_load_errors()
    return {
        "status": "healthy" if not errors else "degraded",
        "load_errors": errors,
        "warnings": tool_registry.catalog_report().get("warnings", []),
    }


@router.post("/api/tools/register")
def api_register_tool(req: RegisterToolRequest):
    try:
        return tool_registry.register_tool(req.source, req.name)
    except ToolConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@router.get("/api/tools/{name}")
def api_get_tool(name: str):
    tool_catalog.load_tools()
    meta = tool_catalog.registry.get(name)
    if not meta:
        raise HTTPException(status_code=404, detail=f"Tool '{name}' not found.")
    promoted = set(tool_registry.list_promoted_tool_names())
    return {
        "name": meta["name"],
        "provider": meta["provider"],
        "description": meta["description"],
        "signature": meta["signature"],
        "custom": meta["name"] in promoted or meta.get("custom", False),
    }


@router.get("/api/tools/{name}/details")
def api_get_tool_details(name: str):
    try:
        return tool_registry.get_tool_details(name)
    except ToolNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.put("/api/tools/{name}")
def api_update_tool(name: str, req: UpdateToolRequest):
    try:
        return tool_registry.update_tool(name, req.source)
    except ToolReadOnlyError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@router.put("/api/tools/{name}/prompt")
def api_set_tool_prompt(name: str, req: ToolPromptRequest):
    try:
        return tool_registry.set_prompt_description(name, req.prompt_description)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@router.put("/api/tools/{name}/title")
def api_set_tool_title(name: str, req: ToolTitleRequest):
    try:
        return tool_registry.set_tool_title(name, req.title)
    except ToolNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@router.delete("/api/tools/{name}")
def api_delete_tool(name: str):
    try:
        return tool_registry.remove_tool(name)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))
