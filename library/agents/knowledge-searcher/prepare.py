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
    """Search one branch; each hit becomes its own group (path as title, snippet as the passage)."""
    query = str(task.input.get("query") or task.question or "").strip()
    branch = str(task.input.get("branch") or task.input.get("knowledge_branch_id") or "").strip()
    if not query:
        return PreparedOptions()
    data = _load(context.tool("search_knowledge_branch", query=query, top_k=8, knowledge_branch_id=branch))
    if isinstance(data, dict):
        hits = data.get("results") or data.get("matches") or data.get("hits") or []
        if data.get("error"):
            return PreparedOptions()
    elif isinstance(data, list):
        hits = data
    else:
        hits = []
    groups = []
    for hit in hits:
        if not isinstance(hit, dict):
            continue
        path = str(hit.get("document_path") or hit.get("path") or hit.get("source") or "")
        snippet = str(hit.get("content") or hit.get("text") or hit.get("snippet") or path)
        if not (path or snippet.strip()):
            continue
        groups.append({"title": path or snippet[:40], "passages": [snippet]})
    return options(groups, max_groups=8, cap_chars=8000)
