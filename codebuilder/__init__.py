"""CodeBuilder component: the engine that runs Python in an isolated process for squads.

    interface_codebuilder.py   doorway: the public API (no HTTP routes; Novous6 has no Code Builder page)
    logic_codebuilder.py       engine: isolated child-process runs, deadlines, output cap, stuck handling
    schemas_codebuilder.py     contracts (pydantic models)

Other components import ``codebuilder.interface_codebuilder`` and nothing else.
"""
