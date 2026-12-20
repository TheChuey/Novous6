"""Knowledge Searcher assemble: expose each chosen hit's document path under `document_id` (its output
contract) so the next part receives it, with the snippet kept as evidence."""

from __future__ import annotations

from parts import assemble_from_picks


def assemble(opts, accepted, context):
    out = []
    for record in assemble_from_picks(opts, accepted):
        path = record.get("title") or record.get("url") or ""
        out.append({"document_id": path, "snippet": record.get("quote", ""), "text": record.get("quote", "")})
    return out
