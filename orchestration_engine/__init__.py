"""Orchestration Engine: six independent capabilities (artifacts, execution, telemetry, context, scratchpad,
router), each in its own folder with one interface, one primary class and a README. Other code reaches them
through ``orchestration_engine.interface`` or ``orchestration_engine.<capability>.interface_<capability>``.
This package imports nothing when loaded (see ARCHITECTURE.md, "The Orchestration Engine")."""
