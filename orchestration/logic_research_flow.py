"""The Research Squad's flow, in code (app_documentation/RESEARCH_SQUAD_REDESIGN_PLAN.md).

A Lead squad opts in with ``research_role`` on its pipeline nodes: "web" for the Web Researcher (the node that
also has topic_plan_calls and so receives Topic Explorer's plan), "pdf" for the PDF Reader and "notes" for the
Evidence Summarizer. It can add ``max_pdfs_per_subtopic`` (3 to 5) on the PDF node and ``report_micro`` (the
Lead's Report Writer) on the pipeline. Each task covers one subtopic. Novous then:

1. runs the subtopic's exact calls before the Web Researcher's first turn (run_calls), adding one general
   search when every call comes back empty, and records a task brief that the member's check tool reads
   (brief; tools/research_checks.py);
2. sorts the links found into web links and PDF links, and caps each subtopic's PDFs (pdf_queue);
3. builds each member's section (web_section, pdf_section, notes_section) and the Lead's (lead_section: the
   PLAN REVIEW and one progress row per subtopic, each with the next task to send);
4. at the finish, has the Lead write only an ABSTRACT of the failures (ABSTRACT_PROTOCOL), runs the Report
   Writer once per subtopic on its accepted notes, and assembles the RESEARCH REPORT (report).

A plain request with no topic plan becomes the one-subtopic plan S0 (request_plan), so it takes the same path.
Everything here reads what the tools returned (the run's tool results) and the accepted lines of the check
tools; no model writes a URL, a call or a source id.
"""
from __future__ import annotations

import json
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable

from novous_steps import interface_novous_steps as novous_steps
from orchestration import logic_topic_plan as topic_plans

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
TRIES = {WEB: 2, PDF: 2, NOTES: 2}   # tasks per subtopic and role before Novous moves on
LINKS_SHOWN = 15
EXCERPT_CHARS = 1500    # text shown per web source or PDF page to the Evidence Summarizer
EXCERPTS_TOTAL = 12000  # and in all, so its message fits a small model's context
DONE, GAP = "done", "gap"
SEARCH_TOOL = "internet_Search_URL_finder"
PDF_TOOLS = ("open_pdf", "find_in_pdf", "read_pdf_pages", "find_in_page")
CHECK_OF = {WEB: "check_web_results", PDF: "check_pdf_results", NOTES: "check_evidence_notes"}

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
    tries: dict[str, int] = field(default_factory=lambda: {WEB: 0, PDF: 0, NOTES: 0})
    last_failed: dict[str, bool] = field(default_factory=dict)
    problems: list[str] = field(default_factory=list)       # failed tasks' reasons, for the abstract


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


def task_done(progress: dict[str, Subtopic], sid: str, role: str, failed: bool, problem: str = "") -> None:
    rec = progress.setdefault(sid, Subtopic())
    rec.tries[role] = rec.tries.get(role, 0) + 1
    rec.last_failed[role] = failed
    if failed and problem:
        rec.problems.append(f"{role} task: {' '.join(problem.split())[:300]}")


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
    """(role, the task to send) or (DONE | GAP, ''): web first, then the PDFs waiting, then the summary."""
    checks, rec = _checks(), progress.get(sid) or Subtopic()
    if checks.accepted_notes(results).get(sid):
        return DONE, ""
    if rec.tries[WEB] == 0:
        return WEB, f"Research {sid} on the web."
    if PDF in roles and rec.tries[PDF] < TRIES[PDF] and pdf_queue(plan, sid, progress, results, cap)["waiting"]:
        return PDF, f"Read the PDFs for {sid}."
    if checks.accepted_sources(results, sid):
        if NOTES not in roles:
            return DONE, ""
        if rec.tries[NOTES] < TRIES[NOTES]:
            return NOTES, f"Summarize the evidence for {sid}."
        return GAP, ""
    if rec.tries[WEB] < TRIES[WEB]:
        if rec.last_failed.get(WEB):
            return WEB, f"Research {sid} on the web."
        return WEB, f"Research {sid} on the web; the planned searches found nothing usable, so search it your own way."
    return GAP, ""


def task_subtopic(plan: dict[str, Any], text: str, role: str, progress: dict[str, Subtopic], results: list[Any],
                  cap: int, roles: dict[str, str]) -> tuple[str, str]:
    """(the subtopic a task covers, a note for the member or ''): the first id the Lead named, else the first
    subtopic whose next step is this role, else the first subtopic."""
    named = topic_plans.task_ids(text, plan) or [sid for sid in re.findall(r"\bS0\b", str(text or "").upper())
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
    if role == WEB:
        reported = {plain_url(item["url"]) for accepted in checks.accepted_lines(results, checks.WEB_CHECK, sid)
                    for item in (accepted.get("pages") or []) + (accepted.get("pdfs") or []) + (accepted.get("nothing") or [])}
        urls = [{"url": item["url"], "label": item.get("label", "")} for item in sub.get("urls") or []
                if not _is_pdf(item["url"]) and plain_url(item["url"]) not in reported]
    pdfs = [{"url": item["url"], "found_on": item["from"]} for item in pdf_queue(plan, sid, progress, results, cap)["waiting"]] \
        if role == PDF else []
    return {"topic": plan["topic"], "subtopic": sid, "phrase": sub["phrase"], "reading": sub.get("reading") or "",
            "role": role, "urls": urls, "pdfs": pdfs, "never_use": list(plan.get("never_use") or [])}


# --- What the members are shown --------------------------------------------------------------------------

def _head(plan: dict[str, Any], sid: str, source: str, note: str) -> list[str]:
    lines = [f"From {source}; built in code.", *topic_plans.context_lines(plan),
             f"Your subtopic: {topic_plans.sub_title(sub_of(plan, sid))}"]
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
             *topic_plans.context_lines(plan),
             f"{len(subs)} subtopic{'s' if len(subs) != 1 else ''}, {topic_plans.calls_total(plan)} planned calls, "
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
        web = "-" if not rec.tries[WEB] else f"{pages} pages" if pages else "nothing usable"
        docs = sum(1 for item in sources if item["kind"] == "pdf")
        parts = ([f"{len(queue['waiting'])} waiting"] if queue["waiting"] else []) + \
                ([f"{docs} read"] if docs else []) + \
                ([f"{len(queue['done']) - docs} not readable"] if len(queue["done"]) > docs else []) + \
                ([f"{len(queue['over'])} over the cap of {cap}"] if queue["over"] else [])
        accepted = notes.get(sid)
        summary = ("-" if not accepted else f"{len(accepted['notes'])} notes" if accepted.get("notes")
                   else f"GAP: {accepted.get('gap') or 'nothing useful'}")
        role, task = next_step(plan, sid, progress, results, cap, roles)
        nxt = f'{roles[role]}: "{task}"' if role in roles else role
        out.append({"id": sid, "title": topic_plans.sub_title(sub), "searched": searched, "web": web,
                    "pdfs": ", ".join(parts) or "none", "notes": summary, "next": nxt, "state": role})
    return out


def row_text(row: dict[str, str], with_next: bool = True) -> str:
    text = f"- {row['title']}: searched {row['searched']} | web: {row['web']} | PDFs: {row['pdfs']} | notes: {row['notes']}"
    return f"{text} | next: {row['next']}" if with_next else text


def lead_section(plan: dict[str, Any], source: str, progress: dict[str, Subtopic], results: list[Any], cap: int,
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
                     "limits allow it.")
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


def report(plan: dict[str, Any], source: str, progress: dict[str, Subtopic], results: list[Any], cap: int,
           roles: dict[str, str], abstract: str, sections: dict[str, str], problems: Iterable[str] = ()) -> str:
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
            else:
                lines.append("GAP: not summarized (see COVERAGE)")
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
