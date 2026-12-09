"""modelProfiles doorway: GET /api/model-profiles and the one module other components import
(``model_profiles``: per-model context window, reply reserve and tool cap)."""

from fastapi import APIRouter
from modelProfiles.logic_modelProfiles import model_profiles

__all__ = ["model_profiles", "router"]

router = APIRouter()


@router.get("/api/model-profiles")
def api_list_model_profiles():
    return model_profiles.list_models()


