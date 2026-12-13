"""Topic plans for the Research Squad: Topic Explorer's TOPIC PLAN loaded, sliced and shown, all in code.

Topic Explorer plans and never searches; the squad that searches receives its plan here. A squad opts in
with ``topic_plan_calls`` on one pipeline node: that member (the Research Squad's discovery-agent) gets
the plan, and the value is how many exact calls one of its tasks can run. The plan comes from, in turn:

1. the Manager's handoff, when the squad before (Topic Explorer) handed over a plan;
2. ``parameters["topic_plan_run"]``, the run the Orchestrator Manager's picker chose;
3. a Topic Explorer run id (``tr_…``) in the request;
4. a TOPIC PLAN text pasted in the request.

A plan is read back from the run's archived result (``last_work``), not from its tool results, which
live only in memory. ``build_topic_plan.parse`` reads the text build() wrote, so no model writes a call
or a URL here either.

The Lead sees the plan's size, the member's call budget and which subtopics were already searched, and
decides how to split the plan: it names subtopic ids in the member's task and the member gets exactly
those subtopics' calls and suggested URLs (a task naming none gets the whole plan when it fits the
budget, otherwise the next subtopics not yet searched that fit).
"""
from __future__ import annotations

import json
import re
from typing import Any, Iterable

from novous_steps import interface_novous_steps as novous_steps
from orchestration_engine.artifacts.interface_artifacts import artifact_manager
from orchestration_engine.telemetry.interface_telemetry import telemetry_suite

TOPIC_SQUAD = "topic-explorer"
PLAN_STEP = "build-topic-plan"
PARAMETER = "topic_plan_run"      # the run id the Orchestrator Manager's picker sends
NODE_KEY = "topic_plan_calls"     # pipeline node key: this member gets the plan; its call budget per task
RUN_ID = re.compile(r"\btr_[0-9a-f]{32}\b")
SUBTOPIC_ID = re.compile(r"\bS\d+\.\d+\b")
# The tools that run a plan's calls, with the argument holding the searched words and the one naming where.
SEARCH_TOOLS = {"internet_Search_URL_finder": ("search_term", "search"),
                "factual_lookup": ("query", "source"),
                "search_knowledge_branch": ("query", "knowledge_branch_id")}
MAX_LISTED = 50
HANDOFF_SOURCE = "the Manager's handoff"  # how a plan the previous squad handed over is named


# --- Finding and loading a plan ----------------------------------------------------------------------

def find_run_id(text: Any) -> str:
    found = RUN_ID.search(str(text or ""))
    return found.group(0) if found else ""


def load_from_run(run_id: str) -> tuple[dict[str, Any] | None, str]:
    """The TOPIC PLAN a successful Topic Explorer run built, from the run archive: (plan, '') or
    (None, why not)."""
    result = telemetry_suite.read_result(run_id)
    if not isinstance(result, dict):
        return None, f"Run {run_id} is not in the run archive."
    squad = str(result.get("squad_id") or (telemetry_suite.run_info(run_id) or {}).get("squad_id") or "")
    if squad != TOPIC_SQUAD:
        return None, f"Run {run_id} is {f'a {squad}' if squad else 'not a squad'} run, not a Topic Explorer run."
    if result.get("status") != "success":
        return None, f"Topic Explorer run {run_id} did not succeed (status {result.get('status') or 'unknown'}), so it has no plan."
    payload = result.get("result_payload") if isinstance(result.get("result_payload"), dict) else {}
    work = payload.get("last_work") if isinstance(payload.get("last_work"), dict) else {}
    if work.get("agent") != PLAN_STEP:
        return None, f"Topic Explorer run {run_id} did not end with a built topic plan."
    plan = novous_steps.parse_topic_plan(work.get("text"))
    if plan is None:
        return None, f"The topic plan of run {run_id} could not be read."
    plan["run_id"] = run_id
    return plan, ""


def resolve(user_query: str, parameters: dict[str, Any] | None,
            manager: dict[str, Any] | None) -> tuple[dict[str, Any] | None, str, str]:
    """The plan this run should use: (plan, where it came from, '') or (None, where, why not); (None, '', '')
    when nothing pointed to a plan."""
    manager, parameters = manager or {}, parameters or {}
    handoff = str(manager.get("input_artifact_id") or "")
    if handoff:
        try:
            text = artifact_manager.text(handoff) or ""
        except Exception:
            text = ""
        plan = novous_steps.parse_topic_plan(text)
        if plan is not None:
            return plan, f"{HANDOFF_SOURCE} from {manager.get('input_from') or 'the previous squad'}", ""
    run_id = str(parameters.get(PARAMETER) or "").strip() or find_run_id(user_query)
    if run_id:
        plan, message = load_from_run(run_id)
        return plan, f"Topic Explorer run {run_id}", message
    plan = novous_steps.parse_topic_plan(user_query)
    if plan is not None:
        return plan, "the TOPIC PLAN text in the request", ""
    return None, "", ""


def list_plans() -> list[dict[str, Any]]:
    """Successful Topic Explorer runs whose plan can be read, newest first, for the Manager's picker."""
    found = []
    for run in telemetry_suite.list_runs():
        if run.get("squad_id") != TOPIC_SQUAD or run.get("status") != "success":
            continue
        plan, _ = load_from_run(str(run.get("run_id") or ""))
        if plan is None:
            continue
        found.append({"run_id": run["run_id"], "topic": plan["topic"], "query": str(run.get("query") or ""),
                      "subtopics": len(plan["subtopics"]), "calls": calls_total(plan),
                      "urls": len(plan["urls"]) + (1 if plan.get("background") else 0),
                      "finished_at": str(run.get("finished_at") or run.get("updated_at") or "")})
        if len(found) >= MAX_LISTED:
            break
    return found


# --- Coverage: which calls were already run ----------------------------------------------------------

def _norm(text: Any) -> str:
    return " ".join(str(text or "").lower().split())


def _search_of(tool: str, args: dict[str, Any]) -> dict[str, str] | None:
    keys = SEARCH_TOOLS.get(tool)
    if keys is None or not isinstance(args, dict) or not args.get(keys[0]):
        return None
    return {"tool": tool, "term": _norm(args[keys[0]]), "where": _norm(args.get(keys[1]))}


def _completed(tool: str, content: Any) -> bool:
    """The search finished (with results or none): an error, a timeout or an exhausted search budget
    leaves the call to be run again."""
    try:
        data = json.loads(content) if isinstance(content, str) else content
    except (TypeError, ValueError):
        return False
    if not isinstance(data, dict):
        return False
    if tool == "internet_Search_URL_finder":
        primary = data.get("primary_search") if isinstance(data.get("primary_search"), dict) else {}
        return primary.get("status") in ("results", "no_results") and not primary.get("budget_exhausted")
    return not data.get("error")


def searches(results: Iterable[Any], agent: str, completed: bool = True) -> list[dict[str, str]]:
    """The completed searches ``agent`` ran among tool results (novous_steps.ToolResult): [{tool, term, where}];
    every search it tried with ``completed=False``."""
    found = []
    for item in results:
        if getattr(item, "agent", "") not in ("", agent):
            continue
        try:
            args = json.loads(getattr(item, "args", "") or "{}")
        except (TypeError, ValueError):
            continue
        search = _search_of(getattr(item, "tool", ""), args)
        if search is not None and (not completed or _completed(search["tool"], getattr(item, "content", ""))):
            found.append(search)
    return found


def _matches(call: dict[str, Any], search: dict[str, str]) -> bool:
    """A recorded search ran this planned call: the same tool and words, and the same place when the
    search named one (an omitted search mode or source still counts)."""
    planned = _search_of(call.get("tool", ""), call.get("args") or {})
    return (planned is not None and planned["tool"] == search["tool"] and planned["term"] == search["term"]
            and (not search["where"] or not planned["where"] or planned["where"] == search["where"]))


def coverage(plan: dict[str, Any], done: dict[str, list[dict[str, str]]]) -> dict[str, dict[str, Any]]:
    """For each subtopic, which of its calls already ran, from each task's searches ({task id: searches}):
    {subtopic id: {"done": [task id or '' per call], "tasks": [task ids]}}."""
    cover = {}
    for sub in plan["subtopics"]:
        marks = []
        for call in sub["calls"]:
            marks.append(next((task_id for task_id, found in done.items()
                               if any(_matches(call, search) for search in found)), ""))
        cover[sub["id"]] = {"done": marks, "tasks": list(dict.fromkeys(mark for mark in marks if mark))}
    return cover


def calls_total(plan: dict[str, Any]) -> int:
    return sum(len(sub["calls"]) for sub in plan["subtopics"])


def _open_calls(sub: dict[str, Any], cover: dict[str, dict[str, Any]]) -> int:
    marks = (cover.get(sub["id"]) or {}).get("done") or [""] * len(sub["calls"])
    return sum(1 for mark in marks if not mark)


def unrun_calls(plan: dict[str, Any], picked: list[str], cover: dict[str, dict[str, Any]],
                tried: list[dict[str, str]]) -> list[str]:
    """The calls of ``picked`` subtopics that neither ran before nor were tried now: their call text."""
    missing = []
    for sub in plan["subtopics"]:
        if sub["id"] not in picked:
            continue
        marks = (cover.get(sub["id"]) or {}).get("done") or [""] * len(sub["calls"])
        missing += [call["text"] for call, mark in zip(sub["calls"], marks)
                    if not mark and not any(_matches(call, search) for search in tried)]
    return missing


# --- Choosing a task's subtopics -------------------------------------------------------------------

def task_ids(text: Any, plan: dict[str, Any]) -> list[str]:
    """The plan's subtopic ids the Lead named in a task, in plan order."""
    named = set(SUBTOPIC_ID.findall(str(text or "").upper()))
    return [sub["id"] for sub in plan["subtopics"] if sub["id"] in named]


def pick(plan: dict[str, Any], named: list[str], cover: dict[str, dict[str, Any]],
         budget: int) -> tuple[list[str], str]:
    """The subtopics one task gets and why: the ones the Lead named (the Lead decides, even past the
    budget); else the whole plan when its open calls fit the budget; else the next subtopics with open
    calls that fit (always at least one)."""
    if named:
        return named, "named in your task"
    waiting = [sub for sub in plan["subtopics"] if _open_calls(sub, cover)]
    if not waiting:
        return [], "every subtopic was already searched"
    if sum(_open_calls(sub, cover) for sub in waiting) <= budget:
        whole = len(waiting) == len(plan["subtopics"])
        return [sub["id"] for sub in waiting], "the whole plan" if whole else "every subtopic not yet searched"
    chosen, used = [], 0
    for sub in waiting:
        calls = _open_calls(sub, cover)
        if chosen and used + calls > budget:
            break
        chosen.append(sub["id"])
        used += calls
    return chosen, f"the next subtopics not yet searched that fit {budget} calls"


# --- What the Lead and the member are shown ------------------------------------------------------

def _context_lines(plan: dict[str, Any]) -> list[str]:
    lines = [f"Topic: {plan['topic']} | anchor: {plan['anchor']}"]
    if plan["readings"]:
        lines.append("Readings: " + "; ".join(f"{r['id']} {r['text']}" for r in plan["readings"]))
    extras = ([f"Key terms: {'; '.join(plan['terms'])}"] if plan["terms"] else []) + \
             ([f"Exclude (meanings to leave out): {'; '.join(plan['exclude'])}"] if plan["exclude"] else []) + \
             ([f"Never use: {', '.join(plan['never_use'])}"] if plan["never_use"] else [])
    if extras:
        lines.append(" | ".join(extras))
    return lines


def _sub_title(sub: dict[str, Any]) -> str:
    where = f" ({sub['reading']}: {sub['title']})" if sub.get("reading") else ""
    category = f" [{sub['category']}]" if sub.get("category") else ""
    return f"{sub['id']}{category} \"{sub['phrase']}\"{where}"


def lead_section(plan: dict[str, Any], cover: dict[str, dict[str, Any]], budget: int, member: str,
                 source: str, calls: tuple[int, int] | None = None) -> str:
    total = calls_total(plan)
    urls = len(plan["urls"]) + (1 if plan.get("background") else 0)
    tasks = -(-total // budget) if budget else 1
    lines = [f"From {source}. Topic Explorer planned it and searched nothing; your squad searches.",
             *_context_lines(plan),
             f"Size: {len(plan['subtopics'])} subtopics, {total} exact calls, {urls} suggested URLs. One {member} task "
             f"fits about {budget} calls, so the whole plan needs about {tasks} {member} task{'s' if tasks != 1 else ''}.",
             "Subtopics (calls searched / planned):"]
    waiting = []
    for sub in plan["subtopics"]:
        marks = (cover.get(sub["id"]) or {}).get("done") or []
        done = sum(1 for mark in marks if mark)
        tasks_done = (cover.get(sub["id"]) or {}).get("tasks") or []
        state = f"searched in {', '.join(tasks_done)}" if tasks_done else "not searched"
        lines.append(f"- {_sub_title(sub)}: {done}/{len(sub['calls'])}, {state}")
        if done < len(sub["calls"]):
            waiting.append(sub["id"])
    lines.append(f"Not fully searched yet: {', '.join(waiting)}." if waiting else "Every subtopic's calls have been searched.")
    if waiting and calls is not None and calls[0] < calls[1]:
        lines.append(f"{member} has used {calls[0]} of its {calls[1]} tasks: do not finish while subtopics are not "
                     f"searched and {member} has tasks left. A blocked task is not the end: send its subtopics or the "
                     "next ones again.")
    lines.append(f"To delegate, name subtopic ids in the {member} task, for example \"Search S1.1 and S1.2 from the "
                 f"topic plan.\" Novous gives {member} exactly those subtopics' calls and suggested URLs. A task that "
                 "names none gets the whole plan when it fits, otherwise the next subtopics not yet searched that fit.")
    return "\n".join(lines)


def member_section(plan: dict[str, Any], picked: list[str], why: str, cover: dict[str, dict[str, Any]],
                   source: str) -> str:
    lines = [f"From {source}; built in code. Topic Explorer did not search or open anything in it.",
             *_context_lines(plan)]
    if plan.get("background"):
        lines.append(f"Background (Wikipedia, not opened yet): {plan['background']['url']}")
    if not picked:
        lines.append(f"No subtopic for this task: {why}. Follow your task.")
        return "\n".join(lines)
    lines.append(f"Your subtopics ({why}): {', '.join(picked)}")
    for sub in plan["subtopics"]:
        if sub["id"] not in picked:
            continue
        lines.append(_sub_title(sub))
        lines.append("  calls (run each exactly as written):")
        marks = (cover.get(sub["id"]) or {}).get("done") or [""] * len(sub["calls"])
        for call, mark in zip(sub["calls"], marks):
            lines.append(f"  - {call['text']}" + (f"   [already run in {mark}; do not repeat]" if mark else ""))
        if sub["urls"]:
            lines.append("  suggested URLs (not opened yet; read them with scrape_urls before citing):")
            lines += [f"  - {item['url']} ({item['label']})" for item in sub["urls"]]
        else:
            lines.append("  suggested URLs: none; use the calls.")
    return "\n".join(lines)
