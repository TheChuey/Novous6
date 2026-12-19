"""squads doorway: the squads HTTP routes and the one module other components import from this component.

Four routers (server.py mounts all four):

    router          /api/squads-architect/*   squad blueprints, members, per-agent prompts and tools
    folders_router  /api/squads/*             squad folders (library/squads/<id>/squad.json), drafts, rename,
                    /api/novous-steps/*       and the code of a Novous step
    skills_router   /api/skills/*             the skills in library/skills (by section, with TOC.md) and
                    /api/skill-paths/*        the folders each squad last used
    prompt_starter_router /api/prompt-starter/* the builder's Prompt Starter: Lead templates, saved choices
                    and templates, model fill-in, agent-definition check, tool sections

Runs go through /api/orchestration/run/start. Agents run skills with the run_skill tool, never through HTTP.

Public API for other components (orchestration reads squad folders through these):
    squad_architect, squad_manager, DEFINITION_FILE,
    normalize_pipeline(pipeline), derive_linear_pipeline(members), validate_pipeline(...)
"""

from pathlib import Path

import yaml
from fastapi import APIRouter, HTTPException

from core_engine.interface_core_engine import agent_management
from orchestration.interface_orchestration import SkillsHost, skills_host, squad_registry
from squads import logic_prompt_starter as starter
from squads.logic_squad_folders import (
    DEFINITION_FILE,
    derive_linear_pipeline,
    normalize_pipeline,
    squad_manager,
    validate_pipeline,
)
from squads.logic_squads import squad_architect
from squads.schemas_squads import (
    AgentPromptRequest,
    BlueprintValidation,
    MemberCreateRequest,
    SquadBlueprint,
    SquadDraftSave,
    SquadFolderSave,
    SquadRenameRequest,
    SquadRequest,
    StarterChoiceRequest,
    StarterGenerateRequest,
    StarterTemplateRequest,
    StarterTextRequest,
    ToolAssignmentRequest,
)

__all__ = ["DEFINITION_FILE", "derive_linear_pipeline", "folders_router", "normalize_pipeline",
           "prompt_starter_router", "router", "skills_router", "squad_architect", "squad_manager",
           "validate_pipeline"]

router = APIRouter(prefix="/api/squads-architect", tags=["Squads"])
folders_router = APIRouter(tags=["Squad folders"])
skills_router = APIRouter(tags=["Skills"])
prompt_starter_router = APIRouter(prefix="/api/prompt-starter", tags=["Prompt Starter"])


def _invoke(func, *args):
    try:
        return func(*args)
    except HTTPException:
        raise
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except FileExistsError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        # Any other failure still carries its message to the UI, instead of a bare 500 with no
        # detail (which the squad builder showed as a save that did nothing).
        raise HTTPException(status_code=500, detail=f"{type(exc).__name__}: {exc}") from exc


# === squad blueprints: /api/squads-architect =========================================================

@router.get("/overview")
def get_squads_overview():
    try:
        return squad_architect.overview()
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get("/agents/{agent_id}")
def get_squad_agent(agent_id: str):
    try:
        node = squad_architect.describe_agent(agent_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if node is None:
        raise HTTPException(status_code=404, detail="Agent not found.")
    return node


@router.put("/agents/{agent_id}/prompt")
def set_agent_prompt(agent_id: str, req: AgentPromptRequest):
    try:
        return squad_architect.set_agent_prompt(agent_id, req.prompt)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/blueprints/{squad_id}")
def get_squad_blueprint(squad_id: str):
    blueprint = squad_architect.get_blueprint(squad_id)
    if blueprint is None:
        raise HTTPException(status_code=404, detail="Squad not found.")
    return blueprint


@router.post("/blueprints/validate", response_model=BlueprintValidation)
def validate_squad_blueprint(blueprint: SquadBlueprint):
    return squad_architect.validate(blueprint)


@router.post("/blueprints")
def save_squad_blueprint(blueprint: SquadBlueprint):
    try:
        return squad_architect.save_blueprint(blueprint)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/members", status_code=201)
def create_squad_member(request: MemberCreateRequest):
    try:
        return squad_architect.create_member(
            request.kind, request.agent_id, request.name, request.description, folder=request.folder or None
        )
    except FileExistsError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/tools/attach")
def attach_agent_tool(request: ToolAssignmentRequest):
    try:
        return squad_architect.attach_tool(request.agent_id, request.tool)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/tools/detach")
def detach_agent_tool(request: ToolAssignmentRequest):
    try:
        return squad_architect.detach_tool(request.agent_id, request.tool)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# === squad folders: /api/squads, /api/novous-steps ===================================================

@folders_router.get("/api/squads")
def api_list_squads():
    return {"squads": _invoke(squad_architect.list_folders)}


@folders_router.get("/api/squads/{squad_id}")
def api_get_squad(squad_id: str):
    return _invoke(squad_architect.folder_detail, squad_id)


@folders_router.post("/api/squads/create")
def api_create_squad(req: SquadRequest):
    return _invoke(squad_architect.create_folder, req.name, req.description)


@folders_router.put("/api/squads/{squad_id}")
def api_save_squad(squad_id: str, req: SquadFolderSave):
    return _invoke(squad_architect.save_folder, squad_id, req)


@folders_router.put("/api/squads/{squad_id}/draft")
def api_save_squad_draft(squad_id: str, req: SquadDraftSave):
    """Keep the builder's unsaved work; it is restored when the squad is opened again."""
    return _invoke(squad_manager.write_draft, squad_id, req.data, req.base)


@folders_router.delete("/api/squads/{squad_id}/draft")
def api_delete_squad_draft(squad_id: str):
    return {"deleted": _invoke(squad_manager.delete_draft, squad_id)}


@folders_router.get("/api/novous-steps/{step_id}/code")
def api_novous_step_code(step_id: str):
    """The Python a Novous step runs (shown read-only in the Squad folders inspector)."""
    return _invoke(squad_architect.step_code, step_id)


@folders_router.post("/api/squads/rename")
def api_rename_squad(req: SquadRenameRequest):
    return _invoke(squad_manager.rename_squad, req.name, req.new_name)


@folders_router.post("/api/squads/delete")
def api_delete_squad(req: SquadRequest):
    return _invoke(squad_architect.delete_folder, req.name)


# === skills: /api/skills, /api/skill-paths ===========================================================

@skills_router.get("/api/skills")
def api_list_skills():
    """The sections (folders under scripts-skills/), each with its skills, and TOC.md (brought up to date)."""
    return {"sections": skills_host.catalog(), "root": "library/skills", "toc": skills_host.toc()}


@skills_router.get("/api/skills/{name}")
def api_get_skill(name: str):
    """One skill: its .md, its commands and the "# Skill" block an agent with it gets."""
    return _invoke(skills_host.detail, name)


@skills_router.get("/api/skills/{name}/code")
def api_skill_code(name: str):
    """The skill's .md, tests/cases.json and scripts, shown read-only ("View skill")."""
    return _invoke(skills_host.code, name)


@skills_router.get("/api/skill-paths/{squad_id}")
def api_skill_paths(squad_id: str):
    """The output folder and assets path the squad's last run used (the windows offer them again), with
    the assets folder's files."""
    if squad_registry.get_squad(squad_id) is None:
        raise HTTPException(status_code=404, detail=f"There is no squad '{squad_id}'.")
    last = skills_host.last_paths(SkillsHost.squad_key(squad_id))
    exists = bool(last["assets"]) and Path(last["assets"]).is_dir()
    return {"squad_id": squad_id, **last, "assets_exists": exists,
            "files": SkillsHost.asset_files(last["assets"]) if exists else []}


# === Prompt Starter: /api/prompt-starter ==============================================================

def _starter(func, *args):
    """_invoke, with a malformed YAML definition also reported as a 400."""
    try:
        return _invoke(func, *args)
    except (TypeError, yaml.YAMLError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@prompt_starter_router.get("/defaults")
def starter_defaults():
    return {
        "agent": _starter(agent_management.render_prompt_starter_definition),
        "subagent": _starter(squad_registry.default_subagent_template),
        **_starter(starter.lead_templates),  # "lead" and "lead_subagent"
    }


@prompt_starter_router.post("/parse-agent")
def starter_parse_agent(request: StarterTextRequest):
    return _starter(starter.parse_prompt_starter_agent, request.content)


@prompt_starter_router.get("/choices")
def starter_choices():
    return {"choices": _starter(starter.get_choices)}


@prompt_starter_router.post("/choices")
def starter_add_choice(request: StarterChoiceRequest):
    return {"choices": _starter(starter.add_choice, request.variable, request.value)}


@prompt_starter_router.post("/choices/delete")
def starter_delete_choice(request: StarterChoiceRequest):
    return {"choices": _starter(starter.remove_choice, request.variable, request.value)}


@prompt_starter_router.post("/generate")
def starter_generate(request: StarterGenerateRequest):
    return {"text": _starter(starter.generate_text, request.model, request.prompt)}


@prompt_starter_router.get("/templates")
def starter_templates():
    return {"templates": _starter(starter.get_templates)}


@prompt_starter_router.post("/templates")
def starter_save_template(request: StarterTemplateRequest):
    return {"templates": _starter(starter.save_template, request.name, request.body)}


@prompt_starter_router.delete("/templates/{name}")
def starter_delete_template(name: str):
    return {"templates": _starter(starter.delete_template, name)}


@prompt_starter_router.get("/tools-section")
def starter_tools_section(names: str = ""):
    """The '## Available Tools' section a save writes into an agent's prompt for these tools."""
    return {"content": _starter(starter.tools_section, [name for name in names.split(",") if name.strip()])}


@prompt_starter_router.get("/tools/{name}/instructions")
def starter_tool_instructions(name: str):
    return {"content": _starter(starter.tool_instructions, name)}
