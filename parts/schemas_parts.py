"""Schemas for a Novus7 agent *part*: the fields its ``agent.yaml`` declares, and the typed
result ``run_part`` returns.

A part is one agent built from the frame in ``Novus7/02_agent_parts_v2_what_builds_an_agent.md``:
one objective, code that prepares a closed set of options, a model that picks from them with a fixed
line, a code check that accepts the line or names the problem, and code that assembles the deliverable.
A definition without ``options`` and ``exit`` is not a part (see ``logic_parts.load_part``).
"""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

# The closed set of statuses a part run can end with (Novus7 v1 rules: a named exit is a gap, not a crash).
PartStatus = Literal["success", "nothing_found", "error"]


class Contract(BaseModel):
    """What one step consumes or produces, so code can refuse a mismatched handoff rather than let a
    model paper over it. ``kind`` is a short tag (``url``, ``pdf_url``, ``passage``, ``query``,
    ``document_id``, ``file_path``, ``text``, ``passages``, ``note``, ``label``, ``section``)."""

    kind: str = Field(..., min_length=1, max_length=40)
    description: str = Field(default="", max_length=300)

    def satisfies(self, needed: "Contract") -> bool:
        """True when a producer of this contract can feed a consumer that needs ``needed``."""
        return self.kind == needed.kind or needed.kind in ("", "any")


class ReliabilityBar(BaseModel):
    """What a part must clear in Agent Diagnostics before a squad may use it."""

    repeats: int = Field(default=5, ge=1, le=20, description="How many times each case is run")
    pass_rate: float = Field(default=1.0, ge=0.0, le=1.0, description="Share of repeats that must pass")
    require_expected_status: bool = Field(
        default=True, description="A case with no expected status stays unassessed and does not count"
    )


class Limits(BaseModel):
    """The balanced limits from the v2 table: small and bounded, one cheap retry."""

    model: str = Field(default="", max_length=120, description="Ollama model; the default when empty")
    max_tool_rounds: int = Field(default=4, ge=0, le=12)
    retries: int = Field(default=1, ge=0, le=3, description="Cheap retries on a correctable check failure")
    timeout_s: int = Field(default=300, ge=1, le=7200)


class PartDefinition(BaseModel):
    """A parsed ``library/agents/<id>/agent.yaml``. The code modules (``prepare``/``assemble``/``check``)
    are named here and imported by ``load_part``; they are not stored on this model."""

    id: str = Field(..., min_length=1, max_length=64)
    name: str = Field(default="", max_length=120)
    description: str = Field(default="", max_length=500)
    version: int = Field(default=1, ge=1)
    kind: str = Field(default="agent", max_length=40)
    objective: str = Field(..., min_length=1, description="The one-verb job, shown to the model as its prompt")
    input_contract: Contract
    output_contract: Contract
    options: str = Field(..., min_length=1, max_length=2000, description="The closed set the model picks from")
    output_line: str = Field(..., min_length=1, max_length=400, description="The fixed PICK/SKIP line format")
    exit: str = Field(..., min_length=1, max_length=400, description="What the model writes when nothing fits")
    tools: list[str] = Field(default_factory=list, max_length=8, description="Read-only tools, locked to the input")
    skills: list[str] = Field(default_factory=list, max_length=4)
    limits: Limits = Field(default_factory=Limits)
    reliability_bar: ReliabilityBar = Field(default_factory=ReliabilityBar)
    prepare: str = Field(default="prepare:prepare", description="<module>:<func>, module relative to the part folder")
    assemble: str = Field(default="assemble:assemble", description="<module>:<func>")
    check: Optional[str] = Field(default=None, description="<module>:<func> for extra checks; check_choices runs always")

    @property
    def model(self) -> str:
        return self.limits.model


class PartResultModel(BaseModel):
    """The serialisable shape of a part run's outcome (the runtime object is ``logic_parts.PartResult``)."""

    part_id: str
    status: PartStatus
    deliverable: Any = None
    accepted: list[dict[str, Any]] = Field(default_factory=list)
    skipped: list[dict[str, Any]] = Field(default_factory=list)
    problems: list[str] = Field(default_factory=list)
    raw: str = ""
    retries_used: int = 0
