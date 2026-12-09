"""RAG-Memory data contracts: where the daemon is and how to reach it."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

DEFAULT_PORT = 8765


@dataclass(frozen=True)
class RagTarget:
    """Where the RAG daemon is and how to reach (and, for local ones, start) it."""

    id: str
    name: str
    kind: str  # "local" (startable), "remote" or "url" (connect only)
    url: str
    folder: str = ""
    home: str = ""
    port: int = DEFAULT_PORT
    python: str = ""
    instance_id: str = ""
    token: str = ""
    source: str = "default"

    def public(self) -> dict[str, Any]:
        info = asdict(self)
        info["token"] = bool(self.token)
        return info
