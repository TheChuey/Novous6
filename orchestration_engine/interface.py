"""Orchestration Engine: the public integration points.

Each capability has its own doorway, ``orchestration_engine/<capability>/interface_<capability>.py``; this
file only gathers them for the server. It imports capability interfaces and nothing else.

Public API (``__all__``):
    artifacts, execution, telemetry          the Phase 1 capability interfaces (modules)
    context, scratchpad, router              the skeleton capability interfaces (Phases 2-4; export nothing yet)
    routers                                  the capability routers the server includes
    inspector_static_dir                     the Run Inspector's static files (served at /run-inspector/static)

Adding a capability: a new folder with its interface, primary class and README, then one import line here.
"""
from orchestration_engine.artifacts import interface_artifacts as artifacts
from orchestration_engine.context import interface_context as context
from orchestration_engine.execution import interface_execution as execution
from orchestration_engine.router import interface_router as router
from orchestration_engine.scratchpad import interface_scratchpad as scratchpad
from orchestration_engine.telemetry import interface_telemetry as telemetry

routers = (artifacts.router, telemetry.router)
inspector_static_dir = telemetry.INSPECTOR_DIR

__all__ = ["artifacts", "execution", "telemetry", "context", "scratchpad", "router", "routers",
           "inspector_static_dir"]
