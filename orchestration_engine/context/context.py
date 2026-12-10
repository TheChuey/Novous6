"""ContextManager (skeleton, Phase 2)."""


class ContextManager:
    """Context accounting and preparation: which segments an agent's prompt holds (system and role, tools,
    task and handoff, scratchpad and evidence, reply reserve) and how many tokens each takes.

    Skeleton: nothing is implemented yet. Phase 2 brings in the accounting that exists today
    (``core_engine/logic_context_window.py`` and the Lead's context entries); segment budgets and capping come
    only when a real run needs them. See README.md."""
