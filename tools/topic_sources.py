"""Topic Explorer's tools: check a topic's readings, check its breakdown, and check where each subtopic
will be searched. None of them searches: Topic Explorer only plans (the Research Squad searches).

A research topic is interpreted into readings (what the request could mean), each reading is broken
into subtopics with a category and a search phrase, and each subtopic gets 1 to 3 sources chosen
from the source list. The rules are checked in code, so a model never picks a source that is not on
the list, and code (never a model) turns each choice into exact tool calls and suggested URLs
(orchestration lessons 8 and 10).

The source list is the editable file tools/data/topic_sources.json:

- "categories": {name: description}.
- "sources": the list, in order of preference within each category. Types: search (an
  internet_Search_URL_finder mode), lookup (a factual_lookup database), site (a domain, searched as
  "<phrase> site:<domain>") and knowledge (a knowledge branch id). An entry may carry search_url
  (the site's own search page, with {q} for the phrase) and start_urls (fixed pages); they become the
  plan's suggested URLs. "checked" is the date a live check read those URLs.
- "remove": source ids to leave out. "exclude_domains": domains never suggested.

The web tools' own search modes and databases (read from tools/web_tools.py, so the list never drifts
from them) are always known; an entry with a built-in id gives it categories and URLs. A file that
cannot be read falls back to the built-in categories. Keys starting with "_" are notes and ignored.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from core_engine.interface_core_engine import tool

CATALOG_PATH = Path(__file__).resolve().parent / "data" / "topic_sources.json"

MAX_READINGS = 3
MAX_SUBS_PER_READING = 3
MAX_SUBTOPICS = 8
PHRASE_WORDS = (3, 7)
ANCHOR_WORDS = 4
CANDIDATES_PER_SUBTOPIC = 5     # sources offered to the source planner for each subtopic
SOURCES_PER_SUBTOPIC = (1, 3)   # sources it may choose for each subtopic
MAX_START_URLS = 3

TYPES = ("search", "lookup", "site", "knowledge")
FLAG_WORDS = ("pdf", "url", "pdf/url")
# The search modes internet_Search_URL_finder takes besides its site groups.
EXTRA_MODES = ("general",)
# factual_lookup databases whose results link to free PDFs.
PDF_LOOKUPS = ("worldbank_reports", "ntrs", "arxiv", "pmc")
LOOKUP_ABOUT = {
    "wikipedia": "Wikipedia article intros",
    "wikidata": "Wikidata structured facts (dates, population, capital)",
    "scholar": "OpenAlex research papers with abstracts",
    "arxiv": "arXiv science preprints",
    "pubmed": "PubMed medical abstracts",
    "pmc": "PubMed Central free full-text papers",
    "worldbank": "World Bank country statistics (needs an indicator and a country)",
    "worldbank_reports": "World Bank economic and policy reports",
    "ntrs": "NASA technical reports",
    "edgar": "SEC company filings (10-K, 10-Q, 8-K)",
    "books": "Open Library books",
    "news": "AP and Reuters news, else GDELT",
}

# Used only when tools/data/topic_sources.json cannot be read: each category, what it covers and its
# sources in order of preference.
CATEGORIES: dict[str, tuple[str, list[str]]] = {
    "general": ("broad web coverage: guides, overviews, company and organisation pages",
                ["search:general", "search:factual"]),
    "reference": ("definitions and background: what a term means, its history",
                  ["lookup:wikipedia", "search:reference"]),
    "news": ("recent developments, announcements, current events", ["lookup:news", "search:news"]),
    "academic": ("research papers and studies in any field", ["lookup:scholar", "lookup:arxiv"]),
    "science": ("science and technology research, preprints", ["lookup:arxiv", "search:science"]),
    "health": ("medicine, biology, psychology, wellbeing", ["lookup:pmc", "lookup:pubmed"]),
    "economics": ("development, policy, jobs and labour, trade, poverty",
                  ["lookup:worldbank_reports", "search:data"]),
    "statistics": ("figures, market sizes, data sets, demographics, official statistics",
                   ["search:data", "search:general"]),
    "business": ("markets, industries, services, pricing, competitors", ["search:general", "lookup:news"]),
    "companies": ("named companies: annual reports and filings", ["lookup:edgar", "search:news"]),
    "engineering": ("space, aerospace and engineering reports", ["lookup:ntrs", "search:science"]),
    "books": ("books and monographs", ["lookup:books", "lookup:scholar"]),
}

READINGS_FORMAT = f"""TOPIC: <the topic with its spelling corrected>
ANCHOR: <the topic's core term, in words from the topic, 1-{ANCHOR_WORDS} words>
READING 1: <one thing the topic could mean>
READING 2: <another thing it could mean, only when the topic is ambiguous>
TERMS: <other names for the ANCHOR, separated by ;>
EXCLUDE: <meanings the topic does not have, separated by ;>
At most {MAX_READINGS} readings."""

BREAKDOWN_FORMAT = f"""TOPIC: <the topic with its spelling corrected>
ANCHOR: <the topic's core term, in words from the topic, 1-{ANCHOR_WORDS} words>
READING 1: <one thing the topic could mean>
SUB 1.1: <subtopic> | <category> | <search phrase, {PHRASE_WORDS[0]}-{PHRASE_WORDS[1]} words, containing the ANCHOR>
SUB 1.2: <subtopic> | <category> | <search phrase>
READING 2: <another thing the topic could mean>
SUB 2.1: <subtopic> | <category> | <search phrase>
TERMS: <other names for the ANCHOR, separated by ;>
EXCLUDE: <meanings the topic does not have, separated by ;>
At most {MAX_READINGS} readings, {MAX_SUBS_PER_READING} SUB lines per reading and {MAX_SUBTOPICS} SUB lines in all."""

CHOICES_FORMAT = (f"One line per subtopic: S1.1: <source id>, <source id>. {SOURCES_PER_SUBTOPIC[0]} to "
                  f"{SOURCES_PER_SUBTOPIC[1]} source ids per subtopic, each one from the source list.")

_LINE = re.compile(
    r"^\s*(?:[-*>#]+\s*)*\**\s*(ANCHOR|TOPIC|READING|SUBTOPIC|SUB|TERMS|EXCLUDE)\b\s*"
    r"([0-9]+(?:\.[0-9]+)?)?\s*\**\s*:\s*\**\s*(.*?)\s*\**\s*$",
    re.IGNORECASE,
)
_CHOICE = re.compile(r"^\s*(?:[-*>#]+\s*)*\**\s*(S\s*[0-9]+\.[0-9]+)\s*\**\s*[:=\-–]\s*(.*?)\s*$", re.IGNORECASE)


# --- The source list ------------------------------------------------------------------------------

def _web():
    # Imported when first used, not at load time: the tool catalog loads tools/*.py files itself, and
    # importing web_tools here first would register its tools twice.
    from tools import web_tools

    return web_tools


def category_key(name: Any) -> str:
    return re.sub(r"[\s\-]+", "_", str(name or "").strip().lower())


def domain_of(value: Any) -> str:
    text = str(value or "").strip().lower()
    text = re.sub(r"^[a-z]+://", "", text)
    return text.split("/")[0].split(":")[0].removeprefix("www.")


def builtin_sources() -> dict[str, dict[str, Any]]:
    """The web tools' own search modes and lookup databases, as list entries."""
    web = _web()
    sources: dict[str, dict[str, Any]] = {}
    for mode in [*web.FACTUAL_SOURCES, *EXTRA_MODES]:
        domains = web.FACTUAL_SOURCES.get(mode)
        about = f"web search on {', '.join(domains)}" if domains else "web search on the whole web"
        sources[f"search:{mode}"] = {"id": f"search:{mode}", "type": "search", "mode": mode, "pdf": False,
                                     "about": about, "builtin": True}
    for name in web._LOOKUPS:
        sources[f"lookup:{name}"] = {"id": f"lookup:{name}", "type": "lookup", "source": name,
                                     "pdf": name in PDF_LOOKUPS, "about": LOOKUP_ABOUT.get(name, name),
                                     "builtin": True}
    return sources


def _url(value: Any) -> str:
    text = str(value or "").strip()
    return text if re.match(r"^https?://[^\s/]+\.[^\s]+$", text) else ""


def _entry(raw: Any, sources: dict[str, dict[str, Any]]) -> tuple[dict[str, Any] | None, list[str]]:
    """One "sources" entry checked and completed: (entry, problems). A bad URL is dropped with a
    problem; a bad entry is None."""
    if not isinstance(raw, dict):
        return None, [f"a source must be an object, not {raw!r}"]
    identifier = str(raw.get("id") or "").strip().lower()
    base = sources.get(identifier, {})  # a built-in id keeps its own fields
    kind = str(raw.get("type") or base.get("type") or "").strip().lower()
    name = identifier or json.dumps(raw)[:60]
    if kind not in TYPES:
        return None, [f"source {name}: type must be one of {', '.join(TYPES)}"]
    entry: dict[str, Any] = {"type": kind, "pdf": bool(raw.get("pdf", base.get("pdf", False))),
                             "about": str(raw.get("about") or raw.get("note") or base.get("about") or "")}
    web = _web()
    if kind == "search":
        mode = str(raw.get("mode") or base.get("mode") or "").strip().lower()
        if mode not in web.FACTUAL_SOURCES and mode not in EXTRA_MODES:
            return None, [f"source {name}: mode must be one of {', '.join([*web.FACTUAL_SOURCES, *EXTRA_MODES])}"]
        entry["mode"], key = mode, mode
    elif kind == "lookup":
        source = str(raw.get("source") or base.get("source") or "").strip().lower()
        if source not in web._LOOKUPS:
            return None, [f"source {name}: source must be one of {', '.join(web._LOOKUPS)}"]
        entry["source"], key = source, source
    elif kind == "site":
        domain = domain_of(raw.get("domain") or base.get("domain") or identifier.removeprefix("site:"))
        if not domain or "." not in domain:
            return None, [f"source {name}: give the site's domain, for example example.org"]
        entry["domain"], key = domain, domain
    else:
        branch = str(raw.get("branch") or raw.get("knowledge_branch_id") or base.get("branch") or "").strip()
        if not branch:
            return None, [f"source {name}: give the knowledge branch id as branch"]
        entry["branch"], key = branch, branch
    entry["id"] = identifier or f"{kind}:{key}"
    if not entry["about"]:
        entry["about"] = f"{entry.get('domain') or entry.get('branch') or key} ({kind})"
    problems = []
    search_url = str(raw.get("search_url") or "").strip()
    if search_url:
        if _url(search_url) and "{q}" in search_url:
            entry["search_url"] = search_url
        else:
            problems.append(f"source {entry['id']}: search_url must be an http(s) address with {{q}} where the phrase "
                            "goes; it was left out")
    starts = raw.get("start_urls") or []
    starts = [starts] if isinstance(starts, str) else starts if isinstance(starts, list) else []
    good = [_url(u) for u in starts if _url(u)]
    if len(good) < len(starts):
        problems.append(f"source {entry['id']}: start_urls must be http(s) addresses; the others were left out")
    if good:
        entry["start_urls"] = good[:MAX_START_URLS]
    if raw.get("checked"):
        entry["checked"] = str(raw["checked"])
    if raw.get("scrape"):
        entry["scrape"] = str(raw["scrape"])
    return entry, problems


def _fallback(sources: dict[str, dict[str, Any]], notes: list[str]) -> dict[str, Any]:
    categories = {name: {"about": about, "sources": [s for s in ids if s in sources]}
                  for name, (about, ids) in CATEGORIES.items()}
    return {"sources": sources, "categories": {k: v for k, v in categories.items() if v["sources"]},
            "exclude_domains": [], "notes": notes}


def load_catalog(path: Path | None = None) -> dict[str, Any]:
    """The source list: {sources: {id: entry}, categories: {name: {about, sources: [id]}},
    exclude_domains: [str], notes: [str]}."""
    sources = builtin_sources()
    path = CATALOG_PATH if path is None else path
    if not path.is_file():
        return _fallback(sources, [f"{path.name} was not found; the built-in sources are used."])
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return _fallback(sources, [f"{path.name} could not be read ({exc}); the built-in sources are used."])
    if not isinstance(data, dict):
        return _fallback(sources, [f"{path.name} must hold a JSON object; the built-in sources are used."])
    notes: list[str] = []
    excluded = []
    for domain in data.get("exclude_domains") or []:
        domain = domain_of(domain)
        if domain and domain not in excluded:
            excluded.append(domain)
    categories: dict[str, dict[str, Any]] = {}
    listed: dict[str, list[str]] = {}
    for name, value in (data.get("categories") or {}).items():
        if str(name).startswith("_"):
            continue
        key = category_key(name)
        # {name: "what it covers"}, or {name: {"about": ..., "sources": [ids, in order of preference]}}
        about = value.get("about", "") if isinstance(value, dict) else value
        categories[key] = {"about": str(about), "sources": []}
        if isinstance(value, dict):
            listed[key] = [str(i).strip().lower() for i in value.get("sources") or []]
    entries = []
    for raw in [*(data.get("sources") or []), *(data.get("add") or [])]:
        entry, problems = _entry(raw, sources)
        notes += [f"{path.name}: {problem}." for problem in problems]
        if entry is None:
            continue
        if entry.get("domain") and any(entry["domain"] == d or entry["domain"].endswith("." + d) for d in excluded):
            excluded_ids = entry["id"]
            for key in listed:
                listed[key] = [i for i in listed[key] if i != excluded_ids]
            continue
        sources[entry["id"]] = entry
        entries.append((entry, raw))
    for key, ids in listed.items():
        for identifier in ids:
            if identifier not in sources:
                notes.append(f"{path.name}: category {key} lists {identifier!r}, which is not a source; it was ignored.")
            elif identifier not in categories[key]["sources"]:
                categories[key]["sources"].append(identifier)
    for entry, raw in entries:
        for name in raw.get("categories") or []:
            key = category_key(name)
            if not key:
                continue
            group = categories.setdefault(key, {"about": "", "sources": []})
            if entry["id"] not in group["sources"]:
                group["sources"].append(entry["id"])
    for identifier in data.get("remove") or []:
        identifier = str(identifier).strip().lower()
        if identifier not in sources:
            notes.append(f"{path.name}: remove {identifier!r} names no source; it was ignored.")
            continue
        sources.pop(identifier)
        for group in categories.values():
            group["sources"] = [s for s in group["sources"] if s != identifier]
    categories = {name: group for name, group in categories.items() if group["sources"]}
    if not categories:
        return _fallback(sources, [*notes, f"{path.name} gives no category with sources; the built-in sources are used."])
    return {"sources": sources, "categories": categories, "exclude_domains": excluded, "notes": notes}


def flags(entry: dict[str, Any]) -> str:
    """'PDF, URL': what a source offers, for the source planner."""
    marks = (["PDF"] if entry.get("pdf") else []) + (["URL"] if entry.get("search_url") or entry.get("start_urls") else [])
    return ", ".join(marks)


def candidate(entry: dict[str, Any]) -> dict[str, Any]:
    """A source as a breakdown's subtopic lists it: {id, pdf, url}."""
    return {"id": entry["id"], "pdf": bool(entry.get("pdf")), "url": bool(entry.get("search_url") or entry.get("start_urls"))}


def details(entry: dict[str, Any]) -> dict[str, Any]:
    """What Build topic plan needs to know about a chosen source (it reads only the tools' results):
    {about, pdf, search_url?, start_urls?, checked?}."""
    out: dict[str, Any] = {"about": entry.get("about", ""), "pdf": bool(entry.get("pdf"))}
    for key in ("search_url", "start_urls", "checked"):
        if entry.get(key):
            out[key] = entry[key]
    return out


# --- Reading the model's lines --------------------------------------------------------------------

def _as_text(value: Any) -> str:
    """The lines as text, also when a model passed JSON (a list of lines, or {"ANCHOR": ...})."""
    if isinstance(value, str):
        text = value.strip()
        if text[:1] in "[{":
            try:
                return _as_text(json.loads(text))
            except json.JSONDecodeError:
                pass
        return value
    if isinstance(value, list):
        return "\n".join(_as_text(item) for item in value)
    if isinstance(value, dict):
        for key in ("breakdown", "readings", "choices", "text", "lines"):
            if key in value and len(value) <= 2:
                return _as_text(value[key])
        return "\n".join(f"{key}: {_as_text(item)}" if not isinstance(item, (list, dict))
                         else f"{key}: {', '.join(map(str, item))}" if isinstance(item, list) and key[:1].upper() == "S"
                         else _as_text(item)
                         for key, item in value.items())
    return "" if value is None else str(value)


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", str(text or "").lower())


def _fold(text: str) -> str:
    return " ".join(_words(text))


def _stem(word: str) -> str:
    """A long word's first six letters, so 'consultation' matches 'consulting' and 'batteries' 'battery'."""
    return word[:6] if len(word) > 6 else word


def _contains(phrase: str, term: str) -> bool:
    """The phrase holds the term: its words in order, or each of its longer words (by its stem) as a word start."""
    folded, wanted = _fold(phrase), _fold(term)
    if not wanted:
        return False
    if f" {wanted} " in f" {folded} ":
        return True
    words = _words(phrase)
    significant = [w for w in _words(term) if len(w) >= 3] or _words(term)
    return all(any(word.startswith(_stem(w)) for word in words) for w in significant)


def _from_topic(anchor: str, topic: str) -> bool:
    """At least one of the anchor's words is in the topic (a misspelt topic word still counts)."""
    topic_words = _words(topic)
    anchor_words = [w for w in _words(anchor) if len(w) >= 3] or _words(anchor)
    return any(t == w or (len(w) >= 4 and len(t) >= 4 and (t.startswith(w[:4]) or w.startswith(t[:4])))
               for w in anchor_words for t in topic_words)


def _split_list(text: str) -> list[str]:
    return [part.strip() for part in re.split(r"[;,]", text or "") if part.strip()]


def _parse(text: str) -> tuple[dict[str, Any], list[str]]:
    """The lines TOPIC, ANCHOR, READING n, SUB n.m, TERMS and EXCLUDE: (parsed, problems)."""
    problems: list[str] = []
    parsed: dict[str, Any] = {"topic": "", "anchor": "", "terms": [], "exclude": [], "readings": []}
    numbers: dict[str, dict[str, Any]] = {}
    for line in str(text or "").splitlines():
        match = _LINE.match(line)
        if not match:
            continue
        key, number, value = match.group(1).upper(), match.group(2) or "", match.group(3).strip()
        if key == "ANCHOR":
            parsed["anchor"] = value.strip("\"'")
        elif key == "TOPIC":
            parsed["topic"] = " ".join(value.strip("\"'").split())
        elif key == "TERMS":
            parsed["terms"] += _split_list(value)
        elif key == "EXCLUDE":
            parsed["exclude"] += _split_list(value)
        elif key == "READING":
            reading = {"text": value, "label": f"READING {number}".strip(), "subtopics": []}
            parsed["readings"].append(reading)
            if number:
                numbers[number.split(".")[0]] = reading
        else:
            label = f"SUB {number}".strip()
            owner = numbers.get(number.split(".")[0]) if number else None
            owner = owner or (parsed["readings"][-1] if parsed["readings"] else None)
            if owner is None:
                problems.append(f"{label} comes before any READING line: write READING 1 first.")
                continue
            parts = [part.strip().strip("\"'") for part in value.split("|")]
            if len(parts) != 3 or not all(parts):
                problems.append(f"{label} must have three parts separated by |: subtopic | category | search phrase.")
                continue
            owner["subtopics"].append({"label": label, "title": parts[0], "category": parts[1], "phrase": parts[2]})
    return parsed, problems


def _check_head(topic: str, parsed: dict[str, Any], problems: list[str]) -> str:
    """The rules for the topic, ANCHOR and readings; returns the topic to show (the corrected one)."""
    original = " ".join(str(topic or "").split())
    shown = parsed["topic"] or original
    if not original and not shown:
        problems.append("Give the topic: the user's request, word for word, as topic.")
    if not parsed["readings"] and not problems:
        problems.append("No READING lines were found. Write the lines in the format shown.")
    anchor = parsed["anchor"]
    if not anchor:
        problems.append("Write the ANCHOR line: the topic's core term, in words from the topic.")
    elif len(_words(anchor)) > ANCHOR_WORDS:
        problems.append(f"ANCHOR '{anchor}' has {len(_words(anchor))} words; use 1 to {ANCHOR_WORDS}.")
    elif shown and not (_from_topic(anchor, original) or _from_topic(anchor, shown)):
        problems.append(f"ANCHOR '{anchor}' must be the topic's core term, in words from the topic '{original or shown}'.")
    if len(parsed["readings"]) > MAX_READINGS:
        problems.append(f"There are {len(parsed['readings'])} readings; use at most {MAX_READINGS}. Merge the closest ones.")
    for reading in parsed["readings"]:
        if len(_words(reading["text"])) < 2:
            problems.append(f"{reading['label']} must say in a few words what the topic could mean.")
    return shown


def check_readings(topic: str, text: str) -> tuple[dict[str, Any], list[str]]:
    """Parse and check an interpretation: (interpretation, problems). SUB lines are ignored."""
    parsed, problems = _parse(text)
    problems = [p for p in problems if not p.startswith("SUB")]
    shown = _check_head(topic, parsed, problems)
    interpretation = {"topic": shown, "anchor": parsed["anchor"], "terms": parsed["terms"],
                      "exclude": parsed["exclude"],
                      "readings": [{"id": f"R{r}", "text": reading["text"]}
                                   for r, reading in enumerate(parsed["readings"], start=1)]}
    return interpretation, problems


def check_breakdown(topic: str, text: str, catalog: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """Parse and check a breakdown: (plan, problems). The plan's ids (R1, S1.1) are given in code, and
    each subtopic gets its category's candidate sources from the list."""
    parsed, problems = _parse(text)
    shown = _check_head(topic, parsed, problems)
    anchor, terms = parsed["anchor"], parsed["terms"]
    categories = catalog["categories"]
    allowed = ", ".join(categories)
    seen: dict[str, str] = {}
    total = 0
    for reading in parsed["readings"]:
        subs = reading["subtopics"]
        total += len(subs)
        if not subs:
            problems.append(f"{reading['label']} has no SUB lines: give it 1 to {MAX_SUBS_PER_READING}.")
        elif len(subs) > MAX_SUBS_PER_READING:
            problems.append(f"{reading['label']} has {len(subs)} SUB lines; use at most {MAX_SUBS_PER_READING}.")
        for sub in subs:
            label, phrase = sub["label"], sub["phrase"]
            key = category_key(sub["category"])
            if key not in categories:
                problems.append(f"{label}: category '{sub['category']}' is not in the source list. Use one of: {allowed}.")
            sub["category"] = key
            count = len(phrase.split())
            if not PHRASE_WORDS[0] <= count <= PHRASE_WORDS[1]:
                problems.append(f"{label}: the search phrase '{phrase}' has {count} word{'s' if count != 1 else ''}; use "
                                f"{PHRASE_WORDS[0]} to {PHRASE_WORDS[1]}.")
            if anchor and not any(_contains(phrase, term) for term in [anchor, *terms]):
                problems.append(f"{label}: the search phrase '{phrase}' must contain the ANCHOR '{anchor}' (or a "
                                "TERMS entry), so every search stays on the topic.")
            folded = _fold(phrase)
            if folded in seen:
                problems.append(f"{label} repeats the search phrase of {seen[folded]}; give each subtopic its own phrase.")
            else:
                seen[folded] = label
    if total > MAX_SUBTOPICS:
        problems.append(f"There are {total} SUB lines; use at most {MAX_SUBTOPICS} in all.")
    plan: dict[str, Any] = {"topic": shown, "anchor": anchor, "terms": terms, "exclude": parsed["exclude"],
                            "exclude_domains": catalog["exclude_domains"], "readings": []}
    for r, reading in enumerate(parsed["readings"], start=1):
        subtopics = []
        for s, sub in enumerate(reading["subtopics"], start=1):
            subtopics.append({"id": f"S{r}.{s}", "title": sub["title"], "category": sub["category"],
                              "phrase": " ".join(sub["phrase"].split()),
                              "candidates": [candidate(catalog["sources"][i]) for i in
                                             categories.get(sub["category"], {}).get("sources", [])[:CANDIDATES_PER_SUBTOPIC]]})
        plan["readings"].append({"id": f"R{r}", "text": reading["text"], "subtopics": subtopics})
    return plan, problems


def _source_id(token: str, sources: dict[str, dict[str, Any]]) -> str:
    """A model's source id as the list spells it: 'who.int' and 'site:www.who.int' are 'site:who.int'."""
    word = token.strip().strip("\"'`()[]{}.,").lower()
    if word in sources:
        return word
    kind, _, rest = word.partition(":")
    if kind == "site" or not rest:
        domain = domain_of(rest if kind == "site" else word)
        if f"site:{domain}" in sources:
            return f"site:{domain}"
    return word


def check_choices(text: str, catalog: dict[str, Any]) -> tuple[dict[str, list[str]], list[str]]:
    """Parse and check the source planner's lines: ({subtopic id: [source id]}, problems)."""
    sources = catalog["sources"]
    choices: dict[str, list[str]] = {}
    problems: list[str] = []
    for line in str(text or "").splitlines():
        match = _CHOICE.match(line)
        if not match:
            continue
        sid = re.sub(r"\s+", "", match.group(1)).upper()
        # The flags a model may copy from its brief ("site:who.int (PDF, URL)") are not ids.
        tokens = [t for t in re.split(r"[,;|\s]+", match.group(2))
                  if t.strip("\"'`()[]{}.,") and t.strip("\"'`()[]{}.,").lower() not in FLAG_WORDS]
        ids: list[str] = []
        for token in tokens:
            identifier = _source_id(token, sources)
            if identifier not in sources:
                problems.append(f"{sid}: '{token}' is not in the source list. Use the ids your brief lists for {sid}, "
                                "or call choose_topic_sources with choices empty to see the whole list.")
            elif identifier not in ids:
                ids.append(identifier)
        if sid in choices:
            problems.append(f"{sid} is given twice; give each subtopic one line.")
            continue
        if not tokens:
            problems.append(f"{sid} has no sources: give {SOURCES_PER_SUBTOPIC[0]} to {SOURCES_PER_SUBTOPIC[1]}.")
        elif len(ids) > SOURCES_PER_SUBTOPIC[1]:
            problems.append(f"{sid} has {len(ids)} sources; choose at most {SOURCES_PER_SUBTOPIC[1]}.")
        choices[sid] = ids
    if not choices and not problems:
        problems.append("No choice lines were found. " + CHOICES_FORMAT)
    if len(choices) > MAX_SUBTOPICS:
        problems.append(f"There are {len(choices)} choice lines; a plan has at most {MAX_SUBTOPICS} subtopics.")
    return choices, problems


def _category_list(catalog: dict[str, Any]) -> list[dict[str, Any]]:
    return [{"id": name, "about": group["about"]} for name, group in catalog["categories"].items()]


def _source_list(catalog: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for name, group in catalog["categories"].items():
        out.append({"category": name, "sources": [
            f"{sid} ({flags(catalog['sources'][sid])})" if flags(catalog["sources"][sid]) else sid
            for sid in group["sources"]]})
    return out


def _unpack(first: Any, names: tuple[str, ...]) -> dict[str, Any] | None:
    """All arguments sent as one JSON text in the first argument, as a model sometimes does."""
    if isinstance(first, dict):
        data = first
    elif isinstance(first, str) and first.strip().startswith("{"):
        try:
            data = json.loads(first)
        except json.JSONDecodeError:
            return None
    else:
        return None
    return data if isinstance(data, dict) and any(name in data for name in names) else None


# --- The tools ------------------------------------------------------------------------------------

@tool
def check_topic_readings(topic: str, readings: str = "") -> str:
    """Check a research topic's interpretation: its ANCHOR, every READING it could have, TERMS and EXCLUDE.

    topic: the user's request, word for word. readings: the lines TOPIC, ANCHOR, READING n, TERMS and
    EXCLUDE; leave it empty to get the format. ok is true only when every rule holds; otherwise
    problems says what to fix. It does not search. Returns JSON: {ok, topic, problems?: [str],
    format?, interpretation?, next}.
    """
    data = _unpack(topic, ("topic", "readings"))
    if data is not None:
        topic, readings = data.get("topic") or "", data.get("readings") or readings
    text = _as_text(readings)
    out: dict[str, Any] = {"ok": False, "topic": " ".join(str(topic or "").split())}
    if not text.strip():
        out.update(problems=["No readings were given yet."], format=READINGS_FORMAT,
                   next="Write the lines in this format and call check_topic_readings again with topic and readings.")
        return json.dumps(out, ensure_ascii=False)
    interpretation, problems = check_readings(str(topic or ""), text)
    if problems:
        out.update(problems=problems, format=READINGS_FORMAT,
                   next="Fix every problem listed and call check_topic_readings again with all the corrected lines.")
        return json.dumps(out, ensure_ascii=False)
    count = len(interpretation["readings"])
    out.update(ok=True, interpretation=interpretation,
               next=(f"The interpretation is accepted: {count} reading{'s' if count != 1 else ''}. Now reply with the "
                     "lines exactly as you passed them, and nothing else."))
    return json.dumps(out, ensure_ascii=False)


@tool
def check_topic_breakdown(topic: str, breakdown: str = "") -> str:
    """Check a research topic's breakdown into subtopics, each with a category and a search phrase.

    topic: the user's request, word for word. breakdown: the lines TOPIC, ANCHOR, READING n, SUB n.m
    (subtopic | category | search phrase), TERMS and EXCLUDE; leave it empty to get the categories and
    the format. The categories come from the source list (tools/data/topic_sources.json). ok is true
    only when every rule holds; otherwise problems says what to fix. It does not search. Returns JSON:
    {ok, topic, problems?: [str], categories?: [{id, about}], format?, plan?, catalog_notes?: [str], next}.
    """
    data = _unpack(topic, ("topic", "breakdown"))
    if data is not None:
        topic, breakdown = data.get("topic") or "", data.get("breakdown") or breakdown
    catalog = load_catalog()
    text = _as_text(breakdown)
    out: dict[str, Any] = {"ok": False, "topic": " ".join(str(topic or "").split())}
    if catalog["notes"]:
        out["catalog_notes"] = catalog["notes"]
    if not text.strip():
        out.update(problems=["No breakdown was given yet."], categories=_category_list(catalog), format=BREAKDOWN_FORMAT,
                   next=("Write the breakdown in this format, using only these categories, and call check_topic_breakdown "
                         "again with topic and breakdown."))
        return json.dumps(out, ensure_ascii=False)
    plan, problems = check_breakdown(str(topic or ""), text, catalog)
    out["topic"] = plan["topic"] or out["topic"]
    if problems:
        out.update(problems=problems, categories=_category_list(catalog), format=BREAKDOWN_FORMAT,
                   next="Fix every problem listed and call check_topic_breakdown again with the whole corrected breakdown.")
        return json.dumps(out, ensure_ascii=False)
    subtopics = sum(len(reading["subtopics"]) for reading in plan["readings"])
    out.update(ok=True, plan=plan,
               next=(f"The breakdown is accepted: {len(plan['readings'])} readings, {subtopics} subtopics. Now reply with "
                     "the breakdown lines exactly as you passed them, and nothing else."))
    return json.dumps(out, ensure_ascii=False)


@tool
def choose_topic_sources(choices: str = "") -> str:
    """Check where each subtopic of a topic plan will be searched: 1 to 3 sources from the source list.

    choices: one line per subtopic, such as "S1.1: site:who.int, lookup:pmc"; leave it empty to get the
    whole source list by category (PDF: offers free PDFs; URL: gives the plan suggested URLs). ok is
    true only when every id is on the list and every line follows the rules; otherwise problems says
    what to fix. It does not search. details gives each chosen source's description and URLs, for Novous's
    Build topic plan step. Returns JSON: {ok, problems?: [str], sources?: [{category, sources}], format?,
    choices?, details?, catalog_notes?: [str], next}.
    """
    data = _unpack(choices, ("choices",))
    if data is not None:
        choices = data.get("choices") or ""
    catalog = load_catalog()
    text = _as_text(choices)
    out: dict[str, Any] = {"ok": False}
    if catalog["notes"]:
        out["catalog_notes"] = catalog["notes"]
    if not text.strip():
        out.update(problems=["No choices were given yet."], sources=_source_list(catalog), format=CHOICES_FORMAT,
                   next="Write one line per subtopic with source ids from this list and call choose_topic_sources again.")
        return json.dumps(out, ensure_ascii=False)
    chosen, problems = check_choices(text, catalog)
    if problems:
        out.update(problems=problems, format=CHOICES_FORMAT,
                   next="Fix every problem listed and call choose_topic_sources again with all your choice lines.")
        return json.dumps(out, ensure_ascii=False)
    out.update(ok=True, choices=chosen,
               details={sid: details(catalog["sources"][sid]) for ids in chosen.values() for sid in ids},
               next=(f"The choices are accepted for {len(chosen)} subtopic{'s' if len(chosen) != 1 else ''}. Now reply "
                     "with your choice lines exactly as you passed them, and nothing else."))
    return json.dumps(out, ensure_ascii=False)
