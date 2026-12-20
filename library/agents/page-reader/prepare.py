"""Page Reader prepare: fetch the one page (locked to the task's URL) and letter its passages.

This is the agent's own input preparer, the code that used to live in a squad engine. It calls
``find_in_page`` through the context (the live tool in a run, or recorded evidence in Diagnostics) so
the same code builds the options either way.
"""

from __future__ import annotations

import json
import re

from parts import PreparedOptions, options

_STOP = {
    "the", "a", "an", "of", "to", "in", "on", "for", "and", "or", "what", "is", "are", "was", "were",
    "does", "do", "did", "how", "why", "when", "where", "which", "this", "that", "its", "it", "by",
    "with", "as", "at", "be", "from", "about",
}


def _keywords(question: str) -> str:
    words = re.findall(r"[A-Za-z0-9]+", question.lower())
    kept = [word for word in words if word not in _STOP and len(word) > 2]
    return ", ".join(dict.fromkeys(kept)) or question.strip()


def prepare(task, context) -> PreparedOptions:
    url = str(task.input.get("url") or "").strip()
    if not url:
        return PreparedOptions()
    raw = context.tool("find_in_page", url=url, terms=_keywords(task.question))
    try:
        data = json.loads(raw) if raw else {}
    except (ValueError, TypeError):
        data = {}
    if not isinstance(data, dict) or data.get("error"):
        return PreparedOptions()
    title = str(data.get("title") or "")
    passages = [str(p.get("text")) for p in (data.get("passages") or [])
                if isinstance(p, dict) and p.get("text")]
    if not passages:
        return PreparedOptions()
    return options([{"id": "1", "title": title, "url": url, "passages": passages}],
                   max_groups=1, cap_chars=12_000)
