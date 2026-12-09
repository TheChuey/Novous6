"""Model-profiles data shapes: one saved profile and what a model runs with."""

from typing import Any, TypedDict


class SavedProfile(TypedDict, total=False):
    """One entry of modelProfiles/data/model_profiles.json, keyed by model name."""

    num_ctx: int
    reply_reserve: int
    max_tools: int | None


class EffectiveProfile(TypedDict):
    """What ``model_profiles.effective(model)`` returns: saved over suggested, clamped to the model."""

    model: str
    num_ctx: int
    reply_reserve: int
    max_tools: int | None
    source: str                      # "saved" or "suggested"
    suggested: dict[str, Any]
    native_context: int | None
    size_b: float | None
    parameter_size: str | None
    capabilities: list[str]
    available: bool
