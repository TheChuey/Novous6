"""Web research tools: find URLs on factual sites, scrape pages and PDFs to clean text, and
look up facts through free public APIs (Wikipedia, Wikidata, OpenAlex, arXiv, PubMed,
PubMed Central, World Bank data and reports, NASA NTRS, SEC EDGAR, Open Library, AP and
Reuters news, GDELT).

Every tool returns a JSON string and never raises for network trouble: failures are
reported in the result so the model can carry on. Each tool caps its own run time and
output size, because Novous runs tools in the server process with no limit of its own.
"""
from __future__ import annotations

import datetime as dt
import ipaddress
import json
import os
import re
import socket
import threading
import time
import unicodedata
import xml.etree.ElementTree as ET
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor, as_completed
from html import unescape as _unescape
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import httpx

from core_engine.interface_core_engine import tool
from orchestration_engine.artifacts.interface_artifacts import artifact_manager


def _store_found(content: str, *, kind: str, title: str, source_url: str = "", mime_type: str = "text/plain") -> None:
    """Keep what a tool found, whole, as an artifact of the squad run it serves (orchestration_engine
    artifacts), filed under the calling agent and its task. Outside a squad run nothing is stored, and a
    storage failure never changes what the tool returns."""
    try:
        from orchestration.interface_orchestration import telemetry_bus  # lazy: orchestration is above tools

        context = telemetry_bus.current_context()
        if not context or not context[0]:
            return
        artifact_manager.store(content, run_id=context[0], agent=context[1], task_id=telemetry_bus.current_task(),
                               kind=kind, title=title, source_url=source_url, mime_type=mime_type)
    except Exception:
        pass


USER_AGENT = "NovousResearchBot/1.0 (+local research assistant)"
HTTP_TIMEOUT = 10.0
# Tests replace this with an httpx.MockTransport.
_TRANSPORT: httpx.BaseTransport | None = None

# ---------------------------------------------------------------------------
# Factual site groups used by the URL finder
# ---------------------------------------------------------------------------

FACTUAL_SOURCES: dict[str, list[str]] = {
    "wikipedia": ["en.wikipedia.org"],
    "reference": [
        "en.wikipedia.org",
        "britannica.com",
        "encyclopedia.com",
        "infoplease.com",
        "scholarpedia.org",
    ],
    "news": ["apnews.com", "reuters.com", "npr.org", "pbs.org", "bbc.com"],
    "data": [
        "data.gov",
        "data.worldbank.org",
        "cia.gov",
        "census.gov",
        "pubmed.ncbi.nlm.nih.gov",
        "usgs.gov",
    ],
    "science": ["arxiv.org", "openalex.org", "nasa.gov", "nih.gov", "nature.com"],
}
# The default mix leaves out Britannica, whose terms limit automated copying.
FACTUAL_SOURCES["factual"] = (
    [d for d in FACTUAL_SOURCES["reference"] if d != "britannica.com"]
    + FACTUAL_SOURCES["news"]
    + FACTUAL_SOURCES["data"]
)
_FACTUAL_GROUPS = ("reference", "news", "data")


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

def _client(timeout: float = HTTP_TIMEOUT, follow_redirects: bool = True) -> httpx.Client:
    return httpx.Client(
        timeout=timeout,
        follow_redirects=follow_redirects,
        headers={"User-Agent": USER_AGENT, "Accept-Language": "en"},
        transport=_TRANSPORT,
    )


def _cap(text: str, limit: int) -> tuple[str, bool]:
    """Cut text to at most ``limit`` characters at a word boundary; returns (text, truncated)."""
    text = (text or "").strip()
    if len(text) <= limit:
        return text, False
    cut = text[:limit]
    space = cut.rfind(" ")
    if space > limit * 0.8:
        cut = cut[:space]
    return cut.rstrip() + " …", True


def _int_arg(value, default: int, low: int, high: int) -> int:
    try:
        number = int(str(value).strip())
    except (TypeError, ValueError):
        number = default
    return max(low, min(high, number))


def _host(url: str) -> str:
    return urlparse(url).netloc.lower().split("@")[-1].split(":")[0].removeprefix("www.")


def _on_site(host: str, domains) -> bool:
    return any(host == d or host.endswith(f".{d}") for d in domains)


# The SEC asks automated clients to name a contact in the User-Agent ("Name email"). Novous sends
# its generic name unless the user sets this environment variable; it never sends their details itself.
SEC_USER_AGENT_ENV = "NOVOUS_SEC_USER_AGENT"


def _sec_headers(url: str) -> dict[str, str] | None:
    agent = os.environ.get(SEC_USER_AGENT_ENV, "").strip()
    return {"User-Agent": agent} if agent and _on_site(_host(url), ("sec.gov",)) else None


def _resolve(host: str) -> list[str]:
    """IP addresses a host name resolves to (tests replace this)."""
    return [info[4][0] for info in socket.getaddrinfo(host, None)]


def _is_public_host(host: str) -> bool:
    """True when every address the host resolves to is a public internet address."""
    if not host:
        return False
    try:
        addresses = _resolve(host)
    except OSError:
        return False
    if not addresses:
        return False
    for address in addresses:
        ip = ipaddress.ip_address(address.split("%")[0])
        if not ip.is_global or ip.is_multicast:
            return False
    return True


_URL_RE = re.compile(r"https?://[^\s\"'<>()\[\]{},]+", re.IGNORECASE)


def _extract_urls(text) -> list[str]:
    """Every distinct http(s) URL in any input: a list, a JSON document or plain text."""
    if isinstance(text, (list, dict)):
        text = json.dumps(text)
    found: list[str] = []
    for match in _URL_RE.findall(str(text or "")):
        url = match.rstrip(".;:!?'\"")
        if url not in found:
            found.append(url)
    return found


_robots_cache: dict[str, RobotFileParser | str | None] = {}
_robots_lock = threading.Lock()
_ROBOTS_DENIED = "denied"  # robots.txt answered 401 or 403


def _robots_allowed(url: str, client: httpx.Client, redirected: bool = False) -> bool:
    """Respect robots.txt. A missing file allows everything; 401/403 forbids everything;
    an unreachable file is treated as allowed.

    ``redirected``: a page whose own site allowed reading sent us here. A 401/403 robots.txt then
    allows it: storage hosts answer 403 for any missing file, and NASA NTRS sends its PDFs from a
    signed Amazon S3 link whose bucket does exactly that."""
    parts = urlparse(url)
    origin = f"{parts.scheme}://{parts.netloc}"
    with _robots_lock:
        cached = _robots_cache.get(origin, ...)
    if cached is ...:
        parser: RobotFileParser | str | None = RobotFileParser()
        try:
            response = client.get(origin + "/robots.txt", timeout=5.0)
            if response.status_code in (401, 403):
                parser = _ROBOTS_DENIED
            elif response.status_code >= 400:
                parser = None
            else:
                parser.parse(response.text.splitlines())
        except httpx.HTTPError:
            parser = None
        with _robots_lock:
            _robots_cache[origin] = parser
        cached = parser
    if cached == _ROBOTS_DENIED:
        return redirected
    return True if cached is None else cached.can_fetch(USER_AGENT, url)


def _dump(obj: dict) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=2)


# ---------------------------------------------------------------------------
# 1. URL finder
# ---------------------------------------------------------------------------

def _ddgs():
    from ddgs import DDGS  # imported lazily so a missing package only breaks this tool's call

    return DDGS(timeout=10)


# ddgs backends are often rate-limited one at a time; "auto" rotates engines, Bing is the steadiest.
_SEARCH_BACKENDS = ("auto", "bing")
# Web search stops starting new queries after this many seconds and uses what it has
# (or the Wikipedia fallback): blocked engines otherwise make one call take 30+ seconds.
SEARCH_BUDGET_S = 12.0


def _absolute_link(item: dict) -> bool:
    url = str(item.get("href") or item.get("url") or "").strip().lower()
    return url.startswith(("http://", "https://"))


def _search(engine, method: str, query: str, max_results: int, deadline: float | None = None) -> list:
    """Run one ddgs query, trying the next backend when one returns nothing or fails.
    Past ``deadline`` (a time.monotonic() value) no new query is started."""
    last: Exception | None = None
    for backend in _SEARCH_BACKENDS:
        if deadline is not None and time.monotonic() > deadline:
            break
        try:
            items = getattr(engine, method)(query, max_results=max_results, backend=backend) or []
        except Exception as exc:
            if "no results" not in str(exc).lower():
                last = exc
            continue
        # Some engines "auto" rotates to return their own relative redirect links ("/go/v1/..."): no reader can
        # open those, so they do not count as results and the next backend is tried.
        items = [item for item in items if not isinstance(item, dict) or _absolute_link(item)]
        if items:
            return items
    if last is not None:
        raise last
    return []


def _wikipedia_urls(phrase: str, limit: int) -> list[dict]:
    """Last resort when web search gives nothing: Wikipedia's own search API."""
    with _client() as client:
        data = _get_json(client, "https://en.wikipedia.org/w/api.php", {
            "action": "query", "format": "json", "formatversion": "2", "list": "search",
            "srsearch": phrase, "srlimit": limit,
        })
    return [{"title": hit.get("title", ""),
             "url": "https://en.wikipedia.org/wiki/" + hit.get("title", "").replace(" ", "_"),
             "source": "en.wikipedia.org"}
            for hit in (data.get("query") or {}).get("search") or []]


def _collect(items, url_key: str, allowed: list[str] | None, seen: set[str],
             results: list[dict], limit: int) -> None:
    for item in items or []:
        if len(results) >= limit:
            return
        if not isinstance(item, dict):
            continue
        url = str(item.get(url_key) or item.get("href") or item.get("url") or "").strip()
        if not url or url in seen:
            continue
        host = _host(url)
        if allowed is not None and not _on_site(host, allowed):
            continue
        seen.add(url)
        results.append({"title": str(item.get("title") or "").strip(), "url": url, "source": host or "web"})


@tool
def internet_Search_URL_finder(search_term: str, search: str = "factual", max_results: str = "6") -> str:
    """Search the web for pages about a phrase and return their titles and URLs, preferring free factual sites.

    search picks the sites: factual (reference + news + data, the default), wikipedia,
    reference, news, data, science, or general (the whole web). When the chosen sites give
    nothing, an unfiltered web search is used instead. Returns JSON:
    {phrase, search, results: [{title, url, source}], primary_search?: {status, errors, budget_exhausted},
    result_source?, fallback_error?, note?, error?}. result_source is web, wikipedia or none; primary_search.status
    is results, no_results, incomplete or error.
    """
    phrase = search_term
    if isinstance(search_term, dict):
        data = search_term
    else:
        data = {}
        text = str(search_term or "").strip()
        if text.startswith("{"):
            try:
                parsed = json.loads(text)
                data = parsed if isinstance(parsed, dict) else {}
            except json.JSONDecodeError:
                data = {}
    if data:
        phrase = data.get("search_term") or data.get("query") or data.get("phrase") or data.get("term") or ""
        search = data.get("search") or search
        max_results = data.get("max_results") or max_results
    phrase = " ".join(str(phrase or "").split())

    mode = str(search or "factual").strip().lower()
    if mode not in FACTUAL_SOURCES and mode != "general":
        mode = "factual"
    limit = _int_arg(max_results, 6, 1, 10)

    if not phrase:
        return _dump({"phrase": "", "search": mode, "results": [],
                      "error": "Provide a non-empty phrase in 'search_term'."})

    results: list[dict] = []
    seen: set[str] = set()
    error: str | None = None
    primary_errors: list[str] = []
    completed_searches = 0
    deadline = time.monotonic() + SEARCH_BUDGET_S

    def query(method: str, text: str, count: int) -> list:
        nonlocal completed_searches
        if time.monotonic() > deadline:
            return []
        try:
            items = _search(engine, method, text, count, deadline)
        except Exception as exc:
            message = f"{type(exc).__name__}: {exc}"
            if message not in primary_errors and len(primary_errors) < 6:
                primary_errors.append(message[:300])
            return []
        completed_searches += 1
        return items

    try:
        engine = _ddgs()
        if mode in FACTUAL_SOURCES:
            groups = [FACTUAL_SOURCES[g] for g in _FACTUAL_GROUPS] if mode == "factual" else [FACTUAL_SOURCES[mode]]
            if mode == "factual":
                groups[0] = [d for d in groups[0] if d != "britannica.com"]
            per_group = max(3, limit // len(groups) + 2)
            for group in groups:
                if len(results) >= limit:
                    break
                scoped = f"{phrase} ({' OR '.join(f'site:{d}' for d in group)})"
                method, key = ("news", "url") if mode == "news" else ("text", "href")
                before = len(results)
                _collect(query(method, scoped, per_group), key, group, seen, results, limit)
                # Some engines ignore "site:a OR site:b"; ask the group's top sites one at a time.
                for domain in group[:2] if len(results) == before else ():
                    _collect(query(method, f"{phrase} site:{domain}", per_group),
                             key, group, seen, results, min(limit, before + per_group))
        if not results:
            _collect(query("text", phrase, limit), "href", None, seen, results, limit)
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"
        primary_errors.append(error[:300])

    budget_exhausted = time.monotonic() > deadline
    primary_status = ("results" if results else
                      "incomplete" if budget_exhausted or (primary_errors and completed_searches) else
                      "error" if primary_errors else "no_results")
    if not results and primary_errors and not error:
        error = primary_errors[-1]

    fallback = None
    fallback_error = ""
    if not results:
        try:
            _collect(_wikipedia_urls(phrase, limit), "url", None, seen, results, limit)
            fallback = "wikipedia-api" if results else None
        except Exception as exc:
            fallback_error = f"{type(exc).__name__}: {exc}"[:300]
            error = error or fallback_error

    out = {"phrase": phrase, "search": mode, "results": results[:limit],
           "primary_search": {"status": primary_status, "errors": primary_errors,
                              "budget_exhausted": budget_exhausted},
           "result_source": "wikipedia" if fallback else "web" if results else "none"}
    if fallback_error:
        out["fallback_error"] = fallback_error
    if fallback:
        out["note"] = ("Web search did not return results; these come from Wikipedia's search. "
                       "See primary_search for errors or an exhausted search budget.")
    if error and not results:
        out["error"] = error
    return _dump(out)


# ---------------------------------------------------------------------------
# 2. Scraper
# ---------------------------------------------------------------------------

MAX_SCRAPE_URLS = 5
SCRAPE_BUDGET_S = 40.0
MAX_PAGE_BYTES = 2_000_000
# Reports (NASA NTRS, World Bank) are long PDFs; the same cap read_file uses for documents.
MAX_PDF_BYTES = 25_000_000
# A PDF is read page by page until there is this much text (several times the 5,000-character
# page maximum), and never past PDF_MAX_PAGES pages.
PDF_TEXT_TARGET = 15_000
PDF_MAX_PAGES = 15
# The whole PDF kept as an artifact of the run reads further: what the model gets is unchanged.
PDF_STORE_MAX_PAGES = 300
PDF_STORE_MAX_CHARS = 1_000_000
SCRAPE_OUTPUT_CAP = 12_000
_MAX_REDIRECTS = 5


def _fetch_page(url: str, client: httpx.Client) -> tuple[str, str, str | bytes]:
    """Fetch one page or PDF, checking every redirect hop; returns (final_url, kind, body):
    kind "html" with the decoded text, or "pdf" with the file's bytes."""
    current = url
    for hop in range(_MAX_REDIRECTS + 1):
        parts = urlparse(current)
        if parts.scheme not in ("http", "https"):
            raise ValueError("only http and https links can be read")
        if not _is_public_host(parts.hostname or ""):
            raise ValueError("address is not a public internet host")
        if not _robots_allowed(current, client, redirected=hop > 0):
            raise ValueError("the site's robots.txt does not allow reading this page")
        with client.stream("GET", current, headers=_sec_headers(current)) as response:
            if response.is_redirect:
                location = response.headers.get("location")
                if not location:
                    raise ValueError(f"redirect without a location (HTTP {response.status_code})")
                current = urljoin(current, location)
                continue
            if response.status_code >= 400:
                raise ValueError(f"HTTP {response.status_code}")
            ctype = response.headers.get("content-type", "").lower()
            is_pdf = "application/pdf" in ctype or (
                "octet-stream" in ctype and urlparse(current).path.lower().endswith(".pdf"))
            if ctype and not is_pdf and not any(t in ctype for t in ("text/html", "application/xhtml", "text/plain")):
                raise ValueError(f"not a web page or PDF ({ctype.split(';')[0]})")
            limit = MAX_PDF_BYTES if is_pdf else MAX_PAGE_BYTES
            body = bytearray()
            for chunk in response.iter_bytes():
                body.extend(chunk)
                if len(body) > limit:
                    if is_pdf:  # a cut PDF cannot be opened
                        raise ValueError(f"the PDF is larger than {MAX_PDF_BYTES // 1_000_000} MB")
                    break
            if is_pdf or bytes(body[:5]) == b"%PDF-":
                return current, "pdf", bytes(body)
            encoding = response.encoding or "utf-8"
            return current, "html", bytes(body[:MAX_PAGE_BYTES]).decode(encoding, errors="replace")
    raise ValueError("too many redirects")


def _pdf_text(data: bytes) -> tuple[str, str]:
    """(title, text) of a PDF's first pages, with PyMuPDF. Text PDFs only: no OCR."""
    title, text, _ = _pdf_read(data)
    return title, text


def _pdf_read(data: bytes, keep_all: bool = False) -> tuple[str, str, str]:
    """(title, text, full_text) of a PDF. ``text`` is the first pages (up to PDF_MAX_PAGES, stopping once there
    are PDF_TEXT_TARGET characters): what the model is given. With ``keep_all``, ``full_text`` reads on, up to
    PDF_STORE_MAX_PAGES pages and PDF_STORE_MAX_CHARS characters, for the run's artifact; otherwise ''."""
    try:
        import fitz  # PyMuPDF, imported lazily like trafilatura
    except ImportError:
        raise ValueError("reading PDFs needs the pymupdf package")
    try:
        doc = fitz.open(stream=data, filetype="pdf")
    except Exception:
        raise ValueError("could not read the PDF")
    try:
        if doc.needs_pass:
            raise ValueError("the PDF is password-protected")
        parts: list[str] = []
        every: list[str] = []
        size = every_size = 0
        shown_done = False
        last_page = min(doc.page_count, PDF_STORE_MAX_PAGES if keep_all else PDF_MAX_PAGES)
        for index in range(last_page):
            page_text = doc[index].get_text() or ""
            if not shown_done:
                parts.append(page_text)
                size += len(page_text)
                shown_done = size >= PDF_TEXT_TARGET or index + 1 >= PDF_MAX_PAGES
            if keep_all:
                every.append(page_text)
                every_size += len(page_text)
                if every_size >= PDF_STORE_MAX_CHARS:
                    break
            elif shown_done:
                break
        title = " ".join(str((doc.metadata or {}).get("title") or "").split())
    except ValueError:
        raise
    except Exception:
        raise ValueError("could not read the PDF")
    finally:
        doc.close()
    raw = re.sub(r"(\w)-\n(\w)", r"\1\2", "\n".join(parts))  # words hyphenated across lines
    text = " ".join(raw.split())
    if not text:
        raise ValueError("the PDF has no text layer (it may be a scan)")
    full_text = " ".join(re.sub(r"(\w)-\n(\w)", r"\1\2", "\n".join(every)).split())[:PDF_STORE_MAX_CHARS] \
        if keep_all else ""
    return _pdf_title(title, raw), text, full_text


def _pdf_title(title: str, raw: str) -> str:
    """A PDF's title: its metadata title, or the first real line of its text when that is missing or is
    a file name or template name ("Templates", "Microsoft Word - x.doc")."""
    if len(title.split()) < 2 or title.lower().endswith((".doc", ".docx", ".pdf", ".tex")) or \
            title.lower().startswith("microsoft word"):
        title = next((" ".join(line.split()) for line in raw.splitlines() if len(line.strip()) > 3), "")
    return title[:200]


def _pdf_pages(data: bytes) -> tuple[str, list[str]]:
    """(title, page texts) of a PDF, page by page, up to PDF_STORE_MAX_PAGES pages and PDF_STORE_MAX_CHARS
    characters in all: for searching inside it and citing a page. Text PDFs only: no OCR."""
    try:
        import fitz  # PyMuPDF, imported lazily like trafilatura
    except ImportError:
        raise ValueError("reading PDFs needs the pymupdf package")
    try:
        doc = fitz.open(stream=data, filetype="pdf")
    except Exception:
        raise ValueError("could not read the PDF")
    try:
        if doc.needs_pass:
            raise ValueError("the PDF is password-protected")
        pages: list[str] = []
        start: list[str] = []
        size = 0
        for index in range(min(doc.page_count, PDF_STORE_MAX_PAGES)):
            raw = doc[index].get_text() or ""
            if index < 2:
                start.append(raw)
            text = " ".join(re.sub(r"(\w)-\n(\w)", r"\1\2", raw).split())
            pages.append(text)
            size += len(text)
            if size >= PDF_STORE_MAX_CHARS:
                break
        title = " ".join(str((doc.metadata or {}).get("title") or "").split())
    except ValueError:
        raise
    except Exception:
        raise ValueError("could not read the PDF")
    finally:
        doc.close()
    if not any(pages):
        raise ValueError("the PDF has no text layer (it may be a scan)")
    return _pdf_title(title, "\n".join(start)), pages


def _strip_tags(html: str) -> str:
    html = re.sub(r"(?is)<(script|style|noscript|nav|footer|header|svg)[^>]*>.*?</\1>", " ", html)
    text = re.sub(r"(?s)<[^>]+>", " ", html)
    return " ".join(_unescape(text).replace("\xa0", " ").split())


def _page_text(html: str, url: str) -> tuple[str, str, dict]:
    """(title, main text, metadata) of a page; metadata holds the author, date and site name the
    page declares, when it does (citations are built from them)."""
    title, text, info = "", "", {}
    try:
        import trafilatura

        text = trafilatura.extract(html, url=url, include_comments=False, include_tables=True) or ""
        meta = trafilatura.extract_metadata(html)
        title = (getattr(meta, "title", None) or "") if meta else ""
        for key, attribute in (("author", "author"), ("date", "date"), ("site", "sitename")):
            value = " ".join(str(getattr(meta, attribute, None) or "").split()) if meta else ""
            if value:
                info[key] = value[:200]
    except Exception:
        text = ""
    if not title:
        match = re.search(r"(?is)<title[^>]*>(.*?)</title>", html)
        title = " ".join(match.group(1).split()) if match else ""
    if not text.strip():
        text = _strip_tags(html)
    return title.strip(), text.strip(), info


def _scrape_one(url: str) -> dict:
    with _client(follow_redirects=False) as client:
        final_url, kind, body = _fetch_page(url, client)
    full_text = ""
    if kind == "pdf":
        (title, text, full_text), info = _pdf_read(body, keep_all=True), {}
    else:
        # SEC EDGAR documents start with an SGML header (<DOCUMENT><TYPE>...) before their HTML,
        # which keeps trafilatura from finding the text.
        start = body.lower().find("<html") if re.match(r"\s*<DOCUMENT>", body) else -1
        title, text, info = _page_text(body[start:] if start > 0 else body, final_url)
    if not text:
        raise ValueError("no readable text on the page")
    # A signed storage link (NASA NTRS sends PDFs from one) expires: keep the link that was given,
    # which is also the one the database result lists, so the page can be cited and matched to it.
    if re.search(r"[?&](?:X-Amz-Signature|Signature|Expires)=", final_url, re.IGNORECASE):
        final_url = url
    # After a redirect (World Bank PDFs move to documents1.worldbank.org) the link that was given
    # still names the page: a database result lists that one.
    given = {"requested_url": url} if final_url != url else {}
    # full_text (PDFs only) is the longer read kept for the run's artifact; it never reaches the model.
    whole = {"full_text": full_text} if full_text and full_text != text else {}
    pdf = {"is_pdf": True} if kind == "pdf" else {}  # for the artifact's kind; never shown to the model
    return {"url": final_url, **given, "source": _host(final_url), "title": title, **info, "text": text, **whole,
            **pdf}


@tool
def scrape_urls(urls: str, max_chars_per_page: str = "2500") -> str:
    """Read up to 5 web pages or PDFs and return each one's main text, without menus or ads.

    urls can be anything containing links: a JSON list, the output of
    internet_Search_URL_finder, or plain text. PDFs (reports, papers) are read from their
    first pages; pages whose robots.txt forbids reading, non-public addresses and other
    files are skipped. requested_url is the link that was given, when a redirect changed it.
    Returns JSON: {pages: [{url, requested_url?, source, title, author?, date?, site?, chars,
    truncated, text}], failed: [{url, reason}]}.
    """
    found = [u for u in _extract_urls(urls) if urlparse(u).scheme in ("http", "https")]
    skipped = found[MAX_SCRAPE_URLS:]
    targets = found[:MAX_SCRAPE_URLS]
    per_page = _int_arg(max_chars_per_page, 2500, 500, 5000)
    if not targets:
        return _dump({"pages": [], "failed": [],
                      "error": "No http(s) links found in 'urls'. Pass the URLs to read."})

    outcomes: dict[str, dict] = {}
    pool = ThreadPoolExecutor(max_workers=min(5, len(targets)))
    futures = {pool.submit(_scrape_one, url): url for url in targets}
    try:
        for future in as_completed(futures, timeout=SCRAPE_BUDGET_S):
            url = futures[future]
            try:
                outcomes[url] = {"ok": future.result()}
            except Exception as exc:
                reason = str(exc) or type(exc).__name__
                if isinstance(exc, httpx.TimeoutException):
                    reason = "timed out"
                elif isinstance(exc, httpx.HTTPError):
                    reason = f"{type(exc).__name__}: {exc}"
                outcomes[url] = {"error": reason}
    except TimeoutError:
        pass
    finally:
        pool.shutdown(wait=False, cancel_futures=True)

    good = [outcomes[u]["ok"] for u in targets if "ok" in outcomes.get(u, {})]
    for page in good:
        # Each page's whole text, kept for the run (stored here: the reading threads have no run context).
        _store_found(page.get("full_text") or page["text"], title=page.get("title") or page["url"],
                     kind="pdf_text" if page.get("is_pdf") else "web_page",
                     source_url=page.get("requested_url") or page["url"])
    # Share the output cap between the pages that worked.
    if good:
        per_page = min(per_page, max(500, (SCRAPE_OUTPUT_CAP - 1500) // len(good)))
    pages = []
    for page in good:
        text, truncated = _cap(page["text"], per_page)
        pages.append({**{k: page[k] for k in ("url", "source", "title")},
                      **{k: page[k] for k in ("requested_url", "author", "date", "site") if page.get(k)},
                      "chars": len(page["text"]), "truncated": truncated, "text": text})
    failed = [{"url": u, "reason": outcomes.get(u, {}).get("error", "timed out")}
              for u in targets if "ok" not in outcomes.get(u, {})]
    failed += [{"url": u, "reason": f"over the {MAX_SCRAPE_URLS}-page limit"} for u in skipped]
    return _dump({"pages": pages, "failed": failed})


# ---------------------------------------------------------------------------
# 2b. Looking inside one page or PDF: its links, its passages, a PDF's pages
# ---------------------------------------------------------------------------
# The Research Squad's Web Researcher and PDF Reader open one source at a time and look inside it: the
# links a start page points to, the passages of a long page about a subtopic, the pages of a PDF that
# match. scrape_urls shows only the start of a page; these tools search its whole text. Each document
# is fetched once and kept for a while under the link given, so the next look downloads nothing.

DOC_CACHE_MAX = 16
DOC_CACHE_MAX_BYTES = 150_000_000  # the PDFs' bytes kept for saving them in a later run
# Every PDF opened during a squad run is saved once in the file manager's folder (its active root), under
# research_pdfs/<topic>_<date>/<subtopic>_<title>.pdf; outside a squad run nothing is saved.
PDF_SAVE_FOLDER = "research_pdfs"
BRIEF_TOOL = "research_task_brief"  # what Novous records when it hands a Research Squad member a task
PAGE_LINKS_MAX = 40
FIND_MAX_PASSAGES = 8
FIND_PASSAGE_CHARS = 450
FIND_MAX_TERMS = 8
PDF_READ_MAX_PAGES = 3
PDF_PAGE_CHARS = 3000
OPEN_FIRST_PAGE_CHARS = 1500
_DOWNLOAD_EXTENSIONS = (".doc", ".docx", ".xls", ".xlsx", ".csv", ".zip", ".ppt", ".pptx", ".odt", ".ods")
_FIND_STOP_WORDS = frozenset("a an and are as at be by for from how in into is it its of on or that the this "
                             "to with what why".split())
_A_RE = re.compile(r"(?is)<a\b[^>]*?\bhref\s*=\s*(?:\"([^\"]*)\"|'([^']*)'|([^\s>]+))[^>]*>(.*?)</a\s*>")

_doc_cache: "OrderedDict[str, dict]" = OrderedDict()
_doc_lock = threading.Lock()


def _current_run() -> str:
    try:
        from orchestration.interface_orchestration import telemetry_bus  # lazy: orchestration is above tools

        context = telemetry_bus.current_context()
        return str(context[0]) if context and context[0] else ""
    except Exception:
        return ""


def _reason(exc: Exception) -> str:
    if isinstance(exc, httpx.TimeoutException):
        return "timed out"
    if isinstance(exc, httpx.HTTPError):
        return f"{type(exc).__name__}: {exc}"
    return str(exc) or type(exc).__name__


def _link_kind(url: str, text: str) -> str:
    path, words = urlparse(url).path.lower(), text.lower()
    if path.endswith(".pdf") or re.search(r"\bpdf\b", words):
        return "pdf"
    if path.endswith(_DOWNLOAD_EXTENSIONS) or "download" in words:
        return "download"
    return "page"


def _links(html: str, base: str) -> list[dict]:
    """Every distinct http(s) link of a page, with its text and kind, in page order."""
    found: list[dict] = []
    seen: set[str] = set()
    for match in _A_RE.finditer(html):
        href = _unescape((match.group(1) or match.group(2) or match.group(3) or "").strip())
        if not href or href.startswith(("#", "mailto:", "javascript:", "tel:", "data:")):
            continue
        url = urljoin(base, href).split("#")[0]
        if urlparse(url).scheme not in ("http", "https") or url in seen or url == base:
            continue
        seen.add(url)
        text = _strip_tags(match.group(4))[:150]
        found.append({"text": text, "url": url, "kind": _link_kind(url, text)})
    return found


def _slug(text, limit: int = 60) -> str:
    """Lower-case words joined by hyphens, accents dropped, at most ``limit`` characters (a file name part)."""
    plain = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode().lower()
    slug = re.sub(r"[^a-z0-9]+", "-", plain).strip("-")
    return slug[:limit].rstrip("-")


def _task_brief() -> dict:
    """The calling member's latest Research Squad task brief in this run ({topic, subtopic, ...}), or {}."""
    try:
        from orchestration.interface_orchestration import telemetry_bus, tool_results  # lazy: above tools

        context = telemetry_bus.current_context()
        if not context or not context[0]:
            return {}
        agent = str(context[1] or "")
        for result in reversed(tool_results(context[0])):
            if result.tool == BRIEF_TOOL and (not agent or not result.agent or result.agent == agent):
                data = json.loads(result.content)
                return data if isinstance(data, dict) else {}
    except Exception:
        pass
    return {}


def _save_pdf(doc: dict, data: bytes) -> tuple[str, str]:
    """Save a downloaded PDF in the file manager's folder, never over another file: (path inside the
    folder, '') or ('', why it was not saved). A failure never stops the PDF from being read."""
    try:
        from file_manager.interface_file_manager import file_backend  # lazy: file_manager is beside tools

        brief = _task_brief()
        day = dt.date.today().isoformat()
        topic = _slug(brief.get("topic"))
        folder = f"{PDF_SAVE_FOLDER}/{topic or 'unsorted'}_{day}"
        name = _slug(doc.get("title")) or _slug(urlparse(doc["url"]).path.rsplit("/", 1)[-1].removesuffix(".pdf")) \
            or "document"
        subtopic = str(brief.get("subtopic") or "")
        if re.fullmatch(r"S\d+(?:\.\d+)?", subtopic):
            name = f"{subtopic}_{name}"
        path = file_backend.unique_path(f"{folder}/{name}.pdf")
        return file_backend.write_bytes(path, data)["path"], ""
    except Exception as exc:
        return "", _reason(exc)


def _saved(doc: dict) -> dict:
    """saved_to (or save_error) of a PDF in the current squad run, for the PDF tools' replies."""
    path, error = (doc.get("saved") or {}).get(_current_run(), ("", ""))
    return {"saved_to": path} if path else {"save_error": error} if error else {}


def _open_doc(url: str) -> dict:
    """One page or PDF, read whole: {url, requested_url?, kind, title, text, pages (PDF page texts, else
    None), links, info, data (a PDF's bytes)}. Kept under the link given; stored once per squad run as an
    artifact, and a PDF saved once per squad run in the file manager's folder. Raises on failure, like
    _scrape_one."""
    run = _current_run()
    with _doc_lock:
        doc = _doc_cache.get(url)
        if doc is not None:
            _doc_cache.move_to_end(url)
    if doc is None:
        with _client(follow_redirects=False) as client:
            final_url, kind, body = _fetch_page(url, client)
        if kind == "pdf":
            title, pages = _pdf_pages(body)
            doc = {"url": final_url, "kind": "pdf", "title": title, "text": " ".join(pages), "pages": pages,
                   "links": [], "info": {}, "data": bytes(body)}
        else:
            start = body.lower().find("<html") if re.match(r"\s*<DOCUMENT>", body) else -1
            html = body[start:] if start > 0 else body
            title, text, info = _page_text(html, final_url)
            if not text:
                raise ValueError("no readable text on the page")
            doc = {"url": final_url, "kind": "html", "title": title, "text": text, "pages": None,
                   "links": _links(html, final_url), "info": info}
        if re.search(r"[?&](?:X-Amz-Signature|Signature|Expires)=", doc["url"], re.IGNORECASE):
            doc["url"] = url  # a signed storage link expires: keep the one given (see _scrape_one)
        if doc["url"] != url:
            doc["requested_url"] = url
        doc["stored_runs"], doc["saved"] = set(), {}
        with _doc_lock:
            _doc_cache[url] = doc
            while len(_doc_cache) > DOC_CACHE_MAX or (
                    len(_doc_cache) > 1 and sum(len(d.get("data") or b"") for d in _doc_cache.values()) > DOC_CACHE_MAX_BYTES):
                _doc_cache.popitem(last=False)
    if run and run not in doc["stored_runs"]:
        doc["stored_runs"].add(run)
        whole = "\n\n".join(f"[Page {number}] {text}" for number, text in enumerate(doc["pages"], 1)) \
            if doc["pages"] else doc["text"]
        _store_found(whole, title=doc["title"] or doc["url"], kind="pdf_text" if doc["pages"] else "web_page",
                     source_url=url)
    if run and doc.get("data") and run not in doc["saved"]:
        doc["saved"][run] = _save_pdf(doc, doc["data"])
    return doc


def _first_url(value) -> str:
    found = [u for u in _extract_urls(value) if urlparse(u).scheme in ("http", "https")]
    return found[0] if found else ""


def _find_terms(terms) -> list[str]:
    """The words to look for: separated by commas, semicolons or new lines; each kept as a phrase."""
    parts = (" ".join(part.split()).strip(" \"'") for part in re.split(r"[,;\n]", str(terms or "")))
    return list(dict.fromkeys(part for part in parts if part))[:FIND_MAX_TERMS]


def _term_words(term: str) -> list[str]:
    return [word for word in re.findall(r"[a-z0-9]+", term.lower()) if len(word) > 2 and word not in _FIND_STOP_WORDS]


def _passages(text: str, terms: list[str], limit: int, page: int | None = None) -> list[dict]:
    """Passages of ``text`` around the terms, best first (most distinct terms), each exact text from the
    source. A term found nowhere as a phrase is looked for word by word."""
    low = text.lower()
    hits: list[tuple[int, str]] = []
    for term in terms:
        spots = [(found.start(), term) for found in re.finditer(re.escape(term.lower()), low)]
        if not spots:
            spots = [(found.start(), word) for word in _term_words(term)
                     for found in re.finditer(rf"\b{re.escape(word)}", low)]
        hits.extend(spots)
    windows: list[dict] = []
    for at, term in sorted(hits):
        # A hit inside the last passage (or after a passage that already reaches the end) joins it.
        if windows and (at < windows[-1]["end"] - 40 or windows[-1]["end"] >= len(text)):
            windows[-1]["matched"].add(term)
            continue
        start = max(0, at - FIND_PASSAGE_CHARS // 3)
        windows.append({"start": start, "end": min(len(text), start + FIND_PASSAGE_CHARS), "matched": {term}})
    found: list[dict] = []
    seen: set[int] = set()
    for window in windows:
        start, end = window["start"], window["end"]
        if start in seen:
            continue
        seen.add(start)
        if start > 0:  # begin and end on whole words
            space = text.find(" ", start)
            start = space + 1 if 0 <= space < start + 40 else start
        if end < len(text):
            space = text.rfind(" ", start, end)
            end = space if space > start + 40 else end
        item = {"at": start, "text": text[start:end].strip(), "matched": sorted(window["matched"])}
        if page is not None:
            item = {"page": page, **item}
        found.append(item)
    found.sort(key=lambda item: (-len(item["matched"]), item.get("page") or 0, item["at"]))
    return found[:limit]


def _doc_passages(doc: dict, terms: list[str]) -> list[dict]:
    if not doc["pages"]:
        return _passages(doc["text"], terms, FIND_MAX_PASSAGES)
    found = [item for number, text in enumerate(doc["pages"], 1)
             for item in _passages(text, terms, FIND_MAX_PASSAGES, page=number)]
    found.sort(key=lambda item: (-len(item["matched"]), item["page"], item["at"]))
    return found[:FIND_MAX_PASSAGES]


def _page_numbers(value, count: int) -> list[int]:
    numbers: list[int] = []
    for first, last in re.findall(r"(\d+)(?:\s*(?:-|–|to)\s*(\d+))?", str(value or "")):
        low, high = int(first), int(last or first)
        numbers.extend(range(low, min(high, low + PDF_READ_MAX_PAGES - 1) + 1))
    return [number for number in dict.fromkeys(numbers) if 1 <= number <= count][:PDF_READ_MAX_PAGES]


def _looked_up(url, want_pdf: bool | None, tool_hint: str) -> tuple[dict | None, dict]:
    """(document, {}) or (None, the error reply's fields) for the look-inside tools."""
    target = _first_url(url)
    if not target:
        return None, {"url": str(url or ""), "error": "Give one http(s) link in url."}
    try:
        doc = _open_doc(target)
    except Exception as exc:
        return None, {"url": target, "error": _reason(exc)}
    if want_pdf is True and not doc["pages"]:
        return None, {"url": doc["url"], "title": doc["title"],
                      "error": f"This link is a web page, not a PDF: {tool_hint}"}
    if want_pdf is False and doc["pages"]:
        return None, {"url": doc["url"], "title": doc["title"],
                      "error": f"This link is a PDF: {tool_hint}"}
    return doc, {}


def _where(doc: dict) -> dict:
    return {"url": doc["url"], **({"requested_url": doc["requested_url"]} if doc.get("requested_url") else {}),
            "title": doc["title"]}


@tool
def page_links(url: str, contains: str = "") -> str:
    """List the links on one web page: to find the articles, reports and downloads that a start page,
    an index or a site's search page points to.

    contains: optional words, separated by commas; only links whose text or URL has one of them are
    listed (all links when empty). kind says whether a link is a page, a pdf or a download (doc, xls,
    csv, zip). Open a page link with find_in_page or scrape_urls, and a pdf link with open_pdf.
    Returns JSON: {url, requested_url?, title, links: [{text, url, kind}], total, shown, error?}.
    """
    doc, failed = _looked_up(url, False, "open it with open_pdf.")
    if doc is None:
        return _dump({"links": [], "total": 0, "shown": 0, "title": "", **failed})
    words = [word for term in _find_terms(contains) for word in [term.lower(), *_term_words(term)]]
    links = [link for link in doc["links"]
             if not words or any(word in f"{link['text']} {link['url']}".lower() for word in words)]
    shown = links[:PAGE_LINKS_MAX]
    return _dump({**_where(doc), "links": shown, "total": len(links), "shown": len(shown)})


@tool
def find_in_page(url: str, terms: str = "") -> str:
    """Search inside one web page or PDF for words, through its whole text (scrape_urls shows only the
    start of a page), and get the exact passages that contain them.

    terms: the words or phrases to look for, separated by commas, for example "business plan, funding".
    A phrase found nowhere is looked for word by word. Passages come best first (most terms matched);
    at is the passage's position in the text, and page its page when the link is a PDF. Left empty,
    the one passage is the start of the text (live run 4: a small model called it with the url alone).
    During a squad run a PDF is saved in the file manager's folder: saved_to is its path there.
    Returns JSON: {url, requested_url?, title, chars, terms: [str], passages: [{at, text, matched: [str]}],
    note?, saved_to?, save_error?, error?}.
    """
    wanted = _find_terms(terms)
    doc, failed = _looked_up(url, None, "")
    if doc is None:
        return _dump({"title": "", "chars": 0, "terms": wanted, "passages": [], **failed})
    if not wanted:
        start = _cap(doc["text"], FIND_PASSAGE_CHARS)[0]
        return _dump({**_where(doc), "chars": len(doc["text"]), "terms": [],
                      "passages": [{"at": 0, "text": start, "matched": []}] if start.strip() else [],
                      "note": "No terms were given, so this is the start of the text: give terms to search all of it.",
                      **_saved(doc)})
    passages = _doc_passages(doc, wanted)
    out = {**_where(doc), "chars": len(doc["text"]), "terms": wanted, "passages": passages, **_saved(doc)}
    if not passages:
        out["note"] = "None of the terms is in the text."
    return _dump(out)


@tool
def open_pdf(url: str) -> str:
    """Download and open one PDF (a report, paper or guide; at most 25 MB): its title, its number of
    pages and the start of its first page with text.

    Then search inside it with find_in_pdf and read its pages with read_pdf_pages, passing the same url.
    A scanned PDF (no text layer), a password-protected one or a larger file is reported in error.
    During a squad run the PDF is saved once in the file manager's folder, under
    research_pdfs/<topic>_<date>/<subtopic>_<title>.pdf: saved_to is its path there (save_error says why not).
    Returns JSON: {url, requested_url?, title, pages, chars, first_page, saved_to?, save_error?, error?}.
    """
    doc, failed = _looked_up(url, True, "read it with find_in_page or scrape_urls.")
    if doc is None:
        return _dump({"title": "", "pages": 0, "chars": 0, "first_page": "", **failed})
    first = next((text for text in doc["pages"] if text), "")
    return _dump({**_where(doc), "pages": len(doc["pages"]), "chars": len(doc["text"]),
                  "first_page": _cap(first, OPEN_FIRST_PAGE_CHARS)[0], **_saved(doc)})


@tool
def find_in_pdf(url: str, terms: str) -> str:
    """Search inside one PDF for words and get the pages where they are, each with the exact passage.

    terms: the words or phrases to look for, separated by commas, for example "AI agents, consulting".
    A phrase found nowhere is looked for word by word. Results come best first (most terms matched).
    Read a whole page with read_pdf_pages.
    Returns JSON: {url, requested_url?, title, pages, terms: [str], found: [{page, at, text, matched: [str]}],
    note?, saved_to?, save_error?, error?}.
    """
    wanted = _find_terms(terms)
    if not wanted:
        return _dump({"url": str(url or ""), "title": "", "pages": 0, "terms": [], "found": [],
                      "error": "Give the words to look for in terms, for example \"AI agents, consulting\"."})
    doc, failed = _looked_up(url, True, "search it with find_in_page.")
    if doc is None:
        return _dump({"title": "", "pages": 0, "terms": wanted, "found": [], **failed})
    found = _doc_passages(doc, wanted)
    out = {**_where(doc), "pages": len(doc["pages"]), "terms": wanted, "found": found, **_saved(doc)}
    if not found:
        out["note"] = "None of the terms is in the PDF's text."
    return _dump(out)


@tool
def read_pdf_pages(url: str, pages: str) -> str:
    """Read the text of up to 3 pages of one PDF, to quote it and cite the page.

    pages: page numbers, such as "3", "3, 7" or "3-5" (at most 3 pages a call; the first page is 1).
    Returns JSON: {url, requested_url?, title, pages, read: [{page, chars, truncated, text}], saved_to?,
    save_error?, error?}.
    """
    doc, failed = _looked_up(url, True, "read it with find_in_page or scrape_urls.")
    if doc is None:
        return _dump({"title": "", "pages": 0, "read": [], **failed})
    numbers = _page_numbers(pages, len(doc["pages"]))
    if not numbers:
        return _dump({**_where(doc), "pages": len(doc["pages"]), "read": [],
                      "error": f"Give page numbers from 1 to {len(doc['pages'])} in pages, for example \"3\" or \"3-5\"."})
    read = []
    for number in numbers:
        text, truncated = _cap(doc["pages"][number - 1], PDF_PAGE_CHARS)
        read.append({"page": number, "chars": len(doc["pages"][number - 1]), "truncated": truncated, "text": text})
    return _dump({**_where(doc), "pages": len(doc["pages"]), "read": read, **_saved(doc)})


# What each argument means, for the "## Available Tools" section of an agent's prompt (the catalog's
# shared PARAMETER_DESCRIPTIONS would give "url" and "pages" no wording, or the wrong one).
_ONE_LINK = "One http(s) link, exactly as a tool returned it."
_PDF_LINK = "The PDF's http(s) link, exactly as a tool returned it; the same link for open_pdf, find_in_pdf and read_pdf_pages."
_TERMS = "The words or phrases to look for, separated by commas, for example: business plan, funding."
page_links.parameter_descriptions = {
    "url": _ONE_LINK,
    "contains": "Optional words, separated by commas: only links whose text or URL has one of them are listed. Empty lists every link.",
}
find_in_page.parameter_descriptions = {
    "url": _ONE_LINK,
    "terms": f"{_TERMS} Empty gives the start of the text.",
}
open_pdf.parameter_descriptions = {"url": _PDF_LINK}
find_in_pdf.parameter_descriptions = {"url": _PDF_LINK, "terms": _TERMS}
read_pdf_pages.parameter_descriptions = {
    "url": _PDF_LINK,
    "pages": "Page numbers to read, for example 3, or 3, 7, or 3-5; at most 3 pages a call, the first page is 1.",
}


# ---------------------------------------------------------------------------
# 3. Factual lookup through free APIs
# ---------------------------------------------------------------------------

LOOKUP_ENTRY_CAP = 1500
LOOKUP_OUTPUT_CAP = 8000


def _get_json(client: httpx.Client, url: str, params: dict, timeout: float | None = None,
              headers: dict | None = None) -> dict | list:
    response = client.get(url, params=params, headers=headers,
                          timeout=httpx.USE_CLIENT_DEFAULT if timeout is None else timeout)
    response.raise_for_status()
    return response.json()


def _year(value) -> str:
    match = re.search(r"\b(\d{4})\b", str(value or ""))
    return match.group(1) if match else ""


def _https(url) -> str:
    return re.sub(r"^http://", "https://", str(url or "").strip(), flags=re.IGNORECASE)


def _apa_list(names: list[str]) -> list[str]:
    """APA 7 lists up to 20 authors; with more, the first 19 and the last (author_count says so)."""
    return names if len(names) <= 20 else names[:19] + names[-1:]


def _lookup_wikipedia(client, query, limit):
    data = _get_json(client, "https://en.wikipedia.org/w/api.php", {
        "action": "query", "format": "json", "formatversion": "2",
        "generator": "search", "gsrsearch": query, "gsrlimit": limit,
        "prop": "extracts|info", "exintro": "1", "explaintext": "1", "exlimit": "max",
        "inprop": "url", "redirects": "1",
    })
    pages = sorted((data.get("query") or {}).get("pages") or [], key=lambda p: p.get("index", 0))
    return [{"title": p.get("title", ""), "url": p.get("fullurl") or
             f"https://en.wikipedia.org/wiki/{p.get('title', '').replace(' ', '_')}",
             "text": p.get("extract", "")} for p in pages]


_WIKIDATA_FACTS = {
    "P31": "instance of", "P17": "country", "P36": "capital", "P569": "date of birth",
    "P570": "date of death", "P571": "founded", "P576": "dissolved", "P1082": "population",
    "P2046": "area", "P6": "head of government", "P35": "head of state", "P856": "website",
    "P106": "occupation", "P27": "citizenship", "P625": "coordinates",
}


def _claim_value(snak: dict):
    value = (snak.get("datavalue") or {}).get("value")
    kind = (snak.get("datavalue") or {}).get("type")
    if kind == "wikibase-entityid":
        return ("entity", value.get("id"))
    if kind == "time":
        return ("text", value.get("time", "").lstrip("+").split("T")[0])
    if kind == "quantity":
        return ("text", value.get("amount", "").lstrip("+"))
    if kind == "globecoordinate":
        return ("text", f"{value.get('latitude')}, {value.get('longitude')}")
    if kind in ("string", "external-id"):
        return ("text", str(value))
    if kind == "monolingualtext":
        return ("text", value.get("text", ""))
    return None


def _lookup_wikidata(client, query, limit):
    api = "https://www.wikidata.org/w/api.php"
    hits = _get_json(client, api, {"action": "wbsearchentities", "search": query, "language": "en",
                                   "format": "json", "limit": limit}).get("search") or []
    ids = [h["id"] for h in hits if h.get("id")]
    if not ids:
        return []
    entities = _get_json(client, api, {"action": "wbgetentities", "ids": "|".join(ids), "format": "json",
                                       "props": "labels|descriptions|claims", "languages": "en"}).get("entities") or {}
    raw: dict[str, dict[str, list]] = {}
    linked: set[str] = set()
    for qid in ids:
        claims = (entities.get(qid) or {}).get("claims") or {}
        facts: dict[str, list] = {}
        for prop, label in _WIKIDATA_FACTS.items():
            for claim in (claims.get(prop) or [])[:3]:
                value = _claim_value(claim.get("mainsnak") or {})
                if value:
                    facts.setdefault(label, []).append(value)
                    if value[0] == "entity":
                        linked.add(value[1])
        raw[qid] = facts
    labels: dict[str, str] = {}
    linked_ids = sorted(linked)
    for start in range(0, len(linked_ids), 50):
        chunk = _get_json(client, api, {"action": "wbgetentities", "ids": "|".join(linked_ids[start:start + 50]),
                                        "format": "json", "props": "labels", "languages": "en"}).get("entities") or {}
        for eid, ent in chunk.items():
            labels[eid] = ((ent.get("labels") or {}).get("en") or {}).get("value", eid)
    results = []
    for qid in ids:
        ent = entities.get(qid) or {}
        facts = {label: ", ".join(labels.get(v, v) if kind == "entity" else v for kind, v in values)
                 for label, values in raw[qid].items()}
        results.append({
            "title": ((ent.get("labels") or {}).get("en") or {}).get("value", qid),
            "url": f"https://www.wikidata.org/wiki/{qid}",
            "text": ((ent.get("descriptions") or {}).get("en") or {}).get("value", ""),
            "data": facts,
        })
    return results


def _lookup_scholar(client, query, limit):
    data = _get_json(client, "https://api.openalex.org/works", {"search": query, "per-page": limit})
    results = []
    for work in data.get("results") or []:
        inverted = work.get("abstract_inverted_index") or {}
        positions = sorted((pos, word) for word, spots in inverted.items() for pos in spots)
        authorships = work.get("authorships") or []
        # APA 7 lists up to 20 authors; with more, the first 19 and the last (author_count says so).
        listed = authorships if len(authorships) <= 20 else authorships[:19] + authorships[-1:]
        authors = [a.get("author", {}).get("display_name", "") for a in listed]
        biblio = work.get("biblio") or {}
        pages = "-".join(p for p in (biblio.get("first_page"), biblio.get("last_page")) if p)
        source = ((work.get("primary_location") or {}).get("source") or {}).get("display_name") or ""
        # Everything an APA reference needs, so the model never has to fill gaps from memory.
        citation = {"year": work.get("publication_year"), "authors": ", ".join(a for a in authors if a),
                    "author_count": len(authorships), "journal": source, "volume": biblio.get("volume"),
                    "issue": biblio.get("issue"), "pages": pages, "doi": work.get("doi"),
                    "cited_by": work.get("cited_by_count")}
        results.append({
            "title": work.get("display_name") or work.get("title") or "",
            "url": work.get("doi") or work.get("id") or "",
            "text": " ".join(word for _, word in positions),
            "data": {k: v for k, v in citation.items() if v not in (None, "")},
        })
    return results


_ATOM = {"a": "http://www.w3.org/2005/Atom"}


def _lookup_arxiv(client, query, limit):
    response = client.get("https://export.arxiv.org/api/query",
                          params={"search_query": f"all:{query}", "max_results": limit})
    response.raise_for_status()
    root = ET.fromstring(response.content)
    results = []
    for entry in root.findall("a:entry", _ATOM):
        def field(name):
            node = entry.find(f"a:{name}", _ATOM)
            return " ".join((node.text or "").split()) if node is not None else ""
        authors = [" ".join((a.findtext("a:name", "", _ATOM)).split()) for a in entry.findall("a:author", _ATOM)][:5]
        results.append({"title": field("title"), "url": field("id"), "text": field("summary"),
                        "data": {"published": field("published")[:10], "authors": ", ".join(authors)}})
    return results


_NCBI = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"


def _pubmed_articles(client, pmids: list[str]) -> dict[str, dict]:
    """PubMed records by PMID, in the order NCBI returns them: title, abstract, year, journal."""
    if not pmids:
        return {}
    response = client.get(_NCBI + "efetch.fcgi", params={"db": "pubmed", "id": ",".join(pmids), "retmode": "xml"})
    response.raise_for_status()
    root = ET.fromstring(response.content)
    records: dict[str, dict] = {}
    for article in root.findall(".//PubmedArticle"):
        pmid = article.findtext(".//PMID", "")
        node = article.find(".//ArticleTitle")
        title = "".join(node.itertext()) if node is not None else ""
        abstract = " ".join("".join(part.itertext()) for part in article.findall(".//Abstract/AbstractText"))
        year = article.findtext(".//PubDate/Year", "") or article.findtext(".//PubDate/MedlineDate", "")[:4]
        records[pmid] = {"title": " ".join(title.split()), "abstract": " ".join(abstract.split()),
                         "year": year, "journal": article.findtext(".//Journal/Title", "")}
    return records


def _lookup_pubmed(client, query, limit):
    ids = (_get_json(client, _NCBI + "esearch.fcgi", {"db": "pubmed", "term": query, "retmode": "json",
                                                      "retmax": limit}).get("esearchresult") or {}).get("idlist") or []
    return [{"title": record["title"], "url": f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/", "text": record["abstract"],
             "data": {"year": record["year"], "journal": record["journal"]}}
            for pmid, record in _pubmed_articles(client, ids).items()]


def _ncbi_name(name: str) -> str:
    """'Puleh SS' -> 'Puleh, S. S.': NCBI writes the surname, then the initials run together."""
    parts = " ".join(str(name or "").split()).split(" ")
    if len(parts) >= 2 and parts[-1].isalpha() and parts[-1].isupper() and len(parts[-1]) <= 4:
        return f"{' '.join(parts[:-1])}, {' '.join(letter + '.' for letter in parts[-1])}"
    return " ".join(parts)


_TITLE_SMALL_WORDS = frozenset(("a", "an", "and", "as", "at", "by", "for", "from", "in", "of", "on", "or", "the",
                                "to", "with", "und", "der", "die", "das", "de", "la", "le", "et"))


def _journal_title(name: str) -> str:
    """'BMC public health' -> 'BMC Public Health' (NCBI lower-cases many journal names), without
    the abbreviation NCBI sometimes appends ('Breast cancer research : BCR')."""
    name = re.sub(r"\s+:\s+[A-Z][A-Z0-9&.\- ]{0,15}$", "", " ".join(str(name or "").split()))
    words = name.split(" ")
    keep = lambda i, word: (i > 0 and word in _TITLE_SMALL_WORDS) or not word[:1].islower()  # noqa: E731
    return " ".join(word if keep(i, word) else word[:1].upper() + word[1:] for i, word in enumerate(words) if word)


def _lookup_pmc(client, query, limit):
    """PubMed Central (free full-text papers): citation data from esummary, abstracts from PubMed.
    PMC's article pages answer bots with a captcha, so there is no link to read the full text."""
    # Without sort=relevance PMC lists the newest papers that match any of the words.
    ids = (_get_json(client, _NCBI + "esearch.fcgi", {"db": "pmc", "term": query, "retmode": "json", "retmax": limit,
                                                      "sort": "relevance"}).get("esearchresult") or {}).get("idlist") or []
    if not ids:
        return []
    summary =_get_json(client, _NCBI + "esummary.fcgi", {"db": "pmc", "id": ",".join(ids), "retmode": "json"})
    docs = [doc for doc in ((summary.get("result") or {}).get(uid) for uid in ids) if isinstance(doc, dict)]

    def article_id(doc: dict, kind: str) -> str:
        return next((str(a.get("value") or "") for a in doc.get("articleids") or [] if a.get("idtype") == kind), "")

    abstracts = _pubmed_articles(client, [pmid for pmid in (article_id(doc, "pmid") for doc in docs) if pmid])
    results = []
    for doc in docs:
        people = [str(a.get("name") or "") for a in doc.get("authors") or []
                  if a.get("name") and a.get("authtype", "Author") == "Author"]
        doi, pmcid, pmid = article_id(doc, "doi"), article_id(doc, "pmcid"), article_id(doc, "pmid")
        doi_url = f"https://doi.org/{doi}" if doi else ""
        citation = {"year": _year(doc.get("pubdate") or doc.get("epubdate")),
                    "authors": "; ".join(_ncbi_name(name) for name in _apa_list(people)), "author_count": len(people),
                    "journal": _journal_title(doc.get("fulljournalname") or doc.get("source") or ""),
                    "volume": doc.get("volume"), "issue": doc.get("issue"), "pages": doc.get("pages"),
                    "doi": doi_url, "pmcid": pmcid or f"PMC{doc.get('uid', '')}"}
        results.append({
            "title": " ".join(str(doc.get("title") or "").split()),
            "url": doi_url or f"https://pmc.ncbi.nlm.nih.gov/articles/{citation['pmcid']}/",
            "text": (abstracts.get(pmid) or {}).get("abstract", ""),
            "data": {k: v for k, v in citation.items() if v not in (None, "")},
        })
    return results


# Longer phrases first so "gdp per capita" wins over "gdp".
_WB_INDICATORS = [
    ("gdp per capita", "NY.GDP.PCAP.CD"), ("gdp growth", "NY.GDP.MKTP.KD.ZG"), ("gdp", "NY.GDP.MKTP.CD"),
    ("life expectancy", "SP.DYN.LE00.IN"), ("population", "SP.POP.TOTL"),
    ("inflation", "FP.CPI.TOTL.ZG"), ("unemployment", "SL.UEM.TOTL.ZS"),
    ("literacy", "SE.ADT.LITR.ZS"), ("poverty", "SI.POV.DDAY"), ("internet", "IT.NET.USER.ZS"),
    ("electricity", "EG.ELC.ACCS.ZS"), ("exports", "NE.EXP.GNFS.CD"), ("imports", "NE.IMP.GNFS.CD"),
    ("debt", "GC.DOD.TOTL.GD.ZS"), ("fertility", "SP.DYN.TFRT.IN"), ("infant mortality", "SP.DYN.IMRT.IN"),
]
_wb_countries: dict[str, str] = {}


def _wb_country(client, query: str) -> tuple[str, str] | None:
    if not _wb_countries:
        data = _get_json(client, "https://api.worldbank.org/v2/country", {"format": "json", "per_page": 400})
        for c in (data[1] if isinstance(data, list) and len(data) > 1 else []) or []:
            if (c.get("region") or {}).get("value") != "Aggregates" or c.get("id") == "WLD":
                _wb_countries[c["name"].lower()] = c["id"]
    text = " " + re.sub(r"[^\w\s]", " ", query.lower()) + " "
    for name in sorted(_wb_countries, key=len, reverse=True):
        if f" {name} " in text:
            return name, _wb_countries[name]
    # ISO3 codes count only when written in capitals ("GDP MEX"), so "can" is not Canada.
    codes = set(_wb_countries.values())
    for token in re.findall(r"\b[A-Z]{3}\b", query):
        if token in codes and token != "GDP":
            return token.lower(), token
    return None


def _lookup_worldbank(client, query, limit):
    lowered = query.lower()
    indicator = next((code for phrase, code in _WB_INDICATORS if phrase in lowered), None)
    if not indicator:
        raise ValueError("Name an indicator: " + ", ".join(p for p, _ in _WB_INDICATORS) + ".")
    country = _wb_country(client, query)
    if not country:
        raise ValueError("Name a country, for example 'GDP Mexico'.")
    data = _get_json(client, f"https://api.worldbank.org/v2/country/{country[1]}/indicator/{indicator}",
                     {"format": "json", "mrv": 5})
    rows = data[1] if isinstance(data, list) and len(data) > 1 and data[1] else []
    if not rows:
        return []
    series = {r.get("date"): r.get("value") for r in rows}
    first = rows[0]
    return [{
        "title": f"{(first.get('indicator') or {}).get('value', indicator)} - {(first.get('country') or {}).get('value', '')}",
        "url": f"https://data.worldbank.org/indicator/{indicator}?locations={first.get('countryiso3code') or country[1]}",
        "text": "",
        "data": series,
    }]


def _text_of(value) -> str:
    """A field the World Bank API sends as text, a list or {"cdata!": text}."""
    if isinstance(value, dict):
        value = value.get("cdata!") or value.get("authr") or next(iter(value.values()), "")
    if isinstance(value, list):
        value = "; ".join(_text_of(item) for item in value)
    return " ".join(str(value or "").split())


def _lookup_worldbank_reports(client, query, limit):
    """World Bank Documents & Reports: economic and policy reports, each with its PDF."""
    data = _get_json(client, "https://search.worldbank.org/api/v3/wds", {
        "format": "json", "qterm": query, "rows": limit,
        "fl": "display_title,docdt,docty,authr,repnb,abstracts,pdfurl,url,count",
    }, timeout=25.0)
    documents = data.get("documents") if isinstance(data, dict) else None
    results = []
    # The documents mapping also carries a "facets" entry; the reports' keys start with "D".
    for key, doc in (documents or {}).items():
        if not key.startswith("D") or not isinstance(doc, dict):
            continue
        pdf = _https(doc.get("pdfurl"))
        info = {"year": _year(doc.get("docdt")), "type": _text_of(doc.get("docty")),
                "report_number": _text_of(doc.get("repnb")), "countries": _text_of(doc.get("count")),
                "authors": _text_of(doc.get("authr")), "read": pdf}
        results.append({
            "title": _text_of(doc.get("display_title")),
            "url": _https(doc.get("url")) or pdf,
            "text": _text_of(doc.get("abstracts")),
            "data": {k: v for k, v in info.items() if v},
        })
    return results


def _lookup_ntrs(client, query, limit):
    """NASA Technical Reports Server: reports, papers and presentations, with PDF links."""
    data = _get_json(client, "https://ntrs.nasa.gov/api/citations/search",
                     {"q": query, "page.size": limit}, timeout=25.0)
    results = []
    for record in data.get("results") or []:
        record_id = str(record.get("id") or "")
        if not record_id:
            continue
        ordered = sorted(record.get("authorAffiliations") or [], key=lambda a: a.get("sequence", 0))
        # NTRS writes "Surname, Given"; "; " keeps those commas inside each name.
        authors = [" ".join(str(((a.get("meta") or {}).get("author") or {}).get("name") or "").split())
                   for a in ordered]
        authors = [name for name in authors if name]
        publications = [p for p in record.get("publications") or [] if isinstance(p, dict)]
        date = (publications[0].get("publicationDate") if publications else "") or record.get("distributionDate")
        pdf = ""
        for download in record.get("downloads") or []:
            links = download.get("links") or {}
            link = links.get("pdf") or (links.get("original") if "pdf" in str(download.get("mimetype")) else "")
            if link:
                pdf = urljoin("https://ntrs.nasa.gov/", link)
                break
        info = {"year": _year(date), "authors": "; ".join(_apa_list(authors)), "author_count": len(authors),
                "type": str(record.get("stiType") or "").replace("_", " ").capitalize(),
                "center": str((record.get("center") or {}).get("name") or ""), "document_id": record_id,
                "read": pdf}
        results.append({
            "title": " ".join(str(record.get("title") or "").split()),
            "url": f"https://ntrs.nasa.gov/citations/{record_id}",
            "text": " ".join(str(record.get("abstract") or "").split()),
            "data": {k: v for k, v in info.items() if v},
        })
    return results


SEC_FORMS = "10-K,10-Q,8-K,20-F"
SEC_FORM_NAMES = {"10-K": "annual report", "20-F": "annual report", "10-Q": "quarterly report",
                  "8-K": "current report"}
SEC_YEARS = 5  # full-text search looks back this many years; older filings rarely help a review


def _sec_title(source: dict) -> str:
    """'Form 10-K annual report for the period ending 2025-12-31', or for an 8-K exhibit
    'Form 8-K current report of 2026-03-12, exhibit EX-99.1 (Press release)'."""
    form, period = str(source.get("form") or ""), str(source.get("period_ending") or "")
    title = f"Form {form} {SEC_FORM_NAMES.get(form, 'filing')}".strip() if form else "SEC filing"
    if period:  # an 8-K's "period" is the date of the event it reports
        title += f" of {period}" if form == "8-K" else f" for the period ending {period}"
    kind = str(source.get("file_type") or "")
    if kind and kind != form:
        description = " ".join(str(source.get("file_description") or "").split())
        same = lambda text: re.sub(r"[^a-z0-9]", "", text.lower()).replace("exhibit", "ex")  # noqa: E731
        title += f", exhibit {kind}"
        if description and same(description) != same(kind):
            title += f" ({description.capitalize()})"
    return title


def _lookup_edgar(client, query, limit):
    """SEC EDGAR full-text search over annual (10-K, 20-F), quarterly (10-Q) and current (8-K)
    reports. It finds documents, not snippets: the page reader reads the filing."""
    today = dt.date.today()
    url = "https://efts.sec.gov/LATEST/search-index"
    data = _get_json(client, url, {
        "q": query, "forms": SEC_FORMS, "dateRange": "custom",
        "startdt": (today - dt.timedelta(days=round(365.25 * SEC_YEARS))).isoformat(), "enddt": today.isoformat(),
    }, headers=_sec_headers(url))
    # One hit per file; keep one per filing, preferring its main document over an exhibit.
    filings: dict[str, tuple[dict, str]] = {}
    for hit in (data.get("hits") or {}).get("hits") or []:
        source = hit.get("_source") or {}
        accession, _, filename = str(hit.get("_id") or "").partition(":")
        if not accession or not filename or not source.get("ciks"):
            continue
        main = source.get("file_type") == source.get("form")
        if accession not in filings or (main and filings[accession][0].get("file_type") != filings[accession][0].get("form")):
            filings[accession] = (source, filename)
    results = []
    for accession, (source, filename) in list(filings.items())[:limit]:
        cik = str(source["ciks"][0]).strip().lstrip("0") or "0"  # the archive path drops leading zeros
        link = f"https://www.sec.gov/Archives/edgar/data/{cik}/{accession.replace('-', '')}/{filename}"
        display = str((source.get("display_names") or [""])[0])
        company = re.sub(r"\s*\(CIK \d+\)", "", display)
        company = " ".join(re.sub(r"\s*\([A-Z0-9.\-]{1,12}(?:,\s*[A-Z0-9.\-]{1,12})*\)\s*$", "", company).split())
        info = {"company": company, "form": str(source.get("form") or ""), "filed": str(source.get("file_date") or ""),
                "period": str(source.get("period_ending") or ""), "year": _year(source.get("file_date")), "read": link}
        results.append({"title": _sec_title(source), "url": link, "text": "",
                        "data": {k: v for k, v in info.items() if v}})
    return results


def _lookup_books(client, query, limit):
    data = _get_json(client, "https://openlibrary.org/search.json",
                     {"q": query, "limit": limit, "fields": "key,title,author_name,first_publish_year,subject"})
    return [{"title": d.get("title", ""), "url": f"https://openlibrary.org{d.get('key', '')}",
             "text": ", ".join((d.get("subject") or [])[:10]),
             "data": {"authors": ", ".join((d.get("author_name") or [])[:3]),
                      "first_published": d.get("first_publish_year")}}
            for d in data.get("docs") or []]


# The wire services the news source searches first. Reuters forbids reading its pages (robots.txt
# and HTTP 401), so its articles are found and cited from their snippets but never offered to read.
NEWS_WIRES = ("apnews.com", "reuters.com")
_UNREADABLE_NEWS = ("reuters.com",)
GDELT_URL = "https://api.gdeltproject.org/api/v2/doc/doc"
GDELT_SPACING_S = 5.0  # GDELT allows one request every 5 seconds
_gdelt_lock = threading.Lock()
_gdelt_last = [0.0]


def _wire_news(query: str, limit: int) -> list[dict]:
    """AP and Reuters articles from the news search engine, with their dates and snippets. Each
    wire is searched on its own, AP first: together, Reuters crowds out AP, whose pages can be read."""
    engine, deadline = _ddgs(), time.monotonic() + SEARCH_BUDGET_S
    per_wire: list[list] = []
    failure: Exception | None = None
    for domain in NEWS_WIRES:
        try:
            hits = _search(engine, "news", f"{query} site:{domain}", limit, deadline)
        except Exception as exc:  # one wire failing should not lose the other
            failure = exc
            continue
        # Engines mix in other sites; keep the wire's own articles.
        per_wire.append([item for item in hits if isinstance(item, dict) and _on_site(
            _host(str(item.get("url") or item.get("href") or "")), (domain,))])
    if not any(per_wire) and failure is not None:
        raise failure
    # Take the wires in turn (AP, Reuters, AP, ...) so both appear in a short list.
    items = [hits[i] for i in range(limit) for hits in per_wire if i < len(hits)]
    results: list[dict] = []
    for item in items:
        url = str(item.get("url") or item.get("href") or "").strip()
        host = _host(url)
        if any(r["url"] == url for r in results):
            continue
        info = {"date": str(item.get("date") or "")[:10], "site": host,
                "read": "" if _on_site(host, _UNREADABLE_NEWS) else url}
        results.append({"title": " ".join(str(item.get("title") or "").split()), "url": url,
                        "text": " ".join(str(item.get("body") or "").split()),
                        "data": {k: v for k, v in info.items() if v}})
    return results[:limit]


def _gdelt_news(client, query: str, limit: int) -> list[dict]:
    """Articles from every news site GDELT watches, newest first. Calls are kept 5 seconds apart
    and a rate-limit answer is retried once."""
    params = {"query": f"{query} sourcelang:english", "mode": "artlist", "format": "json",
              "maxrecords": max(limit, 3), "sort": "datedesc"}
    for attempt in range(2):
        with _gdelt_lock:
            wait = _gdelt_last[0] + GDELT_SPACING_S - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            try:
                response = client.get(GDELT_URL, params=params, timeout=25.0)  # GDELT is slow
            finally:
                _gdelt_last[0] = time.monotonic()
        if response.status_code == 429 and attempt == 0:
            continue
        response.raise_for_status()
        try:
            data = response.json()
        except ValueError:  # GDELT answers rate limits and bad queries with plain text
            raise ValueError(" ".join(response.text.split())[:200] or "GDELT returned no data")
        return [{"title": a.get("title", ""), "url": a.get("url", ""), "text": "",
                 "data": {k: v for k, v in {"date": a.get("seendate", ""), "site": a.get("domain", ""),
                          "read": "" if _on_site(str(a.get("domain") or ""), _UNREADABLE_NEWS)
                          else a.get("url", "")}.items() if v}}
                for a in (data.get("articles") or [])[:limit]]
    return []


def _lookup_news(client, query, limit):
    """AP and Reuters first; when they have nothing, every news site GDELT watches."""
    try:
        results = _wire_news(query, limit)
    except Exception:
        results = []  # the news engine is rate-limited now and then; GDELT is the fallback
    return results or _gdelt_news(client, query, limit)


_LOOKUPS = {
    "wikipedia": _lookup_wikipedia,
    "wikidata": _lookup_wikidata,
    "scholar": _lookup_scholar,
    "arxiv": _lookup_arxiv,
    "pubmed": _lookup_pubmed,
    "pmc": _lookup_pmc,
    "worldbank": _lookup_worldbank,
    "worldbank_reports": _lookup_worldbank_reports,
    "ntrs": _lookup_ntrs,
    "edgar": _lookup_edgar,
    "books": _lookup_books,
    "news": _lookup_news,
}


@tool
def factual_lookup(query: str, source: str = "wikipedia", max_results: str = "3") -> str:
    """Look up facts in free public databases and return short texts with their URLs, no scraping needed.

    source: wikipedia (article intros, the default), wikidata (structured facts such as
    dates, population, capital), scholar (OpenAlex papers with abstracts), arxiv (science
    preprints), pubmed (medical abstracts), pmc (PubMed Central papers with full citation
    details and abstracts), worldbank (country statistics, e.g. 'GDP per capita Mexico'),
    worldbank_reports (World Bank economic and policy reports), ntrs (NASA technical
    reports), edgar (SEC company filings such as 10-K annual reports), books (Open
    Library), news (AP and Reuters articles, else GDELT). A result whose data has a read
    link (a PDF, filing or article) can be passed to scrape_urls to read its text.
    Returns JSON: {query, source, results: [{title, url, text, data?}], error?}.
    """
    text = " ".join(str(query or "").split())
    name = str(source or "wikipedia").strip().lower()
    limit = _int_arg(max_results, 3, 1, 10)
    out: dict = {"query": text, "source": name, "results": []}
    if not text:
        out["error"] = "Provide a non-empty 'query'."
        return _dump(out)
    lookup = _LOOKUPS.get(name)
    if lookup is None:
        out["error"] = f"Unknown source '{name}'. Use one of: {', '.join(_LOOKUPS)}."
        return _dump(out)
    try:
        with _client() as client:
            results = lookup(client, text, limit)[:limit]
    except Exception as exc:
        if isinstance(exc, httpx.HTTPStatusError):
            host = _host(str(exc.request.url))
            message = f"HTTP {exc.response.status_code} from {host}"
            if exc.response.status_code == 403 and _on_site(host, ("sec.gov",)):
                message += (f". The SEC asks automated clients to name a contact: the user can set the "
                            f"{SEC_USER_AGENT_ENV} environment variable to 'Name contact-email' and restart Novous")
        elif isinstance(exc, httpx.TimeoutException):
            message = "the source timed out"
        else:
            message = str(exc) or type(exc).__name__
        out["error"] = message
        return _dump(out)

    if results:
        # Every result, uncut, kept for the run (the reply below is cut to fit the model's context).
        _store_found(json.dumps({"query": text, "source": name, "results": results}, ensure_ascii=False, indent=1,
                                default=str),
                     kind="lookup_result", title=f"{name}: {text}", mime_type="application/json")
    budget = LOOKUP_OUTPUT_CAP
    for item in results:
        entry_cap = max(200, min(LOOKUP_ENTRY_CAP, budget // max(1, len(results))))
        item["text"], _ = _cap(str(item.get("text") or ""), entry_cap)
        if not item.get("data"):
            item.pop("data", None)
        out["results"].append(item)
    if not out["results"]:
        out["error"] = "Nothing found. Try other words or another source."
    return _dump(out)
