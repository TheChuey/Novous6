"""Execution capability: the doorway.

Public API (``__all__``): ``execution_engine`` (the one ``ExecutionEngine``), ``ExecutionEngine`` and
``HANDOFF_VERSION``. No routes: handoff records are posted to the squad scratchpad as kind ``handoff`` by
the code that runs the task (orchestration), and read from there.
"""
from __future__ import annotations

from orchestration_engine.execution.execution import HANDOFF_VERSION, ExecutionEngine

execution_engine = ExecutionEngine()

__all__ = ["execution_engine", "ExecutionEngine", "HANDOFF_VERSION"]
