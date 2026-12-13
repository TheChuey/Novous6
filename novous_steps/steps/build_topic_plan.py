"""Build topic plan: Topic Explorer's TOPIC PLAN is written in code from the run's tool results.

Topic Explorer only plans; the Research Squad searches. Its tools accept, in turn, the topic's
readings (check_topic_readings), its breakdown into subtopics (check_topic_breakdown, which also lists
each subtopic's candidate sources) and the sources chosen for each subtopic (choose_topic_sources,
which also returns each chosen source's details from the source list). This step reads the last
accepted breakdown and every accepted choice (a later choice wins for its subtopic), and writes the
plan: per subtopic its category, search phrase and chosen sources, the exact tool calls that search
each source, and the suggested URLs (each chosen source's search page filled with the phrase, then its
start pages), plus the Wikipedia article the topic interpreter's one definition lookup returned. A
model never writes a URL or a call into it, so none can be invented.

It fails when no breakdown was accepted, or when a subtopic has no sources chosen, naming the exact
task to send; the Lead may then ask for a plan "with the sources chosen so far", where such a subtopic
gets its first candidate sources.

The source planner, whose pipeline edge leads here, gets ``brief()``: each subtopic with its candidate
sources and what was already chosen.

The head of the plan, above "--- Full detail ---", stays under HEAD_CHARS so a squad that receives
the plan as cut text (the Manager hands on 3,000 characters) still gets every subtopic.
"""
from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import quote_plus

from ..schemas_novous_steps import StepInput, StepOutput, ToolResult

STEP_ID = "build-topic-plan"
NAME = "Build topic plan"
KIND = "rewrite"  # its result is the squad's deliverable: the plan
ROLE = ("Novous step: builds the TOPIC PLAN in code from this run's accepted breakdown and source choices (each "
        "subtopic's search phrase, chosen sources, exact search calls and suggested URLs) and fails when a subtopic "
        "has no sources chosen; a short task such as 'Build the topic plan.' is enough")
SUMMARY = ("Novous step: builds the topic plan in code from the accepted breakdown and source choices (search "
           "phrases, sources, exact calls, suggested URLs) and sends the source planner back for subtopics without sources.")
BRIEF_TITLE = "Subtopics and the sources you may choose for each (Novous built this from the accepted breakdown):"
BREAKDOWN_TOOL, CHOICE_TOOL, LOOKUP_TOOL = "check_topic_breakdown", "choose_topic_sources", "factual_lookup"
HEAD_CHARS = 2800
BRIEF_CHARS = 4500
PARTIAL_WORDS = "chosen so far"
DEFAULT_SOURCES = 2      # for a subtopic with no choice, in a plan built "so far"
URLS_PER_SUBTOPIC = 3
MAX_URLS = 20
SEARCH_RESULTS = "6"
LOOKUP_RESULTS = "5"
KNOWLEDGE_RESULTS = 5
HOW_CALLS = ("How each source id is searched: search:<mode> = internet_Search_URL_finder with search=<mode>; "
             "lookup:<db> = factual_lookup with source=<db>; site:<domain> = internet_Search_URL_finder with "
             "\"<phrase> site:<domain>\" and search=general; knowledge:<id> = search_knowledge_branch. "
             "The exact calls are in Full detail.")
URLS_TITLE = ("SUGGESTED URLS (built from the source list; Topic Explorer did not open them, so read them before "
              "citing)")


# --- Reading the recorded tool results ------------------------------------------------------------

def _json(text: Any) -> Any:
    try:
        return json.loads(text) if isinstance(text, str) else text
    except (json.JSONDecodeError, TypeError):
        return None


def _accepted(tool_results: tuple[ToolResult, ...], tool: str) -> list[dict[str, Any]]:
    """Every output of the tool that returned ok: true, in order."""
    found = []
    for result in tool_results:
        if result.tool == tool:
            data = _json(result.content)
            if isinstance(data, dict) and data.get("ok") is True:
                found.append(data)
    return found


def latest_plan(tool_results: tuple[ToolResult, ...]) -> dict[str, Any] | None:
    """The plan of the last breakdown check_topic_breakdown accepted in this run, or None."""
    plans = [data["plan"] for data in _accepted(tool_results, BREAKDOWN_TOOL) if isinstance(data.get("plan"), dict)]
    return plans[-1] if plans else None


def chosen(tool_results: tuple[ToolResult, ...]) -> tuple[dict[str, list[str]], dict[str, dict[str, Any]]]:
    """Every accepted choice, merged (a later choice wins for its subtopic), and the chosen sources'
    details from the source list: (choices, details)."""
    choices: dict[str, list[str]] = {}
    known: dict[str, dict[str, Any]] = {}
    for data in _accepted(tool_results, CHOICE_TOOL):
        for sid, ids in (data.get("choices") or {}).items():
            if isinstance(ids, list) and ids:
                choices[str(sid).upper()] = [str(i) for i in ids]
        for sid, info in (data.get("details") or {}).items():
            if isinstance(info, dict):
                known[str(sid)] = info
    return choices, known


def background(tool_results: tuple[ToolResult, ...]) -> dict[str, str] | None:
    """The first Wikipedia article a factual_lookup returned in this run (the topic interpreter's one
    definition lookup): {url, title}, or None."""
    for result in tool_results:
        if result.tool != LOOKUP_TOOL:
            continue
        data = _json(result.content)
        if not isinstance(data, dict) or str(data.get("source") or "wikipedia").lower() != "wikipedia":
            continue
        for item in data.get("results") or []:
            url = str(item.get("url") or "") if isinstance(item, dict) else ""
            if url.startswith(("http://", "https://")):
                return {"url": url, "title": " ".join(str(item.get("title") or "").split())}
    return None


def subtopics(plan: dict[str, Any]) -> list[dict[str, Any]]:
    return [{**sub, "reading": reading.get("id", "")} for reading in plan.get("readings") or []
            for sub in reading.get("subtopics") or []]


def _candidates(sub: dict[str, Any]) -> list[dict[str, Any]]:
    return [c for c in sub.get("candidates") or [] if isinstance(c, dict) and c.get("id")]


def _ids_text(ids: list[str]) -> str:
    return ids[0] if len(ids) == 1 else ", ".join(ids[:-1]) + f" and {ids[-1]}"


def resolve(plan: dict[str, Any], choices: dict[str, list[str]],
            partial: bool = False) -> tuple[dict[str, list[str]], list[str], list[str]]:
    """(sources per subtopic, subtopics with none chosen, subtopics given their first candidate sources
    because the plan is built "so far")."""
    final: dict[str, list[str]] = {}
    missing, defaulted = [], []
    for sub in subtopics(plan):
        ids = list(choices.get(sub["id"]) or [])
        if not ids:
            missing.append(sub["id"])
            if partial:
                ids = [c["id"] for c in _candidates(sub)][:DEFAULT_SOURCES]
                if ids:
                    defaulted.append(sub["id"])
        final[sub["id"]] = ids
    return final, missing, defaulted


def _pdf(source_id: str, known: dict[str, dict[str, Any]], plan: dict[str, Any]) -> bool:
    if source_id in known:
        return bool(known[source_id].get("pdf"))
    return any(c["id"] == source_id and c.get("pdf") for sub in subtopics(plan) for c in _candidates(sub))


# --- Calls and suggested URLs ---------------------------------------------------------------------

def assignments(source_id: str, phrase: str, pdf: bool = False) -> list[dict[str, Any]]:
    """The exact tool calls that search one source for a phrase, from its id: a site that offers PDFs
    also gets a search for its PDFs."""
    kind, _, target = source_id.partition(":")
    if kind == "lookup":
        calls = [("factual_lookup", {"query": phrase, "source": target, "max_results": LOOKUP_RESULTS})]
    elif kind == "site":
        calls = [("internet_Search_URL_finder", {"search_term": f"{phrase} site:{target}", "search": "general",
                                                 "max_results": SEARCH_RESULTS})]
        if pdf:
            calls.append(("internet_Search_URL_finder", {"search_term": f"{phrase} filetype:pdf site:{target}",
                                                         "search": "general", "max_results": SEARCH_RESULTS}))
    elif kind == "knowledge":
        calls = [("search_knowledge_branch", {"query": phrase, "knowledge_branch_id": target, "top_k": KNOWLEDGE_RESULTS})]
    else:
        calls = [("internet_Search_URL_finder", {"search_term": phrase, "search": target or "general",
                                                 "max_results": SEARCH_RESULTS})]
    return [{"source": source_id, "tool": name, "args": args} for name, args in calls]


def call_text(call: dict[str, Any]) -> str:
    args = ", ".join(f'{key}="{value}"' if isinstance(value, str) else f"{key}={value}"
                     for key, value in (call.get("args") or {}).items())
    return f"{call.get('tool')}({args})"


def _host(url: str) -> str:
    text = url.split("://", 1)[-1]
    return text.split("/")[0].split(":")[0].lower().removeprefix("www.")


def _excluded(url: str, domains: list[str]) -> bool:
    host = _host(url)
    return any(host == d or host.endswith("." + d) for d in domains)


def suggested_urls(plan: dict[str, Any], final: dict[str, list[str]], known: dict[str, dict[str, Any]],
                   found: dict[str, str] | None = None) -> dict[str, Any]:
    """The plan's suggested URLs, from the chosen sources' search pages (filled with the subtopic's phrase)
    and start pages: {background, urls: [{url, subtopics, source, kind, label}], none: [subtopic id]}.
    A URL serving several subtopics is listed once, with all their ids; at most URLS_PER_SUBTOPIC per
    subtopic and MAX_URLS in all, handed out in turns (every subtopic's first URL, then every second
    one, ...) so the cap never leaves the last subtopics without one."""
    excluded = [str(d) for d in plan.get("exclude_domains") or []]
    order = [sub["id"] for sub in subtopics(plan)]
    wanted: dict[str, list[tuple[str, str, str, dict[str, Any]]]] = {}
    for sub in subtopics(plan):
        pages: list[tuple[str, str, str, dict[str, Any]]] = []
        for source_id in final.get(sub["id"]) or []:
            info = known.get(source_id) or {}
            found_here = []
            if info.get("search_url"):
                found_here.append((str(info["search_url"]).replace("{q}", quote_plus(sub.get("phrase", ""))), "search page"))
            found_here += [(str(url), "start page") for url in info.get("start_urls") or []]
            pages += [(url, kind, source_id, info) for url, kind in found_here
                      if not _excluded(url, excluded) and url not in [p[0] for p in pages]]
        wanted[sub["id"]] = pages[:URLS_PER_SUBTOPIC]
    by_url: dict[str, dict[str, Any]] = {}
    place: dict[str, tuple[int, int]] = {}  # url -> (its first subtopic's position, its rank there)
    for rank in range(URLS_PER_SUBTOPIC):
        for position, sid in enumerate(order):
            if rank >= len(wanted[sid]):
                continue
            url, kind, source_id, info = wanted[sid][rank]
            if url in by_url:
                if sid not in by_url[url]["subtopics"]:
                    by_url[url]["subtopics"].append(sid)
                continue
            if len(by_url) >= MAX_URLS:
                continue
            site = source_id.partition(":")[2] if source_id.startswith("site:") else _host(url)
            label = ", ".join([f"{site} {kind}"] + (["PDF"] if info.get("pdf") else [])
                              + ([] if info.get("checked") else ["not checked"]))
            by_url[url] = {"url": url, "subtopics": [sid], "source": source_id, "kind": kind, "label": label}
            place[url] = (position, rank)
    urls = sorted(by_url.values(), key=lambda item: place[item["url"]])
    for item in urls:
        item["subtopics"].sort(key=order.index)
    served = {sid for item in urls for sid in item["subtopics"]}
    return {"background": found if found and found.get("url") else None, "urls": urls,
            "none": [sid for sid in order if sid not in served]}


def url_lines(urls: dict[str, Any], first_only: bool = False) -> list[str]:
    """The SUGGESTED URLS lines, one URL per line; first_only keeps each subtopic's first URL (for the head)."""
    lines = []
    if urls.get("background"):
        found = urls["background"]
        lines.append(f"Background: {found['url']} (Wikipedia: {found.get('title') or 'the topic'})")
    seen: set[str] = set()
    for item in urls.get("urls") or []:
        if first_only:
            new = [sid for sid in item["subtopics"] if sid not in seen]
            if not new:
                continue
            seen.update(new)
        lines.append(f"{', '.join(item['subtopics'])} {item['url']}   ({item['label']})")
    lines += [f"{sid} none: use its search calls" for sid in urls.get("none") or []]
    return lines


# --- The step -------------------------------------------------------------------------------------

def _flag_text(candidate: dict[str, Any]) -> str:
    marks = (["PDF"] if candidate.get("pdf") else []) + (["URL"] if candidate.get("url") else [])
    return f"{candidate['id']} ({', '.join(marks)})" if marks else candidate["id"]


def brief(tool_results: tuple[ToolResult, ...]) -> str:
    """For the source planner: each subtopic, its candidate sources (with what each offers) and what was
    already chosen."""
    plan = latest_plan(tool_results)
    if plan is None:
        return ""
    choices, _ = chosen(tool_results)
    lines = ["Choose 1 to 3 sources for each subtopic, from its candidates or the whole source list "
             "(PDF: offers free PDFs; URL: gives the Research Squad suggested URLs)."]
    still = []
    for sub in subtopics(plan):
        lines.append(f"{sub['id']} [{sub.get('category', '')}] \"{sub.get('phrase', '')}\"")
        candidates = _candidates(sub)
        lines.append("  candidates: " + " | ".join(_flag_text(c) for c in candidates) if candidates
                     else "  candidates: none in its category; call choose_topic_sources with choices empty")
        done = choices.get(sub["id"]) or []
        if done:
            lines.append("  already chosen: " + ", ".join(done))
        else:
            still.append(sub["id"])
    lines.append(f"Still to choose: {', '.join(still)}." if still else "Still to choose: none; every subtopic has sources.")
    text = "\n".join(lines)
    return text if len(text) <= BRIEF_CHARS else text[:BRIEF_CHARS].rsplit("\n", 1)[0]


def _head(plan: dict[str, Any], subs: list[dict[str, Any]], final: dict[str, list[str]], pdf: dict[str, bool],
          urls: dict[str, Any], title_chars: int, with_urls: bool, missing: list[str], defaulted: list[str]) -> str:
    lines = [f"TOPIC PLAN: {plan.get('topic', '')} | anchor: {plan.get('anchor', '')}"]
    lines.append("Readings: " + "; ".join(f"{r.get('id')} {r.get('text', '')}" for r in plan.get("readings") or []))
    extras = []
    if plan.get("terms"):
        extras.append("Key terms: " + "; ".join(plan["terms"]))
    if plan.get("exclude"):
        extras.append("Exclude: " + "; ".join(plan["exclude"]))
    if extras:
        lines.append(" | ".join(extras))
    if plan.get("exclude_domains"):
        lines.append("Never use: " + ", ".join(plan["exclude_domains"]))
    lines.append(HOW_CALLS)
    for sub in subs:
        lines.append(f"{sub['id']} [{sub.get('category', '')}] \"{sub.get('phrase', '')}\" "
                     f"({sub['reading']}: {sub.get('title', '')[:title_chars]})")
        ids = final.get(sub["id"]) or []
        note = " (its first candidates: none was chosen)" if sub["id"] in defaulted else ""
        lines.append("  search: " + (", ".join(f"{i} (PDF)" if pdf.get(i) else i for i in ids) + note
                                     if ids else "no sources"))
    no_pdf = [sub["id"] for sub in subs if not any(pdf.get(i) for i in final.get(sub["id"]) or [])]
    if no_pdf:
        lines.append("Note for the Research Squad: no PDF source was chosen for " + ", ".join(no_pdf))
    unplanned = [sid for sid in missing if sid not in defaulted]
    if unplanned:
        lines.append("No sources chosen for: " + ", ".join(unplanned))
    if with_urls:
        lines.append(URLS_TITLE + ": each subtopic's first URL; all of them are in Full detail")
        lines += url_lines(urls, first_only=True)
    else:
        lines.append("Suggested URLs: see Full detail.")
    return "\n".join(lines)


def _detail(subs: list[dict[str, Any]], final: dict[str, list[str]], pdf: dict[str, bool],
            known: dict[str, dict[str, Any]], urls: dict[str, Any]) -> str:
    lines = ["--- Full detail ---", "Exact calls for each subtopic:"]
    used: list[str] = []
    for sub in subs:
        lines.append(f"{sub['id']} \"{sub.get('phrase', '')}\"")
        for source_id in final.get(sub["id"]) or []:
            if source_id not in used:
                used.append(source_id)
            for call in assignments(source_id, sub.get("phrase", ""), pdf.get(source_id, False)):
                lines.append(f"- {source_id}: {call_text(call)}")
    lines.append(URLS_TITLE + ":")
    lines += url_lines(urls)
    lines.append("Sources used:")
    for source_id in used:
        info = known.get(source_id) or {}
        marks = (["PDF"] if pdf.get(source_id) else []) + ([f"checked {info['checked']}"] if info.get("checked") else [])
        lines.append(f"- {source_id}: {info.get('about') or 'from the source list'}"
                     + (f" ({'; '.join(marks)})" if marks else ""))
    return "\n".join(lines)


def build(plan: dict[str, Any], tool_results: tuple[ToolResult, ...], partial: bool = False) -> tuple[str, dict[str, int]]:
    """The plan text and its counts. The head is shortened (shorter titles, then no URLs) until it fits."""
    choices, known = chosen(tool_results)
    final, missing, defaulted = resolve(plan, choices, partial)
    subs = subtopics(plan)
    pdf = {i: _pdf(i, known, plan) for ids in final.values() for i in ids}
    urls = suggested_urls(plan, final, known, background(tool_results))
    head = ""
    for title_chars, with_urls in ((60, True), (30, True), (20, True), (20, False)):
        head = _head(plan, subs, final, pdf, urls, title_chars, with_urls, missing, defaulted)
        if len(head) <= HEAD_CHARS:
            break
    if len(head) > HEAD_CHARS:
        head = head[:HEAD_CHARS].rsplit("\n", 1)[0]
    counts = {"readings": len(plan.get("readings") or []), "subtopics": len(subs), "sources": len(pdf),
              "pdf_subtopics": sum(1 for ids in final.values() if any(pdf.get(i) for i in ids)),
              "urls": len(urls["urls"]) + (1 if urls["background"] else 0),
              "missing": len(missing), "defaulted": len(defaulted)}
    return f"{head}\n\n{_detail(subs, final, pdf, known, urls)}", counts


# --- Reading a plan back ---------------------------------------------------------------------------
# The Research Squad receives the plan as text (a run's archived result, a Manager handoff): parse() is
# build()'s inverse. Full detail is authoritative for the subtopics and their calls, since the head may
# be shortened or cut at HEAD_CHARS; the head adds each subtopic's category, reading and title. A head
# without Full detail still parses: its calls are rebuilt with assignments(), as build() made them.

PLAN_TITLE = "TOPIC PLAN:"
DETAIL_TITLE = "--- Full detail ---"
_PLAN_START = re.compile(rf"(?m)^{re.escape(PLAN_TITLE)}")
_HEAD_SUB = re.compile(r'^(S\d+\.\d+) \[([^\]]*)\] "(.*?)" \((R\d+): (.*)\)$')
_HEAD_SEARCH = re.compile(r"^\s+search: (.*)$")
_DETAIL_SUB = re.compile(r'^(S\d+\.\d+) "(.*)"$')
_CALL = re.compile(r"^- (\S+?): (\w+)\((.*)\)$")
_ARG = re.compile(r'(\w+)=(?:"([^"]*)"|([^,\s)]+))')
_URL = re.compile(r"^((?:S\d+\.\d+)(?:, S\d+\.\d+)*) (https?://\S+)\s+\((.*)\)$")
_BACKGROUND = re.compile(r"^Background: (https?://\S+) \(Wikipedia: (.*)\)$")
_SOURCE_ABOUT = re.compile(r"^- (\S+?): (.*)$")
_DEFAULTED = " (its first candidates: none was chosen)"


def _call_args(text: str) -> dict[str, Any]:
    args: dict[str, Any] = {}
    for key, quoted, bare in _ARG.findall(text):
        args[key] = quoted if not bare else (int(bare) if bare.isdigit() else bare)
    return args


def _url_line(line: str, plan: dict[str, Any]) -> bool:
    """Read one SUGGESTED URLS line into plan["urls"] / plan["background"]; False when it is not one."""
    found = _BACKGROUND.match(line)
    if found:
        plan["background"] = {"url": found.group(1), "title": found.group(2)}
        return True
    found = _URL.match(line)
    if found:
        url = found.group(2)
        ids = found.group(1).split(", ")
        known = next((item for item in plan["urls"] if item["url"] == url), None)
        if known is None:
            plan["urls"].append({"url": url, "subtopics": ids, "label": found.group(3)})
        else:
            known["subtopics"] += [sid for sid in ids if sid not in known["subtopics"]]
        return True
    return False


def _head_lines(lines: list[str], plan: dict[str, Any], head: dict[str, dict[str, Any]]) -> None:
    current = None
    in_urls = False
    for line in lines:
        if line.startswith(PLAN_TITLE):
            topic, _, anchor = line[len(PLAN_TITLE):].partition(" | anchor: ")
            plan["topic"], plan["anchor"] = topic.strip(), anchor.strip()
        elif line.startswith("Readings: "):
            for part in re.split(r";\s(?=R\d+\s)", line[len("Readings: "):]):
                rid, _, text = part.strip().partition(" ")
                if re.fullmatch(r"R\d+", rid):
                    plan["readings"].append({"id": rid, "text": text.strip()})
        elif line.startswith(("Key terms: ", "Exclude: ")):
            for part in line.split(" | "):
                name, _, values = part.partition(": ")
                key = "terms" if name == "Key terms" else "exclude" if name == "Exclude" else ""
                if key:
                    plan[key] = [value.strip() for value in values.split("; ") if value.strip()]
        elif line.startswith("Never use: "):
            plan["never_use"] = [d.strip() for d in line[len("Never use: "):].split(",") if d.strip()]
        elif line.startswith("SUGGESTED URLS"):
            in_urls = True
        elif in_urls and _url_line(line, plan):
            continue
        elif _HEAD_SUB.match(line):
            sid, category, phrase, reading, title = _HEAD_SUB.match(line).groups()
            current = head.setdefault(sid, {"id": sid})
            current.update({"category": category, "phrase": phrase, "reading": reading, "title": title})
        elif current is not None and _HEAD_SEARCH.match(line):
            text = _HEAD_SEARCH.match(line).group(1).replace(_DEFAULTED, "").strip()
            ids = [] if text == "no sources" else [part.strip() for part in text.split(", ") if part.strip()]
            current["sources"] = [i.removesuffix(" (PDF)") for i in ids]
            current["pdf"] = [i.removesuffix(" (PDF)") for i in ids if i.endswith(" (PDF)")]


def _detail_lines(lines: list[str], plan: dict[str, Any], detail: dict[str, dict[str, Any]]) -> None:
    section, current = "", None
    for line in lines:
        if line.startswith("Exact calls for each subtopic"):
            section = "calls"
        elif line.startswith("SUGGESTED URLS"):
            section = "urls"
        elif line.startswith("Sources used:"):
            section = "sources"
        elif section == "calls" and _DETAIL_SUB.match(line):
            sid, phrase = _DETAIL_SUB.match(line).groups()
            current = detail.setdefault(sid, {"id": sid, "phrase": phrase, "calls": []})
        elif section == "calls" and current is not None and _CALL.match(line):
            source, tool, args = _CALL.match(line).groups()
            current["calls"].append({"source": source, "tool": tool, "args": _call_args(args),
                                     "text": f"{tool}({args})"})
        elif section == "urls":
            _url_line(line, plan)
        elif section == "sources" and _SOURCE_ABOUT.match(line):
            source, about = _SOURCE_ABOUT.match(line).groups()
            plan["about"][source] = about


def parse(text: Any) -> dict[str, Any] | None:
    """A TOPIC PLAN text (build()'s output) as data, or None when the text holds no plan:
    {topic, anchor, readings:[{id, text}], terms, exclude, never_use, background:{url, title}|None,
     urls:[{url, subtopics, label}], about:{source id: what it is},
     subtopics:[{id, reading, category, phrase, title, sources, pdf, calls:[{source, tool, args, text}],
                 urls:[{url, label}]}]}"""
    found = _PLAN_START.search(str(text or ""))  # at a line's start: a Markdown summary of a plan is not one
    if found is None:
        return None
    head_text, _, detail_text = str(text)[found.start():].partition(DETAIL_TITLE)
    plan: dict[str, Any] = {"topic": "", "anchor": "", "readings": [], "terms": [], "exclude": [], "never_use": [],
                            "background": None, "urls": [], "about": {}, "subtopics": []}
    head: dict[str, dict[str, Any]] = {}
    detail: dict[str, dict[str, Any]] = {}
    _head_lines(head_text.splitlines(), plan, head)
    head_urls = plan["urls"]
    plan["urls"] = []
    _detail_lines(detail_text.splitlines(), plan, detail)
    if not plan["urls"]:  # no Full detail (a cut text): the head's first URL of each subtopic
        plan["urls"] = head_urls
    for sid in list(detail) + [sid for sid in head if sid not in detail]:
        sub = {"id": sid, "reading": "", "category": "", "phrase": "", "title": "", "sources": [], "pdf": [],
               "calls": [], **head.get(sid, {}), **detail.get(sid, {})}
        sub["phrase"] = (detail.get(sid) or {}).get("phrase") or (head.get(sid) or {}).get("phrase", "")
        if not sub["sources"]:
            sub["sources"] = list(dict.fromkeys(call["source"] for call in sub["calls"]))
        if not sub["calls"]:
            sub["calls"] = [{**call, "text": call_text(call)} for source in sub["sources"]
                            for call in assignments(source, sub["phrase"], source in sub["pdf"])]
        sub["urls"] = [{"url": item["url"], "label": item["label"]} for item in plan["urls"] if sid in item["subtopics"]]
        plan["subtopics"].append(sub)
    return plan if plan["subtopics"] else None


def run(step: StepInput) -> StepOutput:
    plan = latest_plan(step.tool_results)
    if plan is None:
        return StepOutput(False, "No accepted breakdown was recorded in this run: check_topic_breakdown never returned "
                                 "ok: true. Send subtopic-planner-agent the task: 'Break each reading into subtopics.'")
    partial = PARTIAL_WORDS in " ".join(str(step.task or "").lower().split())
    choices, _ = chosen(step.tool_results)
    _, missing, _ = resolve(plan, choices)
    if missing and not partial:
        return StepOutput(False, f"{len(missing)} subtopic{'s have' if len(missing) != 1 else ' has'} no sources chosen: "
                                 f"{', '.join(missing)}. Send source-planner-agent the task: 'Choose sources for "
                                 f"{_ids_text(missing)}.' If it was already sent that task, send this step the task: "
                                 "'Build the topic plan with the sources chosen so far.'")
    text, counts = build(plan, step.tool_results, partial)
    message = (f"Built the topic plan in code from this run's accepted breakdown and source choices: "
               f"{counts['readings']} reading{'s' if counts['readings'] != 1 else ''}, {counts['subtopics']} subtopics, "
               f"{counts['sources']} sources ({counts['pdf_subtopics']} subtopics with a PDF source), "
               f"{counts['urls']} suggested URL{'s' if counts['urls'] != 1 else ''}")
    if counts["defaulted"]:
        message += (f"; {counts['defaulted']} subtopic{'s' if counts['defaulted'] != 1 else ''} got their first "
                    "candidate sources because none was chosen")
    return StepOutput(True, message + ".", text)
