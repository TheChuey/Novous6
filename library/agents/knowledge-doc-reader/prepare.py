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
    """Read the one document (locked to its path) and split its text into lettered passages."""
    doc = str(task.input.get("document_id") or task.input.get("document_path") or "").strip()
    branch = str(task.input.get("branch") or task.input.get("knowledge_branch_id") or "").strip()
    if not doc:
        return PreparedOptions()
    data = _load(context.tool("read_knowledge_branch_document", document_path=doc, knowledge_branch_id=branch))
    if not isinstance(data, dict) or data.get("error"):
        return PreparedOptions()
    content = str(data.get("content") or "")
    passages = [p.strip() for p in re.split(r"\n\s*\n", content) if p.strip()]
    if not passages:
        return PreparedOptions()
    return options([{"id": "1", "title": doc, "passages": passages}], max_groups=1, cap_chars=12000)
