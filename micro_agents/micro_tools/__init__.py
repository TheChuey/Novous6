"""Micro tools: deterministic Python checks that only micro agents get, one plugin module per category.

Every tool is a self-contained function shaped like any Novous tool: string arguments, a docstring
with its summary, argument choices and "Returns JSON: {...}" shape, and JSON text back. Its first
argument, ``ctx`` (schemas_micro_agents.ToolContext: the run's evidence), is given by the host and never
shown to the model. Each module sets ``CATEGORY`` and lists its tools in ``TOOLS`` as (function, auto_args),
where auto_args(item) gives the arguments Python fills when the tool runs by itself (``always_run``), or
None when it cannot.

The registry that collects them (MICRO_TOOLS, micro_tool_spec, call_micro_tool...) is in
``logic_micro_agents.py``; a new category module is added to MICRO_TOOL_MODULES there.
"""
