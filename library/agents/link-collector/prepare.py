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
    """List the links on the one page (locked to the task URL); each link is its own group."""
    url = str(task.input.get("url") or "").strip()
    if not url:
        return PreparedOptions()
    data = _load(context.tool("page_links", url=url, contains=_keywords(task.question)))
    if not isinstance(data, dict) or data.get("error"):
        return PreparedOptions()
    groups = []
    for link in data.get("links") or []:
        if not isinstance(link, dict) or not link.get("url"):
            continue
        text = str(link.get("text") or link.get("url"))
        groups.append({"url": link["url"], "title": text, "passages": [text]})
    return options(groups, max_groups=10, cap_chars=6000)
