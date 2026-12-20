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


def _files(node, out):
    if not isinstance(node, dict):
        return
    if node.get("type") == "file" and node.get("path"):
        out.append(str(node["path"]))
    for child in node.get("children") or []:
        _files(child, out)


def prepare(task, context) -> PreparedOptions:
    """Map the folder, flatten it to file paths, and keep the ones matching the question's words."""
    folder = str(task.input.get("folder") or task.input.get("path") or "").strip()
    data = _load(context.tool("map_files", path=folder))
    if isinstance(data, dict) and data.get("error"):
        return PreparedOptions()
    paths = []
    _files(data, paths)
    words = [w for w in re.findall(r"[A-Za-z0-9]+", str(task.question or "").lower()) if len(w) > 2]
    hits = [p for p in paths if not words or any(word in p.lower() for word in words)]
    groups = [{"title": p, "passages": [p]} for p in (hits or [])[:10]]
    return options(groups, max_groups=10, cap_chars=4000)
