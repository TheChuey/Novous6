"""Requests for standalone agent diagnostics."""

from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator


class Fixture(BaseModel):
    tool: str = Field(min_length=1, max_length=100)
    args: dict[str, Any] = Field(default_factory=dict)
    result: str = Field(max_length=100_000)


class Evidence(BaseModel):
    tool: str = Field(min_length=1, max_length=100)
    content: str = Field(max_length=100_000)
    args: str = ""
    agent: str = ""
    scope: Literal["turn", "run"] = "turn"


class DiagnosticSelection(BaseModel):
    kind: Literal["subagent", "micro"]
    agent_id: str = Field(min_length=1, max_length=100)
    squad_id: str = Field(default="", max_length=64)
    definition_source: Literal["saved", "draft"] = "saved"
    draft: dict[str, Any] | None = None
    model: str = Field(default="", max_length=100)


class DiagnosticCase(DiagnosticSelection):
    name: str = Field(default="Untitled case", min_length=1, max_length=120)
    objective: str = Field(default="", max_length=20_000)
    task: str = Field(min_length=1, max_length=20_000)
    expected_output: str = Field(default="", max_length=20_000)
    previous: str = Field(default="", max_length=20_000)
    context: str = Field(default="", max_length=50_000)
    work: str = Field(default="", max_length=20_000)
    fixtures: list[Fixture] = Field(default_factory=list, max_length=100)
    evidence: list[Evidence] = Field(default_factory=list, max_length=100)
    expected_status: str = Field(default="", max_length=30)
    output_contains: str = Field(default="", max_length=2000)
    mode: Literal["simulated", "live"] = "simulated"
    allow_live: bool = False
    timeout_s: int = Field(default=120, ge=10, le=1800)
    repeats: int = Field(default=1, ge=1, le=20)


class SuggestedCase(BaseModel):
    scenario: Literal["normal", "missing_input", "tool_error", "misleading_evidence"]
    task: str = Field(min_length=1, max_length=4000)
    work: str = Field(max_length=8000)
    expected_output: str = Field(min_length=1, max_length=4000)
    expected_tools: list[str] = Field(max_length=10)
    setup: str = Field(max_length=4000)


class AgentContract(BaseModel):
    input_contract: str = Field(min_length=1, max_length=4000)
    output_contract: str = Field(min_length=1, max_length=4000)
    one_job_review: str = Field(min_length=1, max_length=4000)


class SuggestedCases(BaseModel):
    cases: list[SuggestedCase] = Field(min_length=4, max_length=4)

    @model_validator(mode="after")
    def distinct_scenarios(self):
        if len({case.scenario for case in self.cases}) != 4:
            raise ValueError("Suggestions must include each scenario exactly once.")
        return self


class SuggestionRefinement(BaseModel):
    selection: DiagnosticSelection
    contract: AgentContract


class ModelCheck(BaseModel):
    model: str = Field(min_length=1, max_length=100)
    timeout_s: int = Field(default=90, ge=10, le=180)
