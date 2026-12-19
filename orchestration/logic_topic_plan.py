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

The module has two parts:

- **Finding and loading a plan**, and the flow of a squad that has ``topic_plan_calls`` but no research roles
  (below).
- **The research flow** (the last section), for a squad whose nodes also have ``research_role``: the Research
  Squad since its redesign (app_documentation/RESEARCH_SQUAD_REDESIGN_PLAN.md). Novous runs each subtopic's
  calls itself, one subtopic per task; see that section's comment.

In the flow without research roles, the Lead sees the plan's size, the member's call budget and which subtopics were already searched, and
decides how to split the plan: it names subtopic ids in the member's task and the member gets exactly
those subtopics' calls and suggested URLs (a task naming none gets the whole plan when it fits the
budget, otherwise the next subtopics not yet searched that fit).
"""
from __future__ import annotations

import json
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable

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


# ======================================================================================================
# The research flow: squads with research_role nodes (the Research Squad)
# ======================================================================================================
# The Research Squad's flow, in code (app_documentation/RESEARCH_SQUAD_REDESIGN_PLAN.md).
#
# A Lead squad opts in with ``research_role`` on its pipeline nodes: "web" for the Web Researcher (the node that
# also has topic_plan_calls and so receives Topic Explorer's plan), "pdf" for the PDF Reader and "notes" for the
# Evidence Summarizer. It can add ``max_pdfs_per_subtopic`` (3 to 5) on the PDF node and ``report_micro`` (the
# Lead's Report Writer) on the pipeline. Each task covers one subtopic. Novous then:
#
# 1. runs the subtopic's exact calls before the Web Researcher's first turn (run_calls), adding one general
#    search when every call comes back empty, and records a task brief that the member's check tool reads
#    (brief; tools/research_checks.py);
# 2. sorts the links found into web links and PDF links, and caps each subtopic's PDFs (pdf_queue);
# 3. builds each member's section (web_section, pdf_section, notes_section) and the Lead's
#    (research_lead_section: the PLAN REVIEW and one progress row per subtopic, each with the next task to send);
# 4. at the finish, has the Lead write only an ABSTRACT of the failures (ABSTRACT_PROTOCOL), runs the Report
#    Writer once per subtopic on its accepted notes, and assembles the RESEARCH REPORT (report).
#
# A plain request with no topic plan becomes the one-subtopic plan S0 (request_plan), so it takes the same path.
# Everything here reads what the tools returned (the run's tool results) and the accepted lines of the check
# tools; no model writes a URL, a call or a source id.

ROLE_KEY = "research_role"
WEB, PDF, NOTES = "web", "pdf", "notes"
ROLES = (WEB, PDF, NOTES)
PDF_CAP_KEY, PDF_CAP_RANGE, PDF_CAP_DEFAULT = "max_pdfs_per_subtopic", (3, 5), 4
REPORT_KEY = "report_micro"
BRIEF_TOOL = "research_task_brief"
REQUEST_SUBTOPIC = "S0"
REQUEST_SOURCE = "the request (no topic plan)"
REQUEST_SOURCES = ("search:general", "search:factual", "lookup:scholar")
REQUEST_PHRASE_WORDS = 12
CALL_WORKERS = 4
OPEN_PER_SUBTOPIC = 5                # web pages Novous opens for the Web Researcher per subtopic (code, not the model)
PASSAGES_PER_PAGE = 3               # passages kept from each opened page
PASSAGE_CHARS = 400                # characters kept per passage
TRIES = {WEB: 2, PDF: 2, NOTES: 2}   # tasks per subtopic and role before Novous moves on
STOP_AFTER_FAILURES = 2              # failed tasks in a row after which a member gets no more tasks in the run
LINKS_SHOWN = 15
EXCERPT_CHARS = 1500    # text shown per web source or PDF page to the Evidence Summarizer
EXCERPTS_TOTAL = 12000  # and in all, so its message fits a small model's context
DONE, GAP = "done", "gap"
SEARCH_TOOL = "internet_Search_URL_finder"
PDF_TOOLS = ("open_pdf", "find_in_pdf", "read_pdf_pages", "find_in_page")
CHECK_OF = {WEB: "check_web_results", PDF: "check_pdf_results", NOTES: "check_evidence_notes"}
ROLE_NAMES = {WEB: "Web Researcher", PDF: "PDF Reader", NOTES: "Evidence Summarizer"}


def member_instruction(role: str) -> str:
    """The closing instruction of a research member's message. It replaces the general "reply with your result,
    not a function call", which made the model write its lines twice: as text, then in the check call."""
    return (f"Work only on this task. Call {CHECK_OF[role]} with your lines until it returns ok: true, then reply "
            "with those lines exactly; Novous saves them for the Lead.")

ABSTRACT_PROTOCOL = """## Final answer (added by Novous)
The squad has finished (outcome: {outcome}). Write only the ABSTRACT of the research report: 3 to 8 plain
sentences on how complete the research is and what went wrong or is missing: searches that found nothing,
pages or PDFs that could not be read, subtopics that are gaps, checks that kept failing, limits that were
reached. Do not list findings or sources: Novous puts the findings, every source with its URL and the coverage
below your abstract, from the accepted notes. Base every statement on the progress and problems below. Do not
output JSON and do not add a heading."""


def _checks():
    from tools.interface_tools import research_checks  # lazy: tools are loaded by the catalog

    return research_checks()


def _json(text: Any) -> Any:
    try:
        return json.loads(text) if isinstance(text, str) else text
    except (TypeError, ValueError):
        return None


def plain_url(url: Any) -> str:
    return _checks().plain_url(url)


def _is_pdf(url: str) -> bool:
    return bool(re.search(r"\.pdf$", str(url or "").split("?")[0].split("#")[0], re.IGNORECASE))


def _never(url: str, domains: Iterable[str]) -> bool:
    host = plain_url(url).split("/")[0]
    return any(host == d or host.endswith(f".{d}") for d in (str(d).lower().removeprefix("www.") for d in domains) if d)


# --- The squad's roles -------------------------------------------------------------------------------

def roles_of(nodes: dict[str, dict[str, Any]]) -> dict[str, str]:
    """{role: agent} from the pipeline nodes' research_role."""
    return {str(node[ROLE_KEY]): agent for agent, node in nodes.items() if node.get(ROLE_KEY) in ROLES}


def pdf_cap(nodes: dict[str, dict[str, Any]], roles: dict[str, str]) -> int:
    value = (nodes.get(roles.get(PDF, "")) or {}).get(PDF_CAP_KEY)
    low, high = PDF_CAP_RANGE
    return int(value) if isinstance(value, int) and low <= value <= high else PDF_CAP_DEFAULT


def role_of(roles: dict[str, str], agent: str) -> str:
    return next((role for role, member in roles.items() if member == agent), "")


# --- A plain request: the one-subtopic plan S0 -------------------------------------------------------------

def request_plan(query: str) -> dict[str, Any]:
    """The plan of a request with no topic plan: one subtopic, S0, searched in general, factual and scholarly
    sources, in the same shape as build_topic_plan.parse()."""
    text = " ".join(str(query or "").split())
    phrase = " ".join(text.split()[:REQUEST_PHRASE_WORDS]) or "the request"
    calls = [{**call, "text": novous_steps.topic_call_text(call)}
             for source in REQUEST_SOURCES for call in novous_steps.topic_source_calls(source, phrase)]
    sub = {"id": REQUEST_SUBTOPIC, "reading": "", "category": "", "phrase": phrase, "title": "the request",
           "sources": list(REQUEST_SOURCES), "pdf": [], "calls": calls, "urls": []}
    return {"topic": text[:200] or phrase, "anchor": "", "readings": [], "terms": [], "exclude": [], "never_use": [],
            "background": None, "urls": [], "about": {}, "subtopics": [sub], "request_plan": True}


def sub_of(plan: dict[str, Any], sid: str) -> dict[str, Any]:
    return next((sub for sub in plan["subtopics"] if sub["id"] == sid), plan["subtopics"][0])


# --- Progress: what Novous ran and how far each subtopic got --------------------------------------------

@dataclass
class Subtopic:
    """One subtopic's progress: the plan's calls Novous ran, the links they found, and the tasks so far."""

    searched: bool = False
    calls_planned: int = 0
    calls_run: int = 0
    calls_with_links: int = 0
    failed_calls: list[str] = field(default_factory=list)   # "site:ftc.gov: timed out"
    general_links: int | None = None                        # the added general search; None when not run
    dropped: int = 0                                        # duplicates and Never use links
    web_links: list[dict[str, str]] = field(default_factory=list)   # {url, title, from}
    pdf_links: list[dict[str, str]] = field(default_factory=list)
    opened: list[dict[str, Any]] = field(default_factory=list)      # pages Novous opened: {url, title, passages, error}
    tries: dict[str, int] = field(default_factory=lambda: {WEB: 0, PDF: 0, NOTES: 0})
    last_failed: dict[str, bool] = field(default_factory=dict)
    problems: list[str] = field(default_factory=list)       # failed tasks' reasons, for the abstract
    skipped: dict[str, str] = field(default_factory=dict)   # role -> why its task failed (it is not retried)
    stopped: dict[str, str] = field(default_factory=dict)   # role -> why Novous stopped sending it in this run


def _outcome(call: dict[str, Any], content: str) -> dict[str, Any]:
    """One planned call's result: {call, status: links | empty | error, reason, links: [{url, title}]}."""
    data = _json(content)
    if not isinstance(data, dict):
        return {"call": call, "status": "error", "reason": "the tool returned no JSON", "links": []}
    term = str((call.get("args") or {}).get("search_term") or "")
    results = data.get("results") if isinstance(data.get("results"), list) else []
    reason = str(data.get("error") or "")
    if call.get("tool") == SEARCH_TOOL:
        primary = data.get("primary_search") if isinstance(data.get("primary_search"), dict) else {}
        if data.get("result_source") == "wikipedia" and "site:" in term:
            # The fallback ignores site: and returns unrelated Wikipedia pages (prep doc, section 3).
            results = []
            reason = reason or "the search found nothing on that site"
        if primary.get("status") == "error" or primary.get("budget_exhausted"):
            reason = reason or "; ".join(map(str, primary.get("errors") or [])) or "the search time ran out"
    links = [{"url": str(item["url"]), "title": " ".join(str(item.get("title") or "").split())[:200]}
             for item in results if isinstance(item, dict) and str(item.get("url") or "").startswith("http")]
    status = "links" if links else "error" if reason else "empty"
    return {"call": call, "status": status, "reason": reason, "links": links}


def _label(call: dict[str, Any]) -> str:
    pdf = " (PDF search)" if "filetype:pdf" in str(call.get("text") or "") else ""
    return f"{call.get('source') or call.get('tool')}{pdf}"


def run_calls(plan: dict[str, Any], sid: str, call_tool: Callable[[str, dict[str, Any]], str],
              progress: dict[str, Subtopic]) -> list[dict[str, Any]]:
    """Run every exact call of one subtopic at the same time through ``call_tool`` (the engine's, which records
    each as tool evidence), then one general search of the phrase when every call came back empty (unless the
    plan's own calls already include that search). The links
    found are sorted into web and PDF links on the subtopic's progress. Returns each call's outcome."""
    sub, rec = sub_of(plan, sid), progress.setdefault(sid, Subtopic())

    def run(call: dict[str, Any]) -> str:
        try:
            return call_tool(call["tool"], dict(call.get("args") or {}))
        except Exception as exc:  # the engine's call_tool reports errors as JSON; this is a last guard
            return json.dumps({"error": f"{type(exc).__name__}: {exc}"})

    calls = list(sub["calls"])
    with ThreadPoolExecutor(max_workers=max(1, min(CALL_WORKERS, len(calls)))) as pool:
        outcomes = [_outcome(call, content) for call, content in zip(calls, pool.map(run, calls))]
    planned_general = any(call.get("tool") == SEARCH_TOOL and (call.get("args") or {}).get("search") == "general"
                          and " ".join(str((call.get("args") or {}).get("search_term") or "").split()) == sub["phrase"]
                          for call in calls)
    if not any(outcome["links"] for outcome in outcomes) and not planned_general:
        general = {"source": "search:general (added by Novous)", "tool": SEARCH_TOOL,
                   "args": {"search_term": sub["phrase"], "search": "general", "max_results": "6"}}
        general["text"] = novous_steps.topic_call_text(general)
        added = _outcome(general, run(general))
        rec.general_links = len(added["links"])
        outcomes.append({**added, "added": True})
    rec.searched = True
    rec.calls_planned = len(calls)
    rec.calls_run = len(calls)
    rec.calls_with_links = sum(1 for outcome in outcomes[:len(calls)] if outcome["links"])
    rec.failed_calls = [f"{_label(o['call'])}: {o['reason']}" for o in outcomes if o["status"] == "error"]
    seen = {plain_url(link["url"]) for link in rec.web_links + rec.pdf_links}
    for outcome in outcomes:
        for link in outcome["links"]:
            key = plain_url(link["url"])
            if key in seen or _never(link["url"], plan.get("never_use") or []):
                rec.dropped += 1
                continue
            seen.add(key)
            entry = {**link, "from": _label(outcome["call"])}
            (rec.pdf_links if _is_pdf(link["url"]) else rec.web_links).append(entry)
    return outcomes


def _choices_ready(rec: Subtopic | None) -> bool:
    """True when Novous opened pages for the subtopic and read a passage from at least one: the Web Researcher then
    chooses from them (PICK/SKIP) instead of searching and writing WEB RESULTS itself."""
    return bool(rec and rec.opened and any(page.get("passages") for page in rec.opened))


def _passages_of(content: str) -> tuple[str, list[str], str]:
    """A find_in_page result parsed: (title, passages, error). Passages are trimmed and deduplicated."""
    data = _json(content)
    if not isinstance(data, dict):
        return "", [], "the tool returned no JSON"
    error = str(data.get("error") or "")
    title = " ".join(str(data.get("title") or "").split())[:200]
    passages: list[str] = []
    for item in data.get("passages") or []:
        text = " ".join(str((item or {}).get("text") or "").split())[:PASSAGE_CHARS]
        if text and text not in passages:
            passages.append(text)
        if len(passages) >= PASSAGES_PER_PAGE:
            break
    return title, passages, error


def open_pages(plan: dict[str, Any], sid: str, call_tool: Callable[[str, dict[str, Any]], str],
               progress: dict[str, Subtopic]) -> list[dict[str, Any]]:
    """Open the subtopic's candidate web pages in code, so the Web Researcher chooses from passages Novous
    already read rather than opening pages itself (the biggest step-count saving, redesign findings open #1).
    Candidates: the subtopic's suggested web URLs first, then the top links the planned searches found, up to
    OPEN_PER_SUBTOPIC. Each is read with find_in_page(url, phrase) through the engine's call_tool, which records
    it as this task's tool evidence, so the check tool sees the read. Returns the opened-page records."""
    sub, rec = sub_of(plan, sid), progress.setdefault(sid, Subtopic())
    phrase = sub["phrase"]
    never = plan.get("never_use") or []
    candidates: list[str] = []
    seen: set[str] = set()
    for url in [item["url"] for item in sub.get("urls") or []] + [link["url"] for link in rec.web_links]:
        key = plain_url(url)
        if key in seen or _is_pdf(url) or _never(url, never):
            continue
        seen.add(key)
        candidates.append(url)
        if len(candidates) >= OPEN_PER_SUBTOPIC:
            break

    def read(url: str) -> str:
        try:
            return call_tool("find_in_page", {"url": url, "terms": phrase})
        except Exception as exc:  # the engine's call_tool reports errors as JSON; this is a last guard
            return json.dumps({"error": f"{type(exc).__name__}: {exc}"})

    if not candidates:
        return []
    with ThreadPoolExecutor(max_workers=max(1, min(CALL_WORKERS, len(candidates)))) as pool:
        texts = list(pool.map(read, candidates))
    rec.opened = []
    for url, content in zip(candidates, texts):
        title, passages, error = _passages_of(content)
        rec.opened.append({"url": url, "title": title, "passages": passages, "error": error})
    return rec.opened


def calls_summary(sid: str, outcomes: list[dict[str, Any]], rec: Subtopic) -> str:
    """What Novous ran for a subtopic, for the scratchpad: a first line, then one line per call."""
    lines = [f"{sid}: ran {rec.calls_run} planned calls, {rec.calls_with_links} found links; "
             f"{len(rec.web_links)} web links and {len(rec.pdf_links)} PDF links kept"
             + (f", {rec.dropped} duplicates or Never use links dropped" if rec.dropped else "")
             + (f"; every call was empty, so a general search was added ({rec.general_links} links)"
                if rec.general_links is not None else "") + "."]
    for outcome in outcomes:
        state = (f"{len(outcome['links'])} links" if outcome["links"] else
                 f"failed: {outcome['reason']}" if outcome["status"] == "error" else "no results")
        lines.append(f"- {outcome['call']['text']}: {state}")
    return "\n".join(lines)


def accepted_notes(results: Iterable[Any]) -> dict[str, dict[str, Any]]:
    return _checks().accepted_notes(results)


def accepted_in(results: Iterable[Any], role: str, sid: str) -> bool:
    """The member's check tool accepted lines for the subtopic among these results."""
    return bool(_checks().accepted_lines(list(results), CHECK_OF[role], sid))


def not_accepted(results: Iterable[Any], role: str, sid: str, agent: str) -> str:
    """Why a research task does not count: its check tool never returned ok: true for the subtopic."""
    check, last = CHECK_OF[role], None
    for result in results:
        data = _json(result.content) if getattr(result, "tool", "") == check else None
        if isinstance(data, dict):
            last = data
    if last is None:
        return (f"{agent} did not call {check}, so no lines for {sid} were accepted. Its task counts only when "
                f"{check} returns ok: true.")
    problems = [str(problem) for problem in last.get("problems") or []][:6]
    return (f"{check} did not accept {agent}'s lines for {sid} (it never returned ok: true). Its last problems:\n"
            + ("\n".join(f"- {problem}" for problem in problems) or "- (none listed)"))


def check_summary(results: Iterable[Any], role: str) -> str:
    """One clause for the report on why a member's lines never counted: it never called its check tool, or the check
    never accepted them (with the check's last problem)."""
    check, last = CHECK_OF[role], None
    for result in results:
        data = _json(result.content) if getattr(result, "tool", "") == check else None
        if isinstance(data, dict):
            last = data
    if last is None:
        return f"it never called {check}"
    problem = next((" ".join(str(item).split()) for item in last.get("problems") or []), "")
    return f"{check} never accepted its lines" + (f" (last problem: {_short(problem, 140).rstrip('.')})" if problem
                                                  else "")


def task_done(progress: dict[str, Subtopic], sid: str, role: str, failed: bool, problem: str = "",
              reason: str = "") -> None:
    """Record one task of a subtopic. A failed task's member is skipped for that subtopic, with ``reason`` (or the
    problem) as why: the subtopic moves on to the other members' work instead of trying it again."""
    rec = progress.setdefault(sid, Subtopic())
    rec.tries[role] = rec.tries.get(role, 0) + 1
    rec.last_failed[role] = failed
    if failed and problem:
        rec.problems.append(f"{role} task: {' '.join(problem.split())[:300]}")
    if failed:
        rec.skipped[role] = " ".join(str(reason or problem or "the task failed").split())[:240]


def stop_member(plan: dict[str, Any], progress: dict[str, Subtopic], role: str, reason: str) -> None:
    """A member that failed STOP_AFTER_FAILURES tasks in a row is sent no more tasks in this run (the user's rule,
    2026-12-13, after live run 4 kept sending a failing Web Researcher). Every row moves on without it, and the
    report shows its unreached work as skipped, with ``reason``."""
    for sub in plan["subtopics"]:
        progress.setdefault(sub["id"], Subtopic()).stopped[role] = " ".join(str(reason).split())[:240]


# --- PDFs: the queue of one subtopic, capped ---------------------------------------------------------------

def pdf_queue(plan: dict[str, Any], sid: str, progress: dict[str, Subtopic], results: list[Any],
              cap: int) -> dict[str, list[dict[str, str]]]:
    """{waiting, done, over}: the subtopic's PDFs in the order slots are filled (the plan's own PDF links, the
    PDF links its searches found, then those the Web Researcher found on pages), at most ``cap`` of them;
    done = already reported by the PDF Reader, over = past the cap (never opened)."""
    checks, sub, rec = _checks(), sub_of(plan, sid), progress.get(sid) or Subtopic()
    found: list[dict[str, str]] = []
    seen: set[str] = set()

    def add(url: str, title: str, where: str) -> None:
        key = plain_url(url)
        if key and key not in seen and not _never(url, plan.get("never_use") or []):
            seen.add(key)
            found.append({"url": url, "title": title, "from": where})

    for item in sub.get("urls") or []:
        if _is_pdf(item["url"]):
            add(item["url"], item.get("label", ""), "suggested by Topic Explorer")
    for link in rec.pdf_links:
        add(link["url"], link.get("title", ""), link.get("from", ""))
    for accepted in checks.accepted_lines(results, checks.WEB_CHECK, sid):
        for pdf in accepted.get("pdfs") or []:
            add(pdf["url"], "", f"found on {pdf.get('found_on') or 'a page'}")
    reported = {plain_url(item["url"]) for accepted in checks.accepted_lines(results, checks.PDF_CHECK, sid)
                for item in (accepted.get("docs") or []) + (accepted.get("nothing") or [])}
    slots = found[:cap]
    return {"waiting": [item for item in slots if plain_url(item["url"]) not in reported],
            "done": [item for item in slots if plain_url(item["url"]) in reported], "over": found[cap:]}


# --- What each subtopic needs next -------------------------------------------------------------------------

def next_step(plan: dict[str, Any], sid: str, progress: dict[str, Subtopic], results: list[Any], cap: int,
              roles: dict[str, str]) -> tuple[str, str]:
    """(role, the task to send) or (DONE | GAP, ''): web first, then the PDFs waiting, then the summary.

    A member whose task failed (timed out, or its lines were never accepted) is skipped for this subtopic, not
    tried again: the subtopic goes on to the other members' work, and the report shows the skipped work and why.
    A member that succeeded may get a second task: the PDF Reader while PDFs still wait, and the Web Researcher
    when its accepted lines held nothing usable and nothing else gave a source (it then searches its own way)."""
    checks, rec = _checks(), progress.get(sid) or Subtopic()
    if checks.accepted_notes(results).get(sid):
        return DONE, ""
    if rec.tries[WEB] == 0 and WEB not in rec.stopped:
        return WEB, f"Research {sid} on the web."
    if PDF in roles and PDF not in rec.skipped and PDF not in rec.stopped and rec.tries[PDF] < TRIES[PDF] \
            and pdf_queue(plan, sid, progress, results, cap)["waiting"]:
        return PDF, f"Read the PDFs for {sid}."
    if checks.accepted_sources(results, sid):
        if NOTES not in roles:
            return DONE, ""
        if NOTES not in rec.skipped and NOTES not in rec.stopped and rec.tries[NOTES] < TRIES[NOTES]:
            return NOTES, f"Summarize the evidence for {sid}."
        return GAP, ""
    if WEB not in rec.skipped and WEB not in rec.stopped and rec.tries[WEB] < TRIES[WEB]:
        return WEB, f"Research {sid} on the web; the planned searches found nothing usable, so search it your own way."
    return GAP, ""


def open_tasks(plan: dict[str, Any], progress: dict[str, Subtopic], results: list[Any], cap: int,
               roles: dict[str, str]) -> list[tuple[str, str, str]]:
    """(subtopic, member, task) of every row that still has a next task, in row order."""
    out = []
    for sub in plan["subtopics"]:
        role, task = next_step(plan, sub["id"], progress, results, cap, roles)
        if role in roles:
            out.append((sub["id"], roles[role], task))
    return out


def check_task(plan: dict[str, Any], progress: dict[str, Subtopic], results: list[Any], cap: int,
               roles: dict[str, str], agent: str, task: str, allowed: Iterable[str]) -> tuple[str, str]:
    """(problem, task to send) for a Lead's delegation to a research member. The task must be the next task of the
    subtopic it names (the first subtopic id; S0 for a plain request); it is then sent in the row's own words, so
    the member never reads a reworded task. A problem names the task to send instead."""
    waiting = [item for item in open_tasks(plan, progress, results, cap, roles) if item[1] in set(allowed)]
    first = f'{waiting[0][1]}: "{waiting[0][2]}"' if waiting else "none (finish)"
    named = task_ids(task, plan) or [sid for sid in re.findall(r"\bS0\b", str(task or "").upper())
                                     if any(sub["id"] == sid for sub in plan["subtopics"])]
    if not named:
        return (f'the task names no subtopic. Send the next task of the first row that has one: {first}.', "")
    sid = named[0]
    match = next((item for item in waiting if item[0] == sid and item[1] == agent), None)
    if match:
        return "", match[2]
    role, nxt = next_step(plan, sid, progress, results, cap, roles)
    row = f'{roles[role]}: "{nxt}"' if role in roles else f"none ({role})"
    return (f'{agent} has no task waiting for {sid}: its row\'s next task is {row}. Send the next task of the first '
            f"row that has one: {first}.", "")


def task_subtopic(plan: dict[str, Any], text: str, role: str, progress: dict[str, Subtopic], results: list[Any],
                  cap: int, roles: dict[str, str]) -> tuple[str, str]:
    """(the subtopic a task covers, a note for the member or ''): the first id the Lead named, else the first
    subtopic whose next step is this role, else the first subtopic."""
    named = task_ids(text, plan) or [sid for sid in re.findall(r"\bS0\b", str(text or "").upper())
                                                  if any(sub["id"] == sid for sub in plan["subtopics"])]
    if named:
        note = (f"One subtopic per task: this task covers {named[0]}; {', '.join(named[1:])} need their own tasks."
                if len(named) > 1 else "")
        return named[0], note
    for sub in plan["subtopics"]:
        if next_step(plan, sub["id"], progress, results, cap, roles)[0] == role:
            return sub["id"], f"Your task named no subtopic, so Novous gave you {sub['id']}, the next one waiting for you."
    return plan["subtopics"][0]["id"], ""


def brief(plan: dict[str, Any], sid: str, role: str, progress: dict[str, Subtopic], results: list[Any],
          cap: int) -> dict[str, Any]:
    """The task brief Novous records for the member's check tool (tools/research_checks.py)."""
    checks, sub = _checks(), sub_of(plan, sid)
    urls: list[dict[str, str]] = []
    found: list[dict[str, str]] = []
    candidates: list[dict[str, Any]] = []
    if role == WEB:
        reported = {plain_url(item["url"]) for accepted in checks.accepted_lines(results, checks.WEB_CHECK, sid)
                    for item in (accepted.get("pages") or []) + (accepted.get("pdfs") or []) + (accepted.get("nothing") or [])}
        urls = [{"url": item["url"], "label": item.get("label", "")} for item in sub.get("urls") or []
                if not _is_pdf(item["url"]) and plain_url(item["url"]) not in reported]
        # The web links the planned searches found (the ones shown to the member): the check wants one reported.
        rec = progress.get(sid)
        found = [{"url": link["url"], "title": link.get("title", "")} for link in (rec.web_links if rec else [])
                 [:LINKS_SHOWN]]
        # The pages Novous opened in code: the Web Researcher chooses from these (its PICK/SKIP lines; check_web_results).
        # Only when at least one opened page yielded a passage; otherwise the member searches and writes WEB RESULTS.
        if _choices_ready(rec):
            candidates = [{"url": page["url"], "title": page.get("title", ""),
                           "passages": list(page.get("passages") or []),
                           **({"error": page["error"]} if page.get("error") else {})} for page in rec.opened]
    pdfs = [{"url": item["url"], "found_on": item["from"]} for item in pdf_queue(plan, sid, progress, results, cap)["waiting"]] \
        if role == PDF else []
    return {"topic": plan["topic"], "subtopic": sid, "phrase": sub["phrase"], "reading": sub.get("reading") or "",
            "role": role, "urls": urls, **({"found": found} if found else {}),
            **({"candidates": candidates} if candidates else {}), "pdfs": pdfs,
            "never_use": list(plan.get("never_use") or [])}


# --- What the members are shown --------------------------------------------------------------------------

def _head(plan: dict[str, Any], sid: str, source: str, note: str) -> list[str]:
    lines = [f"From {source}; built in code.", *_context_lines(plan),
             f"Your subtopic: {_sub_title(sub_of(plan, sid))}"]
    if note:
        lines.append(note)
    return lines


def web_section(plan: dict[str, Any], sid: str, progress: dict[str, Subtopic], outcomes: list[dict[str, Any]] | None,
                source: str, note: str, urls: list[dict[str, str]]) -> str:
    rec = progress.get(sid) or Subtopic()
    lines = _head(plan, sid, source, note)
    if outcomes:
        lines.append("Searches Novous ran for you just now (the plan's exact calls; do not run them again):")
        for outcome in outcomes:
            state = (f"{len(outcome['links'])} links" if outcome["links"] else
                     f"failed: {outcome['reason']}" if outcome["status"] == "error" else "no results")
            added = " [added by Novous: every planned call found nothing]" if outcome.get("added") else ""
            lines.append(f"- {outcome['call']['text']}: {state}{added}")
    elif rec.searched:
        lines.append(f"Novous already ran this subtopic's {rec.calls_planned} planned searches in an earlier task; "
                     "their links are below. You may run your own searches with internet_Search_URL_finder.")
    if _choices_ready(rec):
        # Fast path: Novous opened the pages. The model only judges each one (PICK/SKIP); Novous builds the lines.
        lines.append(f"Pages Novous opened and read for you ({len(rec.opened)}). You must write exactly "
                     f"{len(rec.opened)} lines, one for every page. For each one, write a line PICK <number> "
                     "<passage letter> if it is about the subtopic, or SKIP <number> <why> if it is not. Give one "
                     "PICK or SKIP for every page. Do not open pages yourself and copy nothing: Novous uses the "
                     "passage you pick, exactly as shown.")
        for number, page in enumerate(rec.opened, 1):
            if page.get("error") or not page.get("passages"):
                reason = page.get("error") or "no passage about the subtopic"
                lines.append(f"[{number}] {page['url']} | {page['title'] or '(no title)'} | "
                             f"could not read: {reason} (SKIP it)")
            else:
                lines.append(f"[{number}] {page['url']} | {page['title'] or '(no title)'}")
                lines += [f'    ({chr(ord("a") + i)}) "{text}"' for i, text in enumerate(page["passages"])]
        if rec.pdf_links:
            lines.append(f"PDF links found ({len(rec.pdf_links)}): Novous queues them for the PDF Reader; ignore them.")
        lines.append(f"Write your {len(rec.opened)} CHOICES lines now — one PICK or SKIP per page, for example "
                     '"PICK 1 a" then "SKIP 2 not about the subtopic" — and call check_web_results until it returns '
                     "ok: true, then reply with those lines.")
        return "\n".join(lines)
    # Fallback: Novous opened nothing usable (for example a plain request). The member searches and writes WEB RESULTS.
    if rec.web_links:
        lines.append("Links found (titles and URLs exactly as the searches returned them; open the useful ones with "
                     "find_in_page, or page_links when a page is an index):")
        lines += [f"- {link['url']} | {link['title'] or '(no title)'} | from {link['from']}"
                  for link in rec.web_links[:LINKS_SHOWN]]
        if len(rec.web_links) > LINKS_SHOWN:
            lines.append(f"- ... and {len(rec.web_links) - LINKS_SHOWN} more links of lower rank.")
    else:
        lines.append("Links found: none. Search the subtopic your own way with internet_Search_URL_finder.")
    if rec.pdf_links:
        lines.append(f"PDF links found ({len(rec.pdf_links)}): Novous queues them for the PDF Reader, so you need not "
                     "report them. Report a PDF link only when you find it on a page you open.")
    if urls:
        lines.append("Suggested URLs (from Topic Explorer, never opened; open each one and report it as PAGE, PDF or "
                     "NOTHING; a start page or search page is an index: look inside it with page_links):")
        lines += [f"- {item['url']} ({item['label'] or 'suggested'})" for item in urls]
    if plan.get("background"):
        lines.append(f"Background (Wikipedia; open it only if it fits your subtopic): {plan['background']['url']}")
    lines.append("When done, write your WEB RESULTS lines and call check_web_results until it returns ok: true.")
    return "\n".join(lines)


def pdf_section(plan: dict[str, Any], sid: str, progress: dict[str, Subtopic], results: list[Any], cap: int,
                source: str, note: str) -> str:
    queue = pdf_queue(plan, sid, progress, results, cap)
    sub = sub_of(plan, sid)
    lines = _head(plan, sid, source, note)
    if queue["waiting"]:
        lines.append(f"PDFs waiting for you ({len(queue['waiting'])}; open each with open_pdf, search it with find_in_pdf "
                     "for the subtopic's words, read the matching pages with read_pdf_pages, and report each one as "
                     "DOC or NOTHING):")
        lines += [f"- {item['url']}" + (f" | {item['title']}" if item["title"] else "") + f" | {item['from']}"
                  for item in queue["waiting"]]
    else:
        lines.append("No PDF is waiting for this subtopic.")
    if queue["done"]:
        lines.append("Already read: " + ", ".join(item["url"] for item in queue["done"]))
    if queue["over"]:
        lines.append(f"Not read: {len(queue['over'])} more PDFs over the cap of {cap} per subtopic.")
    words = [sub["phrase"], *plan.get("terms", [])[:3]]
    lines.append(f"Words to look for: {', '.join(words)}")
    lines.append("When done, write your PDF RESULTS lines and call check_pdf_results until it returns ok: true.")
    return "\n".join(lines)


def saved_paths(results: Iterable[Any]) -> dict[str, str]:
    """{plain url: path in the file manager's folder} of every PDF the PDF tools saved in the run."""
    found: dict[str, str] = {}
    for result in results:
        if getattr(result, "tool", "") not in PDF_TOOLS:
            continue
        data = _json(result.content)
        if isinstance(data, dict) and data.get("saved_to"):
            for url in (data.get("url"), data.get("requested_url")):
                if url:
                    found.setdefault(plain_url(url), str(data["saved_to"]))
    return found


def notes_section(plan: dict[str, Any], sid: str, results: list[Any], source: str, note: str) -> str:
    checks = _checks()
    sources = checks.accepted_sources(results, sid)
    evidence = checks.build_evidence(results)
    lines = _head(plan, sid, source, note)
    if not sources:
        lines.append("No source was accepted for this subtopic: reply with NOTES and one GAP line saying why.")
        return "\n".join(lines)
    lines.append("Accepted sources (use these ids in your NOTE lines; quote only words shown here):")
    left = EXCERPTS_TOTAL

    def excerpt(label: str, text: str) -> None:
        nonlocal left
        size = min(EXCERPT_CHARS, left)
        if text and size > 200:
            lines.append(f"  {label}: \"{text[:size]}\"" + (" ..." if len(text) > size else ""))
            left -= min(len(text), size)

    for item in sources:
        lines.append(f"{item['id']} {item['url']} | {item['title'] or '(no title)'}")
        if item["kind"] == "web":
            for quote in item["quotes"]:
                lines.append(f"  quoted by the Web Researcher: \"{quote}\"")
            excerpt("text read", " ".join(evidence.text(item["url"]).split()))
        else:
            for passage in item["passages"]:
                lines.append(f"  p.{passage['page']}: \"{passage['quote']}\"")
                excerpt(f"page {passage['page']} text read", " ".join(evidence.text(item["url"], passage["page"]).split()))
    lines.append("Write your NOTES lines and call check_evidence_notes until it returns ok: true.")
    return "\n".join(lines)


# --- What the Lead is shown --------------------------------------------------------------------------

def _is_index(label: str) -> bool:
    return bool(re.search(r"start page|search page", str(label or ""), re.IGNORECASE))


def plan_review(plan: dict[str, Any], source: str) -> list[str]:
    subs = plan["subtopics"]
    urls = [item for sub in subs for item in sub.get("urls") or []]
    distinct = {item["url"]: item for item in urls}
    index = sum(1 for item in distinct.values() if _is_index(item.get("label", "")))
    pdf_subs = sum(1 for sub in subs if sub.get("pdf") or any(_is_pdf(item["url"]) for item in sub.get("urls") or []))
    lines = [f"PLAN REVIEW (built in code from {source}; Topic Explorer searched nothing, your squad researches it)",
             *_context_lines(plan),
             f"{len(subs)} subtopic{'s' if len(subs) != 1 else ''}, {calls_total(plan)} planned calls, "
             f"{len(distinct)} suggested URLs ({len(distinct) - index} content pages, {index} start or search pages), "
             f"{pdf_subs} subtopic{'s' if pdf_subs != 1 else ''} with a PDF source."]
    weak = []
    if plan.get("request_plan"):
        weak.append("there is no topic plan, so the request is researched as one subtopic, S0")
    source_sets = {tuple(sorted(sub.get("sources") or [])) for sub in subs}
    if len(subs) > 1 and len(source_sets) == 1 and next(iter(source_sets)):
        weak.append(f"every subtopic uses the same sources ({', '.join(next(iter(source_sets)))})")
    if not any("search:general" in (sub.get("sources") or []) for sub in subs):
        weak.append("no subtopic has a general search (Novous adds one when all of a subtopic's searches find nothing)")
    if distinct and index == len(distinct):
        weak.append("every suggested URL is a start or search page (the Web Researcher looks inside them)")
    if weak:
        lines.append("Weak spots: " + "; ".join(weak) + ".")
    return lines


def rows(plan: dict[str, Any], progress: dict[str, Subtopic], results: list[Any], cap: int,
         roles: dict[str, str]) -> list[dict[str, str]]:
    """One row per subtopic: what was searched, read and summarized, and the next task."""
    checks = _checks()
    notes = checks.accepted_notes(results)
    out = []
    for sub in plan["subtopics"]:
        sid, rec = sub["id"], progress.get(sub["id"]) or Subtopic()
        sources = checks.accepted_sources(results, sid)
        queue = pdf_queue(plan, sid, progress, results, cap)
        links = len(rec.web_links) + len(rec.pdf_links)
        searched = (f"{rec.calls_run}/{rec.calls_planned} calls, {links} links"
                    + (f", general search added ({rec.general_links} links)" if rec.general_links is not None else "")
                    if rec.searched else "not yet")
        pages = sum(1 for item in sources if item["kind"] == "web")
        web = (f"stopped ({_short(rec.stopped[WEB])})" if not rec.tries[WEB] and WEB in rec.stopped
               else "-" if not rec.tries[WEB] else f"{pages} pages" if pages
               else f"skipped ({_short(rec.skipped[WEB])})" if WEB in rec.skipped else "nothing usable")
        docs = sum(1 for item in sources if item["kind"] == "pdf")
        parts = ([f"{len(queue['waiting'])} waiting"] if queue["waiting"] else []) + \
                ([f"{docs} read"] if docs else []) + \
                ([f"{len(queue['done']) - docs} not readable"] if len(queue["done"]) > docs else []) + \
                ([f"{len(queue['over'])} not read (over the cap of {cap} PDFs)"] if queue["over"] else []) + \
                ([f"skipped ({_short(rec.skipped[PDF])})"] if PDF in rec.skipped else []) + \
                ([f"stopped ({_short(rec.stopped[PDF])})"] if PDF in rec.stopped and queue["waiting"]
                 and PDF not in rec.skipped else [])
        accepted = notes.get(sid)
        summary = ("-" if not accepted else f"{len(accepted['notes'])} notes" if accepted.get("notes")
                   else f"GAP: {accepted.get('gap') or 'nothing useful'}")
        if not accepted and NOTES in rec.skipped:
            summary = f"skipped ({_short(rec.skipped[NOTES])})"
        elif not accepted and NOTES in rec.stopped and sources:
            summary = f"stopped ({_short(rec.stopped[NOTES])})"
        role, task = next_step(plan, sid, progress, results, cap, roles)
        nxt = f'{roles[role]}: "{task}"' if role in roles else role
        out.append({"id": sid, "title": _sub_title(sub), "searched": searched, "web": web,
                    "pdfs": ", ".join(parts) or "none", "notes": summary, "next": nxt, "state": role})
    return out


def _short(reason: str, limit: int = 90) -> str:
    reason = " ".join(str(reason).split())
    return reason if len(reason) <= limit else reason[: limit - 1].rstrip() + "…"


def row_text(row: dict[str, str], with_next: bool = True) -> str:
    text = f"- {row['title']}: searched {row['searched']} | web: {row['web']} | PDFs: {row['pdfs']} | notes: {row['notes']}"
    return f"{text} | next: {row['next']}" if with_next else text


def research_lead_section(plan: dict[str, Any], source: str, progress: dict[str, Subtopic], results: list[Any], cap: int,
                 roles: dict[str, str], problem: str = "") -> str:
    lines = plan_review(plan, source)
    if problem:
        lines.append(f"Note: {problem}")
    table = rows(plan, progress, results, cap, roles)
    lines.append("PROGRESS (one row per subtopic; each task covers one subtopic):")
    lines += [row_text(row) for row in table]
    waiting = [row for row in table if row["state"] not in (DONE, GAP)]
    if waiting:
        lines.append("What to do: send one task from a \"next\" above, copied exactly, to the agent it names; take the "
                     f"rows in order ({waiting[0]['id']} first). Do not finish while a row has a next task and the "
                     "limits allow it. Novous refuses any other task. A member whose task failed is skipped for that "
                     "subtopic, and its row moves on to the next member's work.")
    else:
        lines.append("Every subtopic is done or a gap: finish now with outcome \"complete\". Your final answer is "
                     "only the ABSTRACT of the failures and problems; Novous writes the findings and sources.")
    return "\n".join(lines)


# --- The finish: the abstract and the report -----------------------------------------------------------------

def abstract_sections(plan: dict[str, Any], source: str, progress: dict[str, Subtopic], results: list[Any],
                      cap: int, roles: dict[str, str], failures: list[str]) -> list[tuple[str, str]]:
    table = rows(plan, progress, results, cap, roles)
    problems = [f"{sid}: {problem}" for sid, rec in progress.items() for problem in rec.problems]
    searched = [f"{sid}: {failed}" for sid, rec in progress.items() for failed in rec.failed_calls]
    return [("Topic", f"{plan['topic']} (from {source})"),
            ("Progress", "\n".join(row_text(row, with_next=False) for row in table)),
            ("Searches that failed", "\n".join(searched) or "(none)"),
            ("Problems recorded", "\n".join(problems + failures) or "(none)")]


def notes_text(accepted: dict[str, Any]) -> str:
    """A subtopic's accepted notes as report lines, each fact followed by its source and URL."""
    lines = []
    for note in accepted.get("notes") or []:
        where = f"{note.get('title') or 'source'}, {note['url']}" + (f", p.{note['page']}" if note.get("page") else "")
        lines.append(f"- {note['summary']} ({where})")
    return "\n".join(lines)


def writer_item(plan: dict[str, Any], sid: str, accepted: dict[str, Any]) -> tuple[str, str, str]:
    """(label, text, evidence) of one subtopic for the Report Writer: its notes, and their quotes as evidence."""
    sub = sub_of(plan, sid)
    evidence = "\n".join(f"{note['url']} {note.get('title') or ''}: \"{note['quote']}\"" for note in accepted.get("notes") or [])
    return f"{sid} {sub['phrase']}", notes_text(accepted), evidence


WRITER_TASK = ("Rewrite these research notes on \"{phrase}\" as one short paragraph for a research report. Keep every "
               "fact, and keep each URL in round brackets right after the fact it supports. Add nothing: no new facts, "
               "links or numbers.")


def writer_text_ok(text: str | None, accepted: dict[str, Any]) -> bool:
    """The Report Writer's section keeps every note's URL (Python already refused added links and numbers)."""
    if not text or not text.strip():
        return False
    plain = text.lower()
    return all(str(note["url"]).lower().rstrip("/") in plain for note in accepted.get("notes") or [])


def member_slots(plan: dict[str, Any], sid: str, progress: dict[str, Subtopic], results: list[Any], cap: int,
                 roles: dict[str, str], stopped: str = "") -> list[str]:
    """The report's empty slots for one subtopic: each member that was skipped (its task failed), that found
    nothing, or that the run did not reach, and why. Members whose work is in the findings get no slot."""
    checks, rec = _checks(), progress.get(sid) or Subtopic()
    ended = f"the run ended first ({stopped})" if stopped else "the run ended first"
    sources = checks.accepted_sources(results, sid)
    accepted = checks.accepted_notes(results).get(sid)
    slots = []
    if WEB in roles:
        if WEB in rec.skipped:
            slots.append(f"[skipped] {ROLE_NAMES[WEB]}: {rec.skipped[WEB]}")
        elif not rec.tries[WEB] and WEB in rec.stopped:
            slots.append(f"[skipped] {ROLE_NAMES[WEB]}: {rec.stopped[WEB]}")
        elif not rec.tries[WEB]:
            slots.append(f"[not reached] {ROLE_NAMES[WEB]}: {ended}.")
        elif not any(item["kind"] == "web" for item in sources):
            slots.append(f"[empty] {ROLE_NAMES[WEB]}: no page about the subtopic was found.")
    if PDF in roles:
        queue = pdf_queue(plan, sid, progress, results, cap)
        if PDF in rec.skipped:
            slots.append(f"[skipped] {ROLE_NAMES[PDF]}: {rec.skipped[PDF]}")
        elif queue["waiting"] and PDF in rec.stopped:
            slots.append(f"[skipped] {ROLE_NAMES[PDF]}: {len(queue['waiting'])} PDFs waiting; {rec.stopped[PDF]}")
        elif queue["waiting"]:
            slots.append(f"[not reached] {ROLE_NAMES[PDF]}: {len(queue['waiting'])} PDFs waiting; {ended}.")
    if NOTES in roles and not (accepted and accepted.get("notes")):
        if NOTES in rec.skipped:
            slots.append(f"[skipped] {ROLE_NAMES[NOTES]}: {rec.skipped[NOTES]}")
        elif sources and not accepted and NOTES in rec.stopped:
            slots.append(f"[skipped] {ROLE_NAMES[NOTES]}: {len(sources)} accepted sources were not summarized; "
                         f"{rec.stopped[NOTES]}")
        elif sources and not accepted:
            slots.append(f"[not reached] {ROLE_NAMES[NOTES]}: {len(sources)} accepted sources were not summarized; "
                         f"{ended}.")
        elif not sources:
            slots.append(f"[empty] {ROLE_NAMES[NOTES]}: nothing to summarize (no source was accepted).")
    return slots


def report(plan: dict[str, Any], source: str, progress: dict[str, Subtopic], results: list[Any], cap: int,
           roles: dict[str, str], abstract: str, sections: dict[str, str], problems: Iterable[str] = (),
           stopped: str = "") -> str:
    """The RESEARCH REPORT: the Lead's ABSTRACT, then FINDINGS by reading (the Report Writer's sections, or the
    notes themselves), every SOURCE with its URL (and a PDF's saved path), and the COVERAGE of each subtopic."""
    checks = _checks()
    notes = checks.accepted_notes(results)
    saved = saved_paths(results)
    lines = [f"RESEARCH REPORT: {plan['topic']}", f"From {source}.", "", "ABSTRACT", abstract.strip() or "(none)", "",
             "FINDINGS"]
    readings = plan.get("readings") or [{"id": "", "text": ""}]
    for reading in readings:
        subs = [sub for sub in plan["subtopics"] if not reading["id"] or sub.get("reading") == reading["id"]]
        if not subs:
            continue
        if reading["id"]:
            lines += ["", f"{reading['id']} {reading['text']}"]
        for sub in subs:
            sid, accepted = sub["id"], notes.get(sub["id"])
            lines.append(f"{sid} {sub.get('title') or sub['phrase']} (\"{sub['phrase']}\")")
            if accepted and accepted.get("notes"):
                lines.append(sections.get(sid) or notes_text(accepted))
            elif accepted:
                lines.append(f"GAP: {accepted.get('gap') or 'no source was useful'}")
            lines += [f"  {slot}" for slot in member_slots(plan, sid, progress, results, cap, roles, stopped)]
    orphans = [sub for sub in plan["subtopics"] if plan.get("readings") and
               sub.get("reading") not in {r["id"] for r in plan["readings"]}]
    for sub in orphans:
        accepted = notes.get(sub["id"])
        lines += [f"{sub['id']} {sub['phrase']}", sections.get(sub["id"]) or (notes_text(accepted) if accepted else "GAP")]
    lines += ["", "SOURCES"]
    listed = 0
    for sub in plan["subtopics"]:
        cited = {note["source"] for note in (notes.get(sub["id"]) or {}).get("notes") or []}
        for item in checks.accepted_sources(results, sub["id"]):
            if item["id"] not in cited:
                continue
            path = saved.get(plain_url(item["url"]))
            lines.append(f"[{sub['id']} {item['id']}] {item['title'] or '(no title)'}. {item['url']}"
                         + (f" (saved: {path})" if path else ""))
            listed += 1
    if not listed:
        lines.append("(no source was cited)")
    lines += ["", "COVERAGE"]
    lines += [row_text(row, with_next=False).removeprefix("- ") for row in rows(plan, progress, results, cap, roles)]
    lines += [f"Report: {problem}" for problem in problems]
    return "\n".join(lines)
