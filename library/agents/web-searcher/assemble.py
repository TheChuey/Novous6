"""Web Searcher assemble: the chosen result URLs (deduplicated), each with its title, taken from the
search result, never from the model."""

from __future__ import annotations

from parts import assemble_from_picks


def assemble(opts, accepted, context):
    out, seen = [], set()
    for record in assemble_from_picks(opts, accepted):
        url = record.get("url")
        if url and url not in seen:
            seen.add(url)
            out.append({"url": url, "title": record.get("title", "")})
    return out
