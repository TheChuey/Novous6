"""Schemas for a Novus7 agent *part*: the fields its ``agent.yaml`` declares, and the typed
result ``run_part`` returns.

A part is one agent built from the frame in ``Novus7/02_agent_parts_v2_what_builds_an_agent.md``:
one objective, code that prepares a closed set of options, a model that picks from them with a fixed
line, a code check that accepts the line or names the problem, and code that assembles the deliverable.
A definition without ``options`` and ``exit`` is not a part (see ``logic_parts.load_part``).
"""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, field_validator

# The closed set of statuses a part run can end with (Novus7 v1 rules: a named exit is a gap, not a crash).
PartStatus = Literal["success", "nothing_found", "error"]

# The output modes run_part supports. Each has one fixed line, a named exit, and a code check.
PartMode = Literal["pick", "label", "list", "write", "command"]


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


class Tolerance(BaseModel):
    """The *layout* layer's tunable knobs (Novus7: strict on evidence, loose on layout).

    These widen how a model's reply may be *phrased* so a correct-but-oddly-formatted answer is accepted
    instead of falsely rejected. Each knob is bounded in code so loosening layout can never switch off the
    evidence layer (which stops the model inventing a quote, URL, number, label or fact). See ``parts.modes``.
    """

    case_insensitive: bool = Field(default=True, description="Match labels/anchors ignoring case")
    normalize_whitespace: bool = Field(default=True, description="Collapse runs of whitespace before matching")
    strip_line_prefixes: bool = Field(
        default=True, description="Drop PICK/LABEL/RUN, bullets, numbering and quotes before parsing a line"
    )
    label_aliases: dict[str, list[str]] = Field(
        default_factory=dict, description="Map a canonical label to accepted synonyms, e.g. {KEEP: [relevant, yes]}"
    )
    fuzzy_quote: float = Field(
        default=0.0, ge=0.0, le=0.15,
        description="Allowed share of a quote that may differ from the evidence after normalising (hard cap 0.15)",
    )

    @field_validator("fuzzy_quote")
    @classmethod
    def _cap_fuzzy(cls, value: float) -> float:
        # Belt and braces: the evidence layer must survive any config, so this can never exceed the cap.
        return max(0.0, min(0.15, float(value)))


class PartDefinition(BaseModel):
    """A parsed ``library/agents/<id>/agent.yaml``. The code modules (``prepare``/``assemble``/``check``)
    are named here and imported by ``load_part``; they are not stored on this model."""

    id: str = Field(..., min_length=1, max_length=64)
    name: str = Field(default="", max_length=120)
    description: str = Field(default="", max_length=500)
    version: int = Field(default=1, ge=1)
    kind: str = Field(default="agent", max_length=40)
    objective: str = Field(..., min_length=1, description="The one-verb job, shown to the model as its prompt")
    mode: PartMode = Field(default="pick", description="Which fixed-line mode run_part drives this part in")
    input_contract: Contract
    output_contract: Contract
    options: str = Field(..., min_length=1, max_length=2000, description="The closed set the model picks from")
    output_line: str = Field(..., min_length=1, max_length=400, description="The fixed PICK/SKIP line format")
    exit: str = Field(..., min_length=1, max_length=400, description="What the model writes when nothing fits")
    # Mode-specific fields (unused by ``pick``):
    labels: list[str] = Field(default_factory=list, max_length=12, description="label mode: the allowed label set")
    min_items: int = Field(default=1, ge=0, le=50, description="list mode: fewest lines the model must give")
    max_items: int = Field(default=10, ge=1, le=50, description="list mode: most lines the model may give")
    anchor: str = Field(default="", max_length=120, description="list mode: a term every line must keep (optional)")
    tools: list[str] = Field(default_factory=list, max_length=8, description="Read-only tools, locked to the input")
    skills: list[str] = Field(default_factory=list, max_length=4)
    limits: Limits = Field(default_factory=Limits)
    tolerance: Tolerance = Field(default_factory=Tolerance)
    reliability_bar: ReliabilityBar = Field(default_factory=ReliabilityBar)
    prepare: str = Field(default="prepare:prepare", description="<module>:<func>, module relative to the part folder")
    assemble: str = Field(default="assemble:assemble", description="<module>:<func>; mode default used when the file is absent")
    check: Optional[str] = Field(default=None, description="<module>:<func> for extra checks; the mode check runs always")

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
