from __future__ import annotations

import json
import re

from parts import PreparedOptions, options

_STOP = {"the", "a", "an", "of", "to", "in", "on", "for", "and", "or", "what", "is", "are", "how",
         "why", "when", "where", "which", "this", "that", "its", "it", "by", "with", "as", "at"}


def _load(raw):
    try:
        return json.loads(raw) if raw else {}
    except (ValueError, TypeError):
        return {}


def _keywords(question):
    words = re.findall(r"[A-Za-z0-9]+", str(question or "").lower())
    kept = [w for w in words if w not in _STOP and len(w) > 2]
    return ", ".join(dict.fromkeys(kept)) or str(question or "").strip()


def prepare(task, context) -> PreparedOptions:
    """Search the one PDF (locked to its URL) and group matching passages by page."""
    url = str(task.input.get("pdf_url") or task.input.get("url") or "").strip()
    if not url:
        return PreparedOptions()
    data = _load(context.tool("find_in_pdf", url=url, terms=_keywords(task.question)))
    if not isinstance(data, dict) or data.get("error"):
        return PreparedOptions()
    title = str(data.get("title") or "")
    by_page = {}
    for found in data.get("found") or []:
        if not isinstance(found, dict) or not found.get("text"):
            continue
        by_page.setdefault(str(found.get("page") or ""), []).append(str(found["text"]))
    groups = [{"id": str(i + 1), "title": title, "url": url, "page": page, "passages": texts}
              for i, (page, texts) in enumerate(by_page.items())]
    return options(groups, max_groups=10, cap_chars=12000)
