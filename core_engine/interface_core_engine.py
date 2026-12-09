"""core_engine doorway: the agent, project-state, health and model routes, and the one module other
components import from core_engine.

Public API for other components:
    Agents and the runtime   Agent, AgentProfile, AgentTurnStopped, agent_library, agent_management,
                             apply_model_limits, parse_yaml_frontmatter, wrap_flat_arguments, ROUNDS_EXHAUSTED_REPLY,
                             PROFILE_HOOKS, TOOL_RESULT_HOOKS (orchestration registers its hooks here)
    Tools                    tool (the decorator tool modules use), tool_catalog
    Sessions                 current_agent_id(), current_session_id(), set_current_session_id(),
                             reset_current_session_id()
    Models                   serialized_ollama_chat (one model call at a time), model_catalog (installed models)
    Helper modules           context_window (context accounting), library_sources (library folders and the
                             nearest copy of a definition)
"""

from fastapi import APIRouter, HTTPException

from core_engine import logic_context_window as context_window
from core_engine import logic_library_sources as library_sources
from core_engine.logic_core_engine import (
    PROFILE_HOOKS,
    ROUNDS_EXHAUSTED_REPLY,
    TOOL_RESULT_HOOKS,
    Agent,
    AgentTurnStopped,
    agent_library,
    agent_management,
    apply_model_limits,
    current_agent_id,
    current_session_id,
    model_catalog,
    parse_yaml_frontmatter,
    project_state,
    reset_current_session_id,
    serialized_ollama_chat,
    set_current_session_id,
    system_health,
    tool,
    tool_catalog,
    wrap_flat_arguments,
)
from core_engine.schemas_core_engine import (
    AgentDefinitionKind,
    AgentEnvironment,
    AgentProfile,
    AgentReminderRequest,
    AgentToolsRequest,
    CreateAgentRequest,
    ProjectStateRequest,
)

__all__ = ["PROFILE_HOOKS", "ROUNDS_EXHAUSTED_REPLY", "TOOL_RESULT_HOOKS", "Agent", "AgentProfile", "AgentTurnStopped",
           "agent_library", "agent_management", "apply_model_limits", "context_window",
           "current_agent_id", "current_session_id", "library_sources", "model_catalog", "parse_yaml_frontmatter",
           "reset_current_session_id", "router", "serialized_ollama_chat", "set_current_session_id", "tool",
           "tool_catalog", "wrap_flat_arguments"]

router = APIRouter()


@router.get("/api/project")
def api_get_project():
    return project_state.get_project_state()


@router.post("/api/project")
def api_save_project(req: ProjectStateRequest):
    try:
        return project_state.save_project_state(req.model_dump())
    except OSError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get("/api/health")
def api_health():
    return system_health.get_health()


@router.get("/api/agents")
def api_list_agents(environment: AgentEnvironment = "workspace"):
    agents = agent_library.list_agents(environment)
    return {"agents": agents, "errors": agent_library.load_errors}


@router.post("/api/workspace/agents/scaffold")
def api_scaffold_workspace_agent(req: CreateAgentRequest):
    try:
        return agent_management.scaffold_agent(
            req.agent_id, req.name, req.description, req.mode, req.squad, "workspace",
            folder=req.folder or None,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.put("/api/workspace/agents/{agent_id}")
def api_update_workspace_agent(agent_id: str, req: dict):
    try:
        return agent_management.save_agent_meta(agent_id, req)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/api/workspace/agents/{agent_id}/squad")
def api_agents_by_squad(squad: str = ""):
    return {"squad": squad, "agents": agent_management.agents_for_squad(squad)}


@router.put("/api/agent-tools/{kind}/{agent_id}")
def api_set_agent_tools(kind: AgentDefinitionKind, agent_id: str, req: AgentToolsRequest):
    try:
        subagents = None if req.subagents is None else [entry.model_dump() for entry in req.subagents]
        return agent_library.set_agent_tools(kind, agent_id, req.tools, req.mode, subagents)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.put("/api/agent-reminder/{kind}/{agent_id}")
def api_set_agent_reminder(kind: AgentDefinitionKind, agent_id: str, req: AgentReminderRequest):
    try:
        return agent_library.set_agent_reminder(kind, agent_id, req.remind_every_turn, req.tool_reminder,
                                                req.require_tool_call)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/api/models")
def api_models():
    return model_catalog.list_models()
