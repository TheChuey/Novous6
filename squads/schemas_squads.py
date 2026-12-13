"""Squads data contracts.

- Squad blueprints: a lead, ordered sub-agent members and their tool assignments (/api/squads-architect).
- Squad folders: ``library/squads/<id>/squad.json``, its members and pipeline, drafts and rename (/api/squads).
"""

from typing import Any, Dict, List, Literal, Optional, Union

from pydantic import BaseModel, Field

# === squad blueprints ================================================================================

# 'lead' is accepted so the registry can explain that Lead squads live in squad folders.
SquadPattern = Literal["sequential", "fanout", "router", "lead"]
MemberKind = Literal["agent", "subagent"]


class SquadMember(BaseModel):
    agent_id: str = Field(..., min_length=1, max_length=80)
    tools: Optional[List[str]] = Field(
        default=None, max_length=40, description="Tools to assign; None keeps the agent's current tools"
    )


class SquadBlueprint(BaseModel):
    squad_id: Optional[str] = Field(default=None, description="Existing squad to update; None creates one")
    name: str = Field(..., min_length=1, max_length=80)
    description: str = Field(default="", max_length=500)
    pattern: SquadPattern = Field(
        default="sequential",
        description="Execution is sequential; fanout and router are accepted as legacy aliases.",
    )
    lead: Optional[SquadMember] = Field(
        default=None,
        description="Primary synthesis agent; None skips synthesis and uses the last member's output directly.",
    )
    members: List[SquadMember] = Field(default_factory=list, max_length=20)
    lead_delegates: bool = Field(
        default=False,
        description="Deprecated; dynamic delegation is disabled during squad runs.",
    )


class BlueprintValidation(BaseModel):
    ok: bool
    errors: List[str] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)


class MemberCreateRequest(BaseModel):
    kind: MemberKind
    agent_id: str = Field(..., min_length=1, max_length=64)
    name: str = Field(..., min_length=1, max_length=100)
    description: str = Field(default="", max_length=500)
    folder: str = Field("", max_length=200, description="library/ subfolder, e.g. squads/planning (default uncategorized)")


class ToolAssignmentRequest(BaseModel):
    agent_id: str = Field(..., min_length=1, max_length=80)
    tool: str = Field(..., min_length=1, max_length=80)


class AgentPromptRequest(BaseModel):
    prompt: str = Field(..., max_length=100000)


# === squad folders ===================================================================================

class SquadRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=64)
    description: str = ""


class SquadRenameRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=64)
    new_name: str = Field(..., min_length=1, max_length=64)


class FolderAgentDraft(BaseModel):
    """One agent in a squad-folder save: the lead (Markdown) or a sub-agent member (YAML)."""

    agent_id: str = Field(..., min_length=1, max_length=64)
    name: str = Field(..., min_length=1, max_length=100)
    description: str = Field(default="", max_length=500, description="One-line role")
    model: str = Field(default="", max_length=100, description="Empty keeps the current model (new agents get the default)")
    tools: List[str] = Field(default_factory=list, max_length=40)
    prompt: Optional[str] = Field(
        default=None, max_length=100_000,
        description="Prompt body; None keeps an existing agent's prompt and is not allowed for a new agent",
    )
    # Tool-use settings for a sub-agent (None keeps what its file has): the reminder appended to its
    # message every turn, and require_tool_call (a reply without a tool call gets a correction, then a
    # fresh retry, then the task fails).
    remind_every_turn: Optional[bool] = None
    tool_reminder: Optional[str] = Field(default=None, max_length=2000)
    require_tool_call: Optional[bool] = None
    # Skills a sub-agent runs with run_skill (their names, library/skills/<name>.md); None keeps
    # what its file has, [] removes them all.
    skills: Optional[List[str]] = Field(default=None, max_length=10)
    # Skill commands the sub-agent must run before its reply counts in a squad run ("name" or
    # "<skill>:name"); None keeps what its file has, [] removes them.
    required_commands: Optional[List[str]] = Field(default=None, max_length=10)
    renamed_from: Optional[str] = Field(
        default=None, max_length=64,
        description="The saved id this agent had: its file in this squad's folder is renamed to agent_id "
                    "(every other setting in it is kept) and the old file moves to library/.trash",
    )


class PipelineNodeDraft(BaseModel):
    agent: str = Field(..., min_length=1, max_length=64)
    max_calls: Optional[int] = Field(default=None, ge=1, le=20)
    timeout_s: Optional[int] = Field(default=None, ge=10, le=3600)
    search_retry_micro: Optional[str] = Field(default=None, min_length=1, max_length=64)
    # This member receives Topic Explorer's TOPIC PLAN; the value is how many exact calls one of its tasks runs.
    topic_plan_calls: Optional[int] = Field(default=None, ge=1, le=40)
    # The Research Squad's flow (the research flow in orchestration/logic_topic_plan.py): this member's research role, and on
    # the PDF Reader's node how many PDFs of one subtopic it reads.
    research_role: Optional[Literal["web", "pdf", "notes"]] = None
    max_pdfs_per_subtopic: Optional[int] = Field(default=None, ge=3, le=5)


class PipelineDraft(BaseModel):
    nodes: List[PipelineNodeDraft] = Field(default_factory=list, max_length=20)
    edges: List[List[str]] = Field(default_factory=list, max_length=80)
    limits: Dict[str, int] = Field(default_factory=dict)
    layout: Dict[str, Dict[str, float]] = Field(default_factory=dict)
    # Micro agents attached in the diagram: {sub-agent id: [micro id, ...]} and {lead id: [[id, id], ...]}.
    micro: Dict[str, List[Union[str, List[str]]]] = Field(default_factory=dict)
    # The Lead's micro agent that writes the Research Squad's report, one subtopic at a time.
    report_micro: Optional[str] = Field(default=None, min_length=1, max_length=64)


class SquadFolderSave(BaseModel):
    """The whole squad-builder draft, saved in one call to ``PUT /api/squads/{squad_id}``."""

    name: str = Field(..., min_length=1, max_length=80)
    description: str = Field(default="", max_length=500)
    objective: str = Field(default="", max_length=2000)
    lead: FolderAgentDraft
    members: List[FolderAgentDraft] = Field(default_factory=list, max_length=20)
    knowledge_branch: str = Field(
        default="", max_length=64, pattern=r"^[A-Za-z0-9_-]*$",
        description="The knowledge branch the squad's members search when they name none ('' = the selected branch)",
    )
    pipeline: Optional[PipelineDraft] = Field(
        default=None, description="None derives a linear pipeline from the members' order"
    )


class SquadDraftSave(BaseModel):
    """The builder's unsaved work for a squad, kept so an unfinished squad can be continued later."""

    data: Dict[str, Any]
    base: str = Field(default="", max_length=64, description="The squad.json version the draft started from")


# === Prompt Starter (the builder's agent-definition helper) ==========================================

class StarterTextRequest(BaseModel):
    content: str


class StarterChoiceRequest(BaseModel):
    variable: str
    value: str


class StarterTemplateRequest(BaseModel):
    name: str
    body: str


class StarterGenerateRequest(BaseModel):
    model: str
    prompt: str
