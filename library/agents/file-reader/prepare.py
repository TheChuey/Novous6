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
    """Read the one file (locked to its path) and split its text into lettered passages."""
    path = str(task.input.get("file_path") or task.input.get("path") or "").strip()
    if not path:
        return PreparedOptions()
    data = _load(context.tool("read_file", path=path))
    if not isinstance(data, dict) or data.get("error"):
        return PreparedOptions()
    content = str(data.get("content") or "")
    passages = [p.strip() for p in re.split(r"\n\s*\n", content) if p.strip()]
    if not passages and content.strip():
        passages = [content.strip()]
    if not passages:
        return PreparedOptions()
    return options([{"id": "1", "title": path, "passages": passages}], max_groups=1, cap_chars=12000)
