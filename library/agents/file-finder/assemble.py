"""File Finder assemble: expose each chosen file path under `file_path` (its output contract)."""

from __future__ import annotations

from parts import assemble_from_picks


def assemble(opts, accepted, context):
    return [{"file_path": record.get("title") or record.get("quote") or "",
             "text": record.get("title") or ""}
            for record in assemble_from_picks(opts, accepted)]
