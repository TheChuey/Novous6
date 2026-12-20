"""Web Searcher prepare: run one web search and list each result as its own numbered group."""

from __future__ import annotations

import json

from parts import PreparedOptions, options


def prepare(task, context) -> PreparedOptions:
    query = str(task.input.get("query") or task.question or "").strip()
    if not query:
        return PreparedOptions()
    raw = context.tool("internet_Search_URL_finder", search_term=query, max_results="8")
    try:
        data = json.loads(raw) if raw else {}
    except (ValueError, TypeError):
        data = {}
    if not isinstance(data, dict) or data.get("error"):
        return PreparedOptions()
    groups = []
    for result in data.get("results") or []:
        if not isinstance(result, dict) or not result.get("url"):
            continue
        title = str(result.get("title") or result.get("url"))
        source = str(result.get("source") or "")
        groups.append({"url": result["url"], "title": title,
                       "passages": [title + (f" — {source}" if source else "")]})
    return options(groups, max_groups=8, cap_chars=6_000)
