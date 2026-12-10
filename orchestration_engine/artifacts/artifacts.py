"""ArtifactManager: content-addressed storage for what agents retrieve and produce during a run.

Content is kept once per sha256 in ``data/blobs/<sha[:2]>/<sha256>`` (no file extension, so the server's
reload watcher never sees it). Each run has an append-only index, ``data/runs/<run_id>/index.jsonl``, with one
metadata line per artifact; nothing is ever rewritten. Ids are ``<run_id>.A<seq>``; inside a run the short
form ``A<seq>`` resolves too. A link from a parent in another run is kept in that run's ``links.jsonl`` so
lineage can be followed both ways.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

RUN_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,80}$")
FULL_ID_RE = re.compile(r"^([A-Za-z0-9_-]{1,80})\.A(\d{1,7})$")
SHORT_ID_RE = re.compile(r"^A(\d{1,7})$")
KINDS = frozenset({
    "web_page", "pdf_text", "lookup_result", "task_result", "task_output", "report", "manager_handoff",
    "input_copy",
})
READ_LIMIT = 8_000          # characters per page for agents (read_artifact)
MAX_READ_LIMIT = 50_000     # the most one API call returns
MAX_LINEAGE_DEPTH = 50


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _clean(value: Any, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit]


class ArtifactManager:
    """Stores, reads, lists and traces artifacts. Callers pass the run, agent and task explicitly."""

    def __init__(self, root: Path | None = None):
        self.root = Path(root) if root else Path(__file__).resolve().parent / "data"
        self._lock = threading.RLock()

    # --- ids -------------------------------------------------------------------------

    @staticmethod
    def valid_run_id(run_id: Any) -> bool:
        return isinstance(run_id, str) and bool(RUN_ID_RE.match(run_id))

    def resolve(self, artifact_id: Any, run_id: str | None = None) -> tuple[str, int] | None:
        """(run_id, seq) for a full id, or for a short id ``A7`` inside ``run_id``; None if malformed."""
        text = str(artifact_id or "").strip().strip("\"'")
        match = FULL_ID_RE.match(text)
        if match:
            return match.group(1), int(match.group(2))
        match = SHORT_ID_RE.match(text)
        if match and run_id and self.valid_run_id(run_id):
            return run_id, int(match.group(1))
        return None

    @staticmethod
    def short_id(artifact_id: str) -> str:
        return artifact_id.rsplit(".", 1)[-1] if artifact_id else ""

    # --- storage ---------------------------------------------------------------------

    def _index_path(self, run_id: str) -> Path:
        return self.root / "runs" / run_id / "index.jsonl"

    def _links_path(self, run_id: str) -> Path:
        return self.root / "runs" / run_id / "links.jsonl"

    def _blob_path(self, digest: str) -> Path:
        return self.root / "blobs" / digest[:2] / digest

    @staticmethod
    def _read_lines(path: Path) -> list[dict[str, Any]]:
        if not path.is_file():
            return []
        rows = []
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError:
                    continue  # a half-written last line after a crash is skipped
        return rows

    @staticmethod
    def _append(path: Path, row: dict[str, Any]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a+b") as handle:
            # A crash mid-write leaves the last line unfinished: start a new one so this row stays readable.
            if handle.seek(0, os.SEEK_END):
                handle.seek(-1, os.SEEK_END)
                if handle.read(1) != b"\n":
                    handle.write(b"\n")
            handle.write((json.dumps(row, ensure_ascii=False) + "\n").encode("utf-8"))

    def _write_blob(self, digest: str, data: bytes) -> None:
        path = self._blob_path(digest)
        if path.is_file():
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        handle = tempfile.NamedTemporaryFile(dir=path.parent, prefix=".blob.", suffix=".tmp", delete=False)
        try:
            with handle:
                handle.write(data)
            os.replace(handle.name, path)
        finally:
            if os.path.exists(handle.name):
                os.unlink(handle.name)

    def store(self, content: Any, *, run_id: str, kind: str, title: str = "", mime_type: str = "text/plain",
              agent: str = "", task_id: str = "", parent_id: str = "", source_url: str = "",
              tags: Iterable[str] = ()) -> dict[str, Any] | None:
        """Store ``content`` for a run and return its metadata. Storing the same content under the same kind
        and source (or title) again returns the existing artifact; new content for that source is the next
        version. None when the run id is missing or invalid, or the content is empty."""
        text = str(content or "")
        if not self.valid_run_id(run_id) or not text.strip():
            return None
        if kind not in KINDS:
            raise ValueError(f"unknown artifact kind: {kind}")
        data = text.encode("utf-8")
        digest = hashlib.sha256(data).hexdigest()
        title = _clean(title, 200)
        source_url = _clean(source_url, 1000)
        key = source_url or title
        parent = ""
        if parent_id:
            located = self.resolve(parent_id, run_id)
            parent = f"{located[0]}.A{located[1]}" if located else ""
        with self._lock:
            rows = self._read_lines(self._index_path(run_id))
            same = [row for row in rows if row.get("kind") == kind and key and (row.get("source_url") or row.get("title")) == key]
            if same and same[-1].get("content_hash") == digest and same[-1].get("parent_artifact_id", "") == parent:
                return dict(same[-1])
            self._write_blob(digest, data)
            seq = (rows[-1]["seq"] + 1) if rows else 1
            row = {
                "artifact_id": f"{run_id}.A{seq}", "run_id": run_id, "seq": seq, "kind": kind, "title": title,
                "mime_type": _clean(mime_type, 100) or "text/plain", "created_by_agent": _clean(agent, 120),
                "task_id": _clean(task_id, 40), "parent_artifact_id": parent, "source_url": source_url,
                "tags": [_clean(tag, 200) for tag in tags if str(tag or "").strip()][:12],
                "content_hash": digest, "byte_size": len(data), "char_count": len(text),
                "version": len(same) + 1, "created_at": _now(),
            }
            self._append(self._index_path(run_id), row)
            if parent and parent.split(".A", 1)[0] != run_id:
                self._append(self._links_path(parent.split(".A", 1)[0]), {"parent": parent, "child": row["artifact_id"]})
            return dict(row)

    # --- reading ---------------------------------------------------------------------

    def get(self, artifact_id: Any, run_id: str | None = None) -> dict[str, Any] | None:
        """An artifact's metadata, or None."""
        located = self.resolve(artifact_id, run_id)
        if located is None:
            return None
        run, seq = located
        with self._lock:
            rows = self._read_lines(self._index_path(run))
        return next((dict(row) for row in rows if row.get("seq") == seq), None)

    def text(self, artifact_id: Any, run_id: str | None = None) -> str | None:
        """An artifact's whole content (for code; agents and the API read pages), or None."""
        meta = self.get(artifact_id, run_id)
        if meta is None:
            return None
        path = self._blob_path(meta["content_hash"])
        return path.read_text(encoding="utf-8") if path.is_file() else None

    def read(self, artifact_id: Any, *, run_id: str | None = None, offset: int = 0,
             limit: int = READ_LIMIT) -> dict[str, Any] | None:
        """One page of an artifact's content: {artifact, content, offset, total_chars, next_offset}."""
        meta = self.get(artifact_id, run_id)
        if meta is None:
            return None
        path = self._blob_path(meta["content_hash"])
        text = path.read_text(encoding="utf-8") if path.is_file() else ""
        start = max(0, int(offset or 0))
        size = max(1, min(int(limit or READ_LIMIT), MAX_READ_LIMIT))
        page = text[start:start + size]
        end = start + len(page)
        return {"artifact": meta, "content": page, "offset": start, "total_chars": len(text),
                "next_offset": end if end < len(text) else None}

    def query(self, run_id: str, *, kind: str = "", tag: str = "", task_id: str = "", agent: str = "",
              after_seq: int = 0) -> list[dict[str, Any]]:
        """A run's artifacts, oldest first, filtered by kind, tag, task, agent or sequence."""
        if not self.valid_run_id(run_id):
            return []
        with self._lock:
            rows = self._read_lines(self._index_path(run_id))
        return [dict(row) for row in rows
                if row.get("seq", 0) > after_seq
                and (not kind or row.get("kind") == kind)
                and (not tag or tag in (row.get("tags") or []))
                and (not task_id or row.get("task_id") == task_id)
                and (not agent or row.get("created_by_agent") == agent)]

    def last_seq(self, run_id: str) -> int:
        rows = self.query(run_id)
        return rows[-1]["seq"] if rows else 0

    def children(self, artifact_id: str) -> list[dict[str, Any]]:
        """Artifacts derived from this one, in its own run and in runs that linked to it."""
        meta = self.get(artifact_id)
        if meta is None:
            return []
        run = meta["run_id"]
        found = [row for row in self.query(run) if row.get("parent_artifact_id") == meta["artifact_id"]]
        with self._lock:
            links = self._read_lines(self._links_path(run))
        for link in links:
            if link.get("parent") == meta["artifact_id"]:
                child = self.get(link.get("child"))
                if child:
                    found.append(child)
        return found

    def lineage(self, artifact_id: Any, run_id: str | None = None) -> dict[str, Any] | None:
        """{artifact, ancestors (nearest first), children}, following parents across runs."""
        meta = self.get(artifact_id, run_id)
        if meta is None:
            return None
        ancestors, seen, current = [], {meta["artifact_id"]}, meta
        while current.get("parent_artifact_id") and len(ancestors) < MAX_LINEAGE_DEPTH:
            parent = self.get(current["parent_artifact_id"])
            if parent is None or parent["artifact_id"] in seen:
                break
            ancestors.append(parent)
            seen.add(parent["artifact_id"])
            current = parent
        return {"artifact": meta, "ancestors": ancestors, "children": self.children(meta["artifact_id"])}
