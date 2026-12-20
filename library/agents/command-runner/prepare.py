from __future__ import annotations

from parts import PreparedOptions, options


def prepare(task, context) -> PreparedOptions:
    """List the skill's offered commands as the closed set the model may RUN. A model is needed only when
    there are 2+ commands to choose among; a single command is code's job, not an agent's."""
    commands = task.input.get("commands") or []
    names = [str(c).strip() for c in commands if str(c).strip()]
    if len(names) < 2:
        return PreparedOptions()
    return options([{"id": "1", "passages": names}], max_groups=1, cap_chars=2000)
