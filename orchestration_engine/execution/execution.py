"""ExecutionEngine: agent and squad execution. Phase 1 owns the code-built handoff record.

A handoff record says what one task really did: who ran it and for whom, its outcome, the input it was given,
the tool calls that ran, what failed, the artifacts it produced, the checks run on it and where its full output
is kept. Every field comes from facts Novous recorded (the task ledger, the tool results, the artifact store,
the check entries); nothing is taken from the model's own reply, which may claim work that never happened.
The fields follow the Universal Agent Handoff (UAH) names where they mean the same thing.

The Lead and sequential execution still live in ``orchestration/`` (see README.md, "Migration").
"""
from __future__ import annotations

import json
from typing import Any, Iterable

HANDOFF_VERSION = "2.0"
MAX_HANDOFF_CHARS = 20_000
MAX_ARGS_CHARS = 300
# Lead task statuses -> UAH statuses. BLOCKED is set when the member itself replied BLOCKED.
STATUS_MAP = {"done": "COMPLETED", "failed": "FAILED", "timed_out": "INCOMPLETE", "cancelled": "INCOMPLETE",
              "running": "INCOMPLETE"}


def _short(value: Any, limit: int) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
    return text if len(text) <= limit else text[: limit - 1] + "…"


class ExecutionEngine:
    """Builds code-generated handoff records for finished tasks (pure: no storage, no model calls)."""

    def build_handoff(self, task: dict[str, Any], *, run_id: str, receiving_agent: str = "lead",
                      blocked: bool = False, input_ref: dict[str, Any] | None = None,
                      tool_calls: Iterable[dict[str, Any]] = (), tool_failures: Iterable[dict[str, Any]] = (),
                      artifacts: Iterable[dict[str, Any]] = (), checks: Iterable[dict[str, Any]] = (),
                      skill_results: Iterable[str] = (), verified: Iterable[str] = (),
                      child_trace_id: str = "", output_artifact_id: str = "", result_artifact_id: str = "",
                      result_entry_id: str = "") -> dict[str, Any]:
        """The handoff record for one task. ``task`` is the ledger entry ({id, cycle, agent, task,
        expected_output, status, started_at, ended_at, error}); every other argument is a recorded fact.
        ``tool_calls`` are {tool, args}; ``artifacts`` are artifact metadata dicts; ``checks`` are scratchpad
        check entries ({id, author, title})."""
        status = str(task.get("status") or "")
        made = [dict(item) for item in artifacts]
        record: dict[str, Any] = {
            "handoff_version": HANDOFF_VERSION,
            "built_by": "novous",
            "run_id": run_id,
            "task_id": str(task.get("id") or ""),
            "cycle": task.get("cycle"),
            "sending_agent": str(task.get("agent") or ""),
            "receiving_agent": receiving_agent,
            "status": "BLOCKED" if blocked else STATUS_MAP.get(status, "INCOMPLETE"),
            "task_status": status,
            "objective_summary": _short(task.get("task") or "", 600),
            "expected_output": _short(task.get("expected_output") or "", 300),
            "started_at": task.get("started_at") or "",
            "ended_at": task.get("ended_at") or "",
            "error": _short(task.get("error") or "", 600),
            "input": dict(input_ref) if input_ref else None,
            "actions_performed": [{"tool": str(call.get("tool") or ""), "args": _short(call.get("args"), MAX_ARGS_CHARS)}
                                  for call in tool_calls],
            "tool_failures": [dict(item) for item in tool_failures],
            "artifacts_created": [{key: item.get(key) for key in ("artifact_id", "kind", "title", "source_url",
                                                                   "char_count")} for item in made],
            "supporting_evidence": [{"source_url": item["source_url"], "artifact_id": item.get("artifact_id")}
                                    for item in made if item.get("source_url")],
            "checks": [{"entry_id": item.get("id"), "author": item.get("author"), "title": item.get("title")}
                       for item in checks],
            "skill_results": [_short(line, 400) for line in skill_results],
            "verified": [_short(line, 300) for line in verified],
            "child_trace_id": child_trace_id or "",
            "raw_content_reference": output_artifact_id or result_artifact_id or "",
            "output_artifact_id": output_artifact_id or "",
            "result_artifact_id": result_artifact_id or "",
            "result_entry_id": result_entry_id or "",
        }
        return self._fit(record)

    @staticmethod
    def _fit(record: dict[str, Any]) -> dict[str, Any]:
        """Keep the record under MAX_HANDOFF_CHARS: tool arguments go first, then the longest lists are cut."""
        if len(json.dumps(record, ensure_ascii=False)) <= MAX_HANDOFF_CHARS:
            return record
        record["actions_performed"] = [{"tool": call["tool"]} for call in record["actions_performed"]]
        record["omitted"] = ["actions_performed.args"]
        for key in ("supporting_evidence", "artifacts_created", "actions_performed", "skill_results", "checks",
                    "verified", "tool_failures"):
            while record[key] and len(json.dumps(record, ensure_ascii=False)) > MAX_HANDOFF_CHARS:
                record[key] = record[key][: len(record[key]) // 2]
                if f"{key} (cut)" not in record["omitted"]:
                    record["omitted"].append(f"{key} (cut)")
        return record

    @staticmethod
    def handoff_title(task: dict[str, Any]) -> str:
        """The scratchpad title of a task's handoff record, e.g. 'T2 handoff (done)'."""
        return f"{task.get('id') or 'T?'} handoff ({task.get('status') or 'unknown'})"
