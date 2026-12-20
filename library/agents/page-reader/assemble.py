"""Page Reader assemble: build FOUND records from the accepted picks. Every quote, URL and title comes
from the prepared options (which came from the tool result), never from the model's own text."""

from __future__ import annotations

from parts import assemble_from_picks


def assemble(opts, accepted, context):
    records = assemble_from_picks(opts, accepted)
    return [{"url": record["url"], "title": record["title"], "quote": record["quote"]}
            for record in records]
