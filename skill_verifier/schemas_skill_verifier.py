"""skill_verifier data: the result of one test case."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass
class CaseResult:
    """One case of a skill's tests/cases.json: whether it passed, the RESULT status and line, and what differed."""

    name: str
    ok: bool
    status: str
    line: str
    problems: list[str]
    seconds: float | None = None

    def as_dict(self) -> dict[str, Any]:
        return {"name": self.name, "ok": self.ok, "status": self.status, "line": self.line,
                "problems": self.problems, "seconds": self.seconds}
