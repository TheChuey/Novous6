"""The Research Squad's check tools: check_web_results, check_pdf_results and check_evidence_notes.

Each member of the Research Squad writes short fixed lines and calls its check tool until it returns
ok: true, as Topic Explorer's members do with theirs (orchestration lesson 27: what code can check, a
model is not asked). A check reads what the tools really returned in the squad run, so every URL, title,
page and quote a member reports must be in a tool result:

- check_web_results, for the Web Researcher (discovery-agent): WEB RESULTS lines. Every PAGE was read in
  this task and its title and quote are in what was read; every PDF link appeared in a tool result of
  this task; every NOTHING link was opened; every suggested URL of the task is reported; and when the
  planned searches found links, at least one PAGE line or one of those links is reported (live run 4:
  three NOTHING lines for start pages were accepted though none of the 10 links found was opened).
- check_pdf_results, for the PDF Reader (document-processing-agent): PDF RESULTS lines. Every DOC was
  opened in this task and each "p.N" quote is on page N as the PDF tools returned it; every PDF waiting
  for the task is reported.
- check_evidence_notes, for the Evidence Summarizer (analysis-agent): NOTES lines. Every NOTE names a
  source accepted for the subtopic (W1, D1, ... numbered in order of acceptance, the same ids Novous shows
  the summarizer), its quote is in that source's text, and its summary adds no link or number the source
  lacks.

"This task" starts at the task brief Novous records when it hands the member a task: a tool result named
research_task_brief whose content is JSON {topic, subtopic, phrase, reading?, role, urls: [{url, label}],
found?: [{url, title}], pdfs: [{url, found_on}], never_use: [domain]} (orchestration/logic_topic_plan.brief;
found is the web links the planned searches found). Without one, all of the member's tool results count.

The checks forgive layout a small model gets wrong while its evidence is right (live run 4): a PAGE or DOC
line without its id (Novous numbers it), a header written over two lines ("WEB RESULTS", then "S1.2") or
without its id when the brief names the subtopic, and a quote with a literal "\\n" for a line break.

The checks are plain functions over a list of tool results (check_web_lines, check_pdf_lines,
check_note_lines, accepted_sources, accepted_notes) for tests and Novous code; the tools add the
run's results.
"""
from __future__ import annotations

import json
import re
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any, Iterable

from core_engine.interface_core_engine import TOOL_RESULT_HOOKS, tool
from novous_steps import interface_novous_steps as novous_steps

BRIEF_TOOL = "research_task_brief"
SEARCH_TOOL = "internet_Search_URL_finder"
WEB_CHECK, PDF_CHECK, NOTES_CHECK = "check_web_results", "check_pdf_results", "check_evidence_notes"
PDF_TOOLS = ("open_pdf", "find_in_pdf", "read_pdf_pages")
READ_TOOLS = ("scrape_urls", "find_in_page", "page_links", *PDF_TOOLS)
TEXT_KEYS = ("text", "abstract", "summary", "extract", "snippet")
MIN_QUOTE_WORDS = 5
MAX_QUOTE_CHARS = 500
MAX_SUMMARY_CHARS = 300
MAX_PROBLEMS = 12

WEB_FORMAT = ('WEB RESULTS S1.1\n'
              'PAGE W1 <url> | <title> | "<exact passage from the page, at least 5 words>"\n'
              'PDF <url> | <where you found the PDF link>\n'
              'NOTHING <url> | <why: what the page held, or the error the tool gave>')
CHOICE_FORMAT = ('CHOICES S1.1\n'
                 'PICK <page number> <passage letter>   (a page about the subtopic; that passage becomes its quote)\n'
                 'SKIP <page number> <why the page has nothing useful>\n'
                 '(give one PICK or SKIP for every page Novous opened for you)')
PDF_FORMAT = ('PDF RESULTS S1.1\n'
              'DOC D1 <url> | <title> | p.3 "<exact passage from page 3>" | p.7 "<exact passage from page 7>"\n'
              'NOTHING <url> | <why: the error open_pdf gave, or that no page is about the subtopic>')
NOTES_FORMAT = ('NOTES S1.1\n'
                'NOTE W1 | <what the source says about the subtopic, in your own words> | "<exact quote>"\n'
                'NOTE D1 p.3 | <summary> | "<exact quote from page 3>"\n'
                'GAP <why no source is useful>   (only when there is no NOTE)')

_HEADER = re.compile(r"^(WEB RESULTS|PDF RESULTS|NOTES)\b\s*:?\s*(S\d+(?:\.\d+)?)?\b", re.IGNORECASE)
_BARE_ID = re.compile(r"^S\d+(?:\.\d+)?$", re.IGNORECASE)
_PAGE = re.compile(r"^PAGE\s+(?:(W\d+)\s+)?(\S+)\s*\|(.*)\|(.*)$", re.IGNORECASE)
_PDF = re.compile(r"^PDF\s+(\S+)\s*(?:\|\s*(.*))?$", re.IGNORECASE)
_NOTHING = re.compile(r"^NOTHING\s+(\S+)\s*(?:\|\s*(.*))?$", re.IGNORECASE)
_CHOICE_HEADER = re.compile(r"^CHOICES\b\s*:?\s*(S\d+(?:\.\d+)?)?", re.IGNORECASE)
_PICK = re.compile(r"^PICK\s+(\d+)\s+([A-Za-z])\b", re.IGNORECASE)
_SKIP = re.compile(r"^SKIP\s+(\d+)\b\s*\|?\s*(.*)$", re.IGNORECASE)
_DOC = re.compile(r"^DOC\s+(?:(D\d+)\s+)?(\S+)\s*\|(.*)$", re.IGNORECASE)
_PASSAGE = re.compile(r"^p(?:age)?\.?\s*(\d+)\s*:?\s*(.+)$", re.IGNORECASE)
_NOTE = re.compile(r"^NOTE\s+([WD]\d+)(?:\s*,?\s*p(?:age)?\.?\s*(\d+))?\s*\|(.*)\|(.*)$", re.IGNORECASE)
_GAP = re.compile(r"^GAP\b\s*:?\s*(.*)$", re.IGNORECASE)
_KEYWORD = re.compile(r"^(PAGE|PDF|NOTHING|DOC|NOTE|GAP)\b", re.IGNORECASE)


# --- Reading the run's tool results -------------------------------------------------------------------

def _json(text: Any) -> Any:
    try:
        return json.loads(text) if isinstance(text, str) else text
    except (json.JSONDecodeError, TypeError):
        return None


def plain_url(url: Any) -> str:
    """A link for comparing: no scheme, no www, no trailing slash or punctuation, lower case."""
    text = re.sub(r"^https?://(www\.)?", "", str(url or "").strip().strip("<>\"'").rstrip(".,;:)").lower())
    return text.rstrip("/")


@dataclass
class Evidence:
    """What tool results show about each link (keys are plain_url forms)."""

    seen: set[str] = field(default_factory=set)                       # in any tool result
    titles: dict[str, set[str]] = field(default_factory=dict)         # normalised titles
    texts: dict[str, list[tuple[int | None, str]]] = field(default_factory=dict)  # (page, text)
    opened: dict[str, dict[str, Any]] = field(default_factory=dict)   # {ok, reason, pdf, tool}
    pdf_links: set[str] = field(default_factory=set)

    def add(self, url: Any, title: Any = "", text: Any = "", page: int | None = None) -> str:
        key = plain_url(url)
        if not key:
            return ""
        self.seen.add(key)
        if str(title or "").strip():
            self.titles.setdefault(key, set()).add(novous_steps.normalise(title))
        if str(text or "").strip():
            self.texts.setdefault(key, []).append((page, str(text)))
        return key

    def open(self, url: Any, ok: bool, reason: str = "", pdf: bool = False, tool_name: str = "") -> None:
        key = plain_url(url)
        if not key:
            return
        known = self.opened.get(key)
        if known and known["ok"] and not ok:
            return  # read once is read: a later failure does not undo it
        self.opened[key] = {"ok": ok, "reason": reason, "pdf": pdf or bool(known and known["pdf"]), "tool": tool_name}

    def text(self, url: Any, page: int | None = None) -> str:
        return "\n".join(text for at, text in self.texts.get(plain_url(url), []) if page is None or at == page)

    def pages(self, url: Any) -> set[int]:
        return {at for at, _ in self.texts.get(plain_url(url), []) if at is not None}


def _walk(value: Any, evidence: Evidence) -> None:
    """Every {url, title?, text?} anywhere in a search or lookup result; a result with text was read."""
    if isinstance(value, list):
        for item in value:
            _walk(item, evidence)
    elif isinstance(value, dict):
        url = value.get("url")
        if isinstance(url, str) and url.startswith("http"):
            text = next((value[key] for key in TEXT_KEYS if isinstance(value.get(key), str) and value[key].strip()), "")
            evidence.add(url, value.get("title"), text)
            if text:
                evidence.open(url, True, tool_name="lookup")
        for key, item in value.items():
            if isinstance(item, (list, dict)):
                _walk(item, evidence)


def build_evidence(results: Iterable[Any]) -> Evidence:
    """An Evidence from tool results (novous_steps.ToolResult, or (tool, content) pairs)."""
    evidence = Evidence()
    for result in results:
        tool_name, content = (result.tool, result.content) if hasattr(result, "tool") else (result[0], result[1])
        data = _json(content)
        if not isinstance(data, dict) or tool_name in (BRIEF_TOOL, WEB_CHECK, PDF_CHECK, NOTES_CHECK):
            continue
        if tool_name not in READ_TOOLS:
            _walk(data, evidence)
            continue
        if tool_name == "scrape_urls":
            for page in data.get("pages") or []:
                for url in (page.get("url"), page.get("requested_url")):
                    evidence.add(url, page.get("title"), page.get("text"))
                    evidence.open(url, True, tool_name=tool_name)
            for failed in data.get("failed") or []:
                evidence.add(failed.get("url"))
                evidence.open(failed.get("url"), False, str(failed.get("reason") or ""), tool_name=tool_name)
            continue
        error = str(data.get("error") or "")
        pdf = tool_name in PDF_TOOLS
        for url in (data.get("url"), data.get("requested_url")):
            evidence.add(url, data.get("title"))
            evidence.open(url, not error, error, pdf=pdf and not error, tool_name=tool_name)
            if error:
                continue
            for item in data.get("passages") or data.get("found") or data.get("read") or []:
                page = item.get("page") if isinstance(item.get("page"), int) else None
                evidence.add(url, text=item.get("text"), page=page)
                if page is not None:
                    evidence.open(url, True, pdf=True, tool_name=tool_name)
            if tool_name == "open_pdf":
                evidence.add(url, text=data.get("first_page"))
        for link in data.get("links") or []:
            key = evidence.add(link.get("url"), link.get("text"))
            if key and link.get("kind") == "pdf":
                evidence.pdf_links.add(key)
    return evidence


def search_links(task: Iterable[Any], never_use: Iterable[str] = ()) -> set[str]:
    """The web links (not PDFs) that the searches of this task found, in plain_url form: the planned calls Novous
    ran for the subtopic. A site: search answered by the Wikipedia fallback found nothing (logic_topic_plan)."""
    links: set[str] = set()
    for result in task:
        if getattr(result, "tool", "") != SEARCH_TOOL:
            continue
        data, args = _json(result.content), _json(getattr(result, "args", "")) or {}
        if not isinstance(data, dict):
            continue
        if data.get("result_source") == "wikipedia" and "site:" in str((args if isinstance(args, dict) else {})
                                                                         .get("search_term") or ""):
            continue
        for item in data.get("results") or []:
            url = str(item.get("url") or "") if isinstance(item, dict) else ""
            if url.startswith("http") and not plain_url(url).split("?")[0].endswith(".pdf") \
                    and not _never_use(url, never_use):
                links.add(plain_url(url))
    return links


def task_results(results: Iterable[Any], agent: str = "") -> tuple[dict[str, Any] | None, list[Any]]:
    """(the member's latest task brief or None, its tool results since that brief)."""
    mine = [r for r in results if not agent or not getattr(r, "agent", "") or r.agent == agent]
    start = max((index for index, r in enumerate(mine) if r.tool == BRIEF_TOOL), default=-1)
    brief = _json(mine[start].content) if start >= 0 else None
    return (brief if isinstance(brief, dict) else None), [r for r in mine[start + 1:] if r.tool != BRIEF_TOOL]


# --- Shared line checks -----------------------------------------------------------------------------

def _as_text(value: Any) -> str:
    """The lines as text, also when a model passed JSON (a list of lines, or {"lines": ...})."""
    if isinstance(value, str):
        text = value.strip()
        if text[:1] in "[{":
            data = _json(text)
            if isinstance(data, (list, dict)):
                return _as_text(data)
        return value
    if isinstance(value, list):
        return "\n".join(_as_text(item) for item in value)
    if isinstance(value, dict):
        for key in ("lines", "results", "notes", "text"):
            if key in value:
                return _as_text(value[key])
        return "\n".join(f"{key} {_as_text(item)}" for key, item in value.items())
    return "" if value is None else str(value)


def _clean(line: str) -> str:
    line = re.sub(r"[*`]+", "", line).strip()
    return re.sub(r"^(?:[-•>]\s*|\d+[.)]\s+)", "", line).strip()


def _text_lines(lines: Any) -> list[str]:
    """The cleaned, non-empty lines. A header written over two lines ("WEB RESULTS", then "S1.2") is joined."""
    text = [_clean(line) for line in _as_text(lines).splitlines() if _clean(line)]
    found = _HEADER.match(text[0]) if text else None
    if found and not found.group(2) and len(text) > 1 and _BARE_ID.match(text[1]):
        text[0:2] = [f"{found.group(1)} {text[1]}"]
    return text


def _next_id(prefix: str, ids: set[str]) -> str:
    """The first free id (W1, W2, ... or D1, D2, ...) for a line written without one."""
    number = 1
    while f"{prefix}{number}" in ids:
        number += 1
    return f"{prefix}{number}"


def _unquote(text: str) -> str:
    # A literal "\n" (backslash, n) is a line break the model escaped by hand (live run 4).
    return text.replace("\\n", " ").strip().strip("\"“”'‘’").strip()


def _plain(text: Any) -> str:
    """normalise, and forgiving of what PDF text extraction leaves (live run 3): a word broken at a line end
    ("AI- enabled", "deploy- ment") matches the word written whole, and an unreadable character (U+FFFD) or an
    apostrophe is left out on both sides, so a quote's "Administration's" matches the text's "Administration",
    U+FFFD, "s"."""
    value = novous_steps.normalise(str(text or "").replace("\\ufffd", "\ufffd"))
    value = re.sub(r"(?<=\w)-\s*(?=\w)", "", re.sub("[\ufffd']", "", value))
    return " ".join(value.split())


def _quote_problem(quote: str, source_text: str, where: str) -> str:
    quote = _unquote(quote)
    if len(quote.split()) < MIN_QUOTE_WORDS:
        return f"The quote for {where} is too short: copy at least {MIN_QUOTE_WORDS} words exactly as the tool returned them."
    if len(quote) > MAX_QUOTE_CHARS:
        return f"The quote for {where} is longer than {MAX_QUOTE_CHARS} characters: copy one or two sentences."
    plain = _plain(source_text)
    pieces = [_plain(piece) for piece in re.split(r"\s*(?:…|\.\.\.)\s*", quote)]
    if not plain or not all(piece in plain for piece in pieces if piece):
        return (f"The quote for {where} is not in what the tools returned for that link: "
                f"copy its exact words from the tool result.")
    return ""


def _title_ok(title: str, known: set[str]) -> bool:
    if not known:
        return True
    wanted = novous_steps.normalise(_unquote(title))
    return bool(wanted) and any(wanted == item or (len(wanted) >= 8 and (wanted in item or item in wanted))
                                for item in known)


def _host_of(url: str) -> str:
    return plain_url(url).split("/")[0]


def _never_use(url: str, domains: Iterable[str]) -> bool:
    host = _host_of(url)
    return any(host == d or host.endswith(f".{d}") for d in (str(d).lower().removeprefix("www.") for d in domains) if d)


def _header(lines: list[str], name: str, brief: dict[str, Any] | None, problems: list[str]) -> str:
    found = _HEADER.match(lines[0]) if lines else None
    wanted = str((brief or {}).get("subtopic") or "")
    if not found or found.group(1).upper() != name:
        problems.append(f"Start with the line {name} <subtopic id>, for example {name} {wanted or 'S1.1'}.")
        return wanted
    if not found.group(2):
        # No id on the header: the task brief names the subtopic, so the lines are about that one.
        if not wanted:
            problems.append(f"Write the subtopic id on the first line, for example {name} S1.1.")
        return wanted
    subtopic = found.group(2).upper()
    if wanted and subtopic != wanted:
        problems.append(f"This task is about {wanted}, not {subtopic}: write {name} {wanted}.")
        return wanted
    return subtopic


def _reply(ok: bool, problems: list[str], check: str, format_text: str, extra: dict[str, Any]) -> str:
    if ok:
        return json.dumps({"ok": True, **extra, "next": "The lines are accepted. Now reply with your lines exactly as "
                                                         "you passed them, and nothing else."}, ensure_ascii=False)
    shown = problems[:MAX_PROBLEMS]
    if len(problems) > MAX_PROBLEMS:
        shown.append(f"... and {len(problems) - MAX_PROBLEMS} more problems of the same kinds.")
    return json.dumps({"ok": False, "problems": shown, "format": format_text, **extra,
                       "next": f"Fix every problem listed and call {check} again with all your lines."},
                      ensure_ascii=False)


def _brief_urls(brief: dict[str, Any] | None, key: str) -> list[str]:
    return [str(item.get("url")) for item in (brief or {}).get(key) or []
            if isinstance(item, dict) and str(item.get("url") or "").startswith("http")]


# --- The checks, as plain functions --------------------------------------------------------------------

_CHOICE_LEAD = re.compile(r"^\[?\s*(\d+)\s*\]?\s+(PICK|SKIP)\b\s*(.*)$", re.IGNORECASE)
_CHOICE_BRACKET = re.compile(r"^(PICK|SKIP)\s*\[\s*(\d+)\s*\]\s*(.*)$", re.IGNORECASE)
_REDUNDANT_NUM = re.compile(r"^\[?\s*\d+\s*\]?\s*\|?\s*")


def _norm_choice_line(line: str) -> str:
    """Rewrite a model's PICK/SKIP line into the canonical "PICK <n> <letter>" / "SKIP <n> <reason>", absorbing the
    slips local models make: a repeated "CHOICES" header word on every line, the page number in brackets, and the
    number written before the verb ("[2] PICK b") or twice ("[4] SKIP 4 ...")."""
    s = re.sub(r"^CHOICES\b[:\s]*", "", line.strip(), flags=re.IGNORECASE).strip()
    lead = _CHOICE_LEAD.match(s)
    if lead:  # "[2] PICK b" / "2 SKIP ..." -> verb first, dropping a number repeated in the rest
        rest = _REDUNDANT_NUM.sub("", lead.group(3).strip())
        return f"{lead.group(2).upper()} {lead.group(1)} {rest}".strip()
    bracket = _CHOICE_BRACKET.match(s)
    if bracket:  # "PICK [2] b" -> "PICK 2 b"
        return f"{bracket.group(1).upper()} {bracket.group(2)} {bracket.group(3).strip()}".strip()
    return s


def _is_choice_text(text: list[str]) -> bool:
    """The member replied with PICK/SKIP choices (the fast path: Novous opened the pages) rather than WEB RESULTS."""
    return any(_PICK.match(line) or _SKIP.match(line) or _CHOICE_HEADER.match(line)
               or _PICK.match(_norm_choice_line(line)) or _SKIP.match(_norm_choice_line(line)) for line in text)


def check_web_choices(text: list[str], brief: dict[str, Any] | None,
                      candidates: list[dict[str, Any]]) -> dict[str, Any]:
    """The Web Researcher's fast path: it chooses from the pages Novous already opened (brief['candidates']).
    PICK <n> <letter> takes candidate n's passage <letter> as a source; SKIP <n> <why> drops it. Every candidate
    must be chosen. Novous builds every URL, title and quote from the candidate, so the model copies nothing."""
    subtopic = str((brief or {}).get("subtopic") or "")
    letters = lambda cand: ", ".join(chr(ord("a") + i) for i in range(len(cand.get("passages") or [])))  # noqa: E731
    problems: list[str] = []
    pages: list[dict[str, Any]] = []
    nothing: list[dict[str, Any]] = []
    seen: set[int] = set()
    for raw in text:
        line = _norm_choice_line(raw)
        pick, skip = _PICK.match(line), _SKIP.match(line)
        if not pick and not skip:
            # A header-only line (CHOICES S1.1) or a bare subtopic id is not a choice and not an error.
            if _CHOICE_HEADER.match(raw) or _BARE_ID.match(line):
                continue
            problems.append(f'Line "{raw[:60]}" is not a PICK or SKIP line.')
            continue
        number = int((pick or skip).group(1))
        if not 1 <= number <= len(candidates):
            problems.append(f"There is no page {number}: the pages are numbered 1 to {len(candidates)}.")
            continue
        if number in seen:
            problems.append(f"Page {number} is chosen twice: give one PICK or SKIP for each page.")
        seen.add(number)
        cand = candidates[number - 1]
        if pick:
            letter = pick.group(2).lower()
            if cand.get("error") or not cand.get("passages"):
                problems.append(f"PICK {number}: Novous could not read that page "
                                f"({cand.get('error') or 'no passage about the subtopic'}); SKIP it instead.")
                continue
            index = ord(letter) - ord("a")
            if not 0 <= index < len(cand["passages"]):
                problems.append(f"PICK {number} {letter}: page {number} has no passage {letter}; "
                                f"its passages are {letters(cand)}.")
                continue
            pages.append({"url": cand["url"], "title": cand.get("title", ""), "quote": cand["passages"][index]})
        else:
            reason = (skip.group(2) or "").strip()
            if not reason:
                problems.append(f"SKIP {number}: give a short reason after the number.")
            nothing.append({"url": cand["url"], "reason": reason})
    missing = [n for n in range(1, len(candidates) + 1) if n not in seen]
    if missing:
        problems.append(f"Choose every page Novous opened: PICK or SKIP page {', '.join(map(str, missing))}.")
    if not candidates:
        problems.append("Novous opened no pages for this subtopic; research it yourself and write WEB RESULTS lines.")
    for index, page in enumerate(pages, 1):
        page["id"] = f"W{index}"
    out: dict[str, Any] = {"ok": not problems, "problems": problems, "subtopic": subtopic,
                           "must_report": _brief_urls(brief, "urls"), "format": CHOICE_FORMAT}
    if not problems:
        out["accepted"] = {"subtopic": subtopic, "pages": pages, "pdfs": [], "nothing": nothing}
    return out


def check_web_lines(lines: Any, results: Iterable[Any], agent: str = "") -> dict[str, Any]:
    """check_web_results' verdict as data: {ok, problems, subtopic, accepted?, must_report, format}.
    When Novous has opened the subtopic's pages (brief['candidates']) and the member replied with PICK/SKIP
    choices, the fast path (check_web_choices) is used; otherwise the member's own WEB RESULTS lines are checked."""
    brief, task = task_results(results, agent)
    candidates = (brief or {}).get("candidates") or []
    text = _text_lines(lines)
    if candidates and _is_choice_text(text):
        return check_web_choices(text, brief, candidates)
    evidence = build_evidence(task)
    must = _brief_urls(brief, "urls")
    problems: list[str] = []
    if not text:
        return {"ok": False, "problems": ["No lines were given yet."], "subtopic": (brief or {}).get("subtopic", ""),
                "must_report": must}
    subtopic = _header(text, "WEB RESULTS", brief, problems)
    never = (brief or {}).get("never_use") or []
    pages, pdfs, nothing, reported, ids = [], [], [], set(), set()
    given = {m.group(1).upper() for line in text if (m := _PAGE.match(line)) and m.group(1)}
    for number, line in enumerate(text[1:] if _HEADER.match(text[0]) else text, 2):
        if found := _PAGE.match(line):
            sid = found.group(1).upper() if found.group(1) else _next_id("W", given | ids)
            url, title, quote = found.group(2), found.group(3).strip(), found.group(4)
            key = plain_url(url)
            opened = evidence.opened.get(key)
            if sid in ids:
                problems.append(f"{sid} is used twice: give each PAGE its own id (W1, W2, ...).")
            ids.add(sid)
            if _never_use(url, never):
                problems.append(f"{url} is on a Never use domain: leave it out.")
            elif not opened or not opened["ok"]:
                problems.append(f"{sid}: you did not read {url} in this task. Read it with find_in_page or "
                                f"scrape_urls first, or leave it out.")
            else:
                if not title:
                    problems.append(f"{sid}: give the page's title between the two | marks.")
                elif not _title_ok(title, evidence.titles.get(key, set())):
                    known = sorted(evidence.titles.get(key, set()))
                    problems.append(f"{sid}: the title \"{title}\" is not the one the tool returned for {url}"
                                    + (f" (\"{known[0]}\")." if known else "."))
                problem = _quote_problem(quote, evidence.text(url), sid)
                if problem:
                    problems.append(problem)
            pages.append({"id": sid, "url": url, "title": title, "quote": _unquote(quote)})
            reported.add(key)
        elif found := _PDF.match(line):
            url, where = found.group(1), (found.group(2) or "").strip()
            key = plain_url(url)
            if _never_use(url, never):
                problems.append(f"{url} is on a Never use domain: leave it out.")
            elif key not in evidence.seen and key not in {plain_url(u) for u in must}:
                problems.append(f"The PDF link {url} is not in any tool result of this task: copy PDF links "
                                f"exactly as a tool returned them.")
            pdfs.append({"url": url, "found_on": where})
            reported.add(key)
        elif found := _NOTHING.match(line):
            url, why = found.group(1), (found.group(2) or "").strip()
            key = plain_url(url)
            if key not in evidence.opened:
                problems.append(f"You did not open {url} in this task: open it with find_in_page or page_links, "
                                f"then report what you found.")
            if not why:
                problems.append(f"NOTHING {url}: give the reason after a | mark.")
            nothing.append({"url": url, "reason": why})
            reported.add(key)
        elif _HEADER.match(line):
            problems.append(f"Line {number}: write only one WEB RESULTS line, at the start.")
        else:
            problems.append(f"Line {number} is not a PAGE, PDF or NOTHING line: \"{line[:80]}\".")
    if not (pages or pdfs or nothing):
        problems.append("Give at least one PAGE, PDF or NOTHING line.")
    for url in must:
        if plain_url(url) not in reported:
            problems.append(f"The suggested URL {url} is not reported: open it and add a PAGE, PDF or NOTHING line.")
    # The links the searches found: this task's own planned calls, or (on a later task) the brief's list.
    found_links = search_links(task, never) | {plain_url(url) for url in _brief_urls(brief, "found")}
    if found_links and not pages and not (found_links & reported):
        problems.append(f"The searches found {len(found_links)} links for this subtopic, but you reported none of "
                        "them: open the best ones with find_in_page and add a PAGE or NOTHING line for each.")
    out: dict[str, Any] = {"ok": not problems, "problems": problems, "subtopic": subtopic, "must_report": must,
                           "format": WEB_FORMAT}
    if not problems:
        out["accepted"] = {"subtopic": subtopic, "pages": pages, "pdfs": pdfs, "nothing": nothing}
    return out


def check_pdf_lines(lines: Any, results: Iterable[Any], agent: str = "") -> dict[str, Any]:
    """check_pdf_results' verdict as data: {ok, problems, subtopic, accepted?, must_report}."""
    brief, task = task_results(results, agent)
    evidence = build_evidence(task)
    must = _brief_urls(brief, "pdfs")
    text = _text_lines(lines)
    problems: list[str] = []
    if not text:
        return {"ok": False, "problems": ["No lines were given yet."], "subtopic": (brief or {}).get("subtopic", ""),
                "must_report": must}
    subtopic = _header(text, "PDF RESULTS", brief, problems)
    docs, nothing, reported, ids = [], [], set(), set()
    given = {m.group(1).upper() for line in text if (m := _DOC.match(line)) and m.group(1)}
    for number, line in enumerate(text[1:] if _HEADER.match(text[0]) else text, 2):
        if found := _DOC.match(line):
            sid = found.group(1).upper() if found.group(1) else _next_id("D", given | ids)
            url = found.group(2)
            fields = [part.strip() for part in found.group(3).split("|")]
            title, parts = fields[0], [part for part in fields[1:] if part]
            key = plain_url(url)
            opened = evidence.opened.get(key)
            if sid in ids:
                problems.append(f"{sid} is used twice: give each DOC its own id (D1, D2, ...).")
            ids.add(sid)
            passages = []
            if not opened or not opened["ok"] or not opened["pdf"]:
                problems.append(f"{sid}: you did not open {url} as a PDF in this task. Open it with open_pdf first, "
                                f"or leave it out.")
            else:
                if not title or not _title_ok(title, evidence.titles.get(key, set())):
                    known = sorted(evidence.titles.get(key, set()))
                    problems.append(f"{sid}: give the PDF's title as open_pdf returned it"
                                    + (f" (\"{known[0]}\")." if known else "."))
                if not parts:
                    problems.append(f"{sid}: give at least one page passage, like p.3 \"<exact passage>\".")
                for part in parts:
                    passage = _PASSAGE.match(part)
                    if not passage:
                        problems.append(f"{sid}: \"{part[:60]}\" is not a page passage; write p.<page> \"<exact passage>\".")
                        continue
                    page, quote = int(passage.group(1)), passage.group(2)
                    if page not in evidence.pages(url):
                        problems.append(f"{sid}: you have not read page {page} of {url}. Use find_in_pdf or "
                                        f"read_pdf_pages, then quote that page.")
                        continue
                    problem = _quote_problem(quote, evidence.text(url, page), f"{sid} p.{page}")
                    if problem:
                        problems.append(problem)
                    passages.append({"page": page, "quote": _unquote(quote)})
            docs.append({"id": sid, "url": url, "title": title, "passages": passages})
            reported.add(key)
        elif found := _NOTHING.match(line):
            url, why = found.group(1), (found.group(2) or "").strip()
            if plain_url(url) not in evidence.opened:
                problems.append(f"You did not try {url} in this task: open it with open_pdf, then report what happened.")
            if not why:
                problems.append(f"NOTHING {url}: give the reason after a | mark.")
            nothing.append({"url": url, "reason": why})
            reported.add(plain_url(url))
        elif _HEADER.match(line):
            problems.append(f"Line {number}: write only one PDF RESULTS line, at the start.")
        else:
            problems.append(f"Line {number} is not a DOC or NOTHING line: \"{line[:80]}\".")
    if not (docs or nothing):
        problems.append("Give at least one DOC or NOTHING line.")
    for url in must:
        if plain_url(url) not in reported:
            problems.append(f"The PDF {url} is waiting for this task but is not reported: open it and add a DOC or "
                            f"NOTHING line.")
    out: dict[str, Any] = {"ok": not problems, "problems": problems, "subtopic": subtopic, "must_report": must}
    if not problems:
        out["accepted"] = {"subtopic": subtopic, "docs": docs, "nothing": nothing}
    return out


def _accepted(results: Iterable[Any], tool_name: str) -> list[dict[str, Any]]:
    """The accepted lines of a check tool's ok results, in run order ('' for any check tool)."""
    found = []
    for result in results:
        if tool_name and result.tool != tool_name:
            continue
        data = _json(result.content)
        if isinstance(data, dict) and data.get("ok") and isinstance(data.get("accepted"), dict):
            found.append(data["accepted"])
    return found


def accepted_lines(results: Iterable[Any], tool_name: str, subtopic: str = "") -> list[dict[str, Any]]:
    """The accepted lines of one check tool in the run (of one subtopic when given), in run order."""
    return [item for item in _accepted(results, tool_name) if not subtopic or item.get("subtopic") == subtopic]


def accepted_sources(results: Iterable[Any], subtopic: str) -> list[dict[str, Any]]:
    """The sources accepted for a subtopic in the run, numbered in order of first acceptance: web pages
    W1, W2, ... and PDFs D1, D2, ...: [{id, kind, url, title, quotes: [str], passages: [{page, quote}]}]."""
    results = list(results)
    sources: list[dict[str, Any]] = []
    by_url: dict[str, dict[str, Any]] = {}
    counts = {"W": 0, "D": 0}

    def add(kind: str, url: str, title: str, quotes: list[str], passages: list[dict[str, Any]]) -> None:
        key = plain_url(url)
        known = by_url.get(key)
        if known is None:
            counts[kind] += 1
            known = {"id": f"{kind}{counts[kind]}", "kind": "web" if kind == "W" else "pdf", "url": url,
                     "title": title, "quotes": [], "passages": []}
            by_url[key] = known
            sources.append(known)
        known["quotes"] += [quote for quote in quotes if quote and quote not in known["quotes"]]
        known["passages"] += [p for p in passages if p not in known["passages"]]

    for accepted in _accepted([r for r in results if r.tool in (WEB_CHECK, PDF_CHECK)], ""):
        if str(accepted.get("subtopic") or "") != subtopic:
            continue
        for page in accepted.get("pages") or []:
            add("W", page["url"], page.get("title", ""), [page.get("quote", "")], [])
        for doc in accepted.get("docs") or []:
            add("D", doc["url"], doc.get("title", ""), [], list(doc.get("passages") or []))
    return sources


def accepted_notes(results: Iterable[Any]) -> dict[str, dict[str, Any]]:
    """The latest accepted NOTES of each subtopic in the run: {subtopic: {notes, gap, reading?}}."""
    found: dict[str, dict[str, Any]] = {}
    for accepted in _accepted(results, NOTES_CHECK):
        found[str(accepted.get("subtopic") or "")] = accepted
    return found


def check_note_lines(lines: Any, results: Iterable[Any], agent: str = "") -> dict[str, Any]:
    """check_evidence_notes' verdict as data: {ok, problems, subtopic, sources, accepted?}."""
    results = list(results)
    brief, _ = task_results(results, agent)
    text = _text_lines(lines)
    problems: list[str] = []
    subtopic = _header(text, "NOTES", brief, problems) if text else str((brief or {}).get("subtopic") or "")
    sources = accepted_sources(results, subtopic) if subtopic else []
    ids = {source["id"]: source for source in sources}
    listed = ", ".join(ids) or "none"
    if not text:
        return {"ok": False, "problems": ["No lines were given yet."], "subtopic": subtopic, "sources": list(ids)}
    evidence = build_evidence(results)
    notes, gap = [], None
    for number, line in enumerate(text[1:] if _HEADER.match(text[0]) else text, 2):
        if found := _NOTE.match(line):
            sid, page = found.group(1).upper(), int(found.group(2)) if found.group(2) else None
            summary, quote = found.group(3).strip(), found.group(4)
            source = ids.get(sid)
            if source is None:
                problems.append(f"There is no source {sid} for {subtopic}: the accepted sources are {listed}.")
                continue
            if page is not None and source["kind"] != "pdf":
                problems.append(f"{sid} is a web page: only PDF sources (D) have pages. Write NOTE {sid} | ...")
                page = None
            source_text = evidence.text(source["url"], page) + "\n" + "\n".join(
                source["quotes"] + [p.get("quote", "") for p in source["passages"] if page in (None, p.get("page"))])
            if not summary:
                problems.append(f"NOTE {sid}: write what the source says, in your own words, between the two | marks.")
            elif len(summary) > MAX_SUMMARY_CHARS:
                problems.append(f"NOTE {sid}: keep the summary under {MAX_SUMMARY_CHARS} characters.")
            else:
                problems += [f"NOTE {sid}: {problem}" for problem in
                             novous_steps.new_facts(summary, f"{source_text}\n{source['title']}\n{source['url']}",
                                                    f"source {sid}")]
            problem = _quote_problem(quote, source_text, f"NOTE {sid}" + (f" p.{page}" if page else ""))
            if problem:
                problems.append(problem)
            notes.append({"source": sid, "url": source["url"], "title": source["title"], "page": page,
                          "summary": summary, "quote": _unquote(quote)})
        elif found := _GAP.match(line):
            reason = found.group(1).strip()
            if reason.lower() in ("", "none", "no", "-"):
                continue
            gap = reason
        elif _HEADER.match(line):
            problems.append(f"Line {number}: write only one NOTES line, at the start.")
        else:
            problems.append(f"Line {number} is not a NOTE or GAP line: \"{line[:80]}\".")
    if notes and gap:
        problems.append("Write a GAP line only when no source is useful: you have NOTE lines, so remove the GAP line.")
    if not notes and gap is None:
        problems.append(f"Give at least one NOTE line (sources: {listed}), or one GAP line saying why none is useful.")
    out: dict[str, Any] = {"ok": not problems, "problems": problems, "subtopic": subtopic, "sources": list(ids)}
    if not problems:
        out["accepted"] = {"subtopic": subtopic, "reading": str((brief or {}).get("reading") or ""),
                           "notes": notes, "gap": gap or ""}
    return out


# --- The tools ---------------------------------------------------------------------------------------

# --- Diagnostic evidence: let the Agent Diagnostics harness feed the checks its own tool results ------
# The check tools normally read a squad run's tool results from the telemetry bus (_run_results). A
# standalone diagnostic (agent_diagnostics) runs the member outside any run, so that bus is empty and the
# checks wrongly report every page as "not read". While a diagnostic is active it sets this override to a
# list the hook fills as the member's tools return, so the checks see what the member actually read. The
# override is a ContextVar, so concurrent real runs, whose threads never set it, keep using the bus.
_evidence_override: ContextVar[tuple[list, str] | None] = ContextVar("research_checks_evidence", default=None)


@contextmanager
def capture_evidence(agent: str = ""):
    """While active (in this thread), the check tools read tool results captured here, not the telemetry bus."""
    log: list = []
    token = _evidence_override.set((log, agent))
    try:
        yield log
    finally:
        _evidence_override.reset(token)


def _capture_tool_result(trace_id: str, agent_id: str, tool_name: str, args: Any, result_text: str) -> None:
    """TOOL_RESULT_HOOK: record a tool result into the active diagnostic's evidence, if any (else a no-op)."""
    override = _evidence_override.get()
    if override is None or not str(result_text or "").strip():
        return
    try:
        args_text = args if isinstance(args, str) else json.dumps(args, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        args_text = str(args)
    override[0].append(novous_steps.ToolResult(str(tool_name or ""), str(result_text), args_text, str(agent_id or "")))


TOOL_RESULT_HOOKS.append(_capture_tool_result)


def _run_results() -> tuple[list[Any], str]:
    """This squad run's tool results and the calling agent's id; ([], '') outside a run."""
    override = _evidence_override.get()
    if override is not None:
        return list(override[0]), override[1]
    try:
        from orchestration.interface_orchestration import telemetry_bus, tool_results  # lazy: above tools

        context = telemetry_bus.current_context()
        if not context or not context[0]:
            return [], ""
        return list(tool_results(context[0])), str(context[1] or "")
    except Exception:
        return [], ""


def _lines_arg(lines: Any) -> Any:
    data = _json(lines) if isinstance(lines, str) and lines.strip().startswith("{") else None
    return data.get("lines", lines) if isinstance(data, dict) else lines


@tool
def check_web_results(lines: str = "") -> str:
    """Check the Web Researcher's WEB RESULTS lines for one subtopic against what the tools returned in
    this task.

    lines: the line WEB RESULTS <subtopic id>, then one line per link: PAGE W1 <url> | <title> |
    "<exact passage>", PDF <url> | <where it was found>, or NOTHING <url> | <why>. Leave it empty to get
    the format and the URLs this task must report. ok is true only when every page was read in this
    task, every title and quote is in what was read, every suggested URL is reported, and, when there
    is no PAGE line, one of the links the searches found is reported; otherwise problems says what to
    fix. It does not search or read pages.
    Returns JSON: {ok, subtopic, problems?: [str], format?, must_report: [str], accepted?, next}.
    """
    results, agent = _run_results()
    verdict = check_web_lines(_lines_arg(lines), results, agent)
    extra = {"subtopic": verdict["subtopic"], "must_report": verdict["must_report"]}
    if verdict["ok"]:
        extra["accepted"] = verdict["accepted"]
    return _reply(verdict["ok"], verdict["problems"], WEB_CHECK, verdict.get("format", WEB_FORMAT), extra)


@tool
def check_pdf_results(lines: str = "") -> str:
    """Check the PDF Reader's PDF RESULTS lines for one subtopic against what the PDF tools returned in
    this task.

    lines: the line PDF RESULTS <subtopic id>, then one line per PDF: DOC D1 <url> | <title> |
    p.3 "<exact passage>" | p.7 "<exact passage>", or NOTHING <url> | <why>. Leave it empty to get the
    format and the PDFs this task must report. ok is true only when every PDF was opened in this task
    and every quote is on the page it names; otherwise problems says what to fix. It reads nothing.
    Returns JSON: {ok, subtopic, problems?: [str], format?, must_report: [str], accepted?, next}.
    """
    results, agent = _run_results()
    verdict = check_pdf_lines(_lines_arg(lines), results, agent)
    extra = {"subtopic": verdict["subtopic"], "must_report": verdict["must_report"]}
    if verdict["ok"]:
        extra["accepted"] = verdict["accepted"]
    return _reply(verdict["ok"], verdict["problems"], PDF_CHECK, PDF_FORMAT, extra)


@tool
def check_evidence_notes(lines: str = "") -> str:
    """Check the Evidence Summarizer's NOTES lines for one subtopic against the sources accepted for it.

    lines: the line NOTES <subtopic id>, then NOTE <source id> | <summary in your own words> |
    "<exact quote>" for each useful source (a PDF source may name its page: NOTE D1 p.3 | ...), or one
    GAP <why> line when no source is useful. Leave it empty to get the format and the source ids. ok is
    true only when every source id is accepted for the subtopic, every quote is in that source, and no
    summary adds a link or number the source lacks; otherwise problems says what to fix.
    Returns JSON: {ok, subtopic, problems?: [str], sources: [str], format?, accepted?, next}.
    """
    results, agent = _run_results()
    verdict = check_note_lines(_lines_arg(lines), results, agent)
    extra = {"subtopic": verdict["subtopic"], "sources": verdict["sources"]}
    if verdict["ok"]:
        extra["accepted"] = verdict["accepted"]
    return _reply(verdict["ok"], verdict["problems"], NOTES_CHECK, NOTES_FORMAT, extra)


# What the argument means, for the "## Available Tools" section of an agent's prompt.
check_web_results.parameter_descriptions = {
    "lines": "Your WEB RESULTS lines, one per line: WEB RESULTS <subtopic id>, then PAGE, PDF and NOTHING lines. "
             "Leave it empty to get the format and the URLs you must report.",
}
check_pdf_results.parameter_descriptions = {
    "lines": "Your PDF RESULTS lines, one per line: PDF RESULTS <subtopic id>, then DOC and NOTHING lines. "
             "Leave it empty to get the format and the PDFs you must report.",
}
check_evidence_notes.parameter_descriptions = {
    "lines": "Your NOTES lines, one per line: NOTES <subtopic id>, then NOTE lines, or one GAP line. "
             "Leave it empty to get the format and the source ids.",
}
