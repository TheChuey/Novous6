"""TelemetrySuite: the persistent run archive and the exact model requests, for the Run Inspector.

The live telemetry bus (orchestration) keeps the last runs in memory and streams them; it forwards each event
here, so a run survives a server restart or reload. Per run, in ``data/runs/<run_id>/``:

- ``events.jsonl``: every event except streamed tokens, appended as it happens;
- ``result.json``: the run's final result, written whole;
- ``meta.json``: squad, pattern, status and times, for the run list;
- ``requests.jsonl``: what was sent to the model on each call. The first call of a turn is kept whole; a later
  call in the same turn keeps only the messages added since, plus the id it extends, so the record stays exact
  without repeating the conversation.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

RUN_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,80}$")
REQUEST_ID_RE = re.compile(r"^R(\d{1,7})$")
LIVE_ONLY_EVENTS = frozenset({"AGENT_TOKEN"})
MAX_RUNS = 300
MAX_OPEN_CHAINS = 200
INHERITED_FIELDS = ("model", "options", "format", "tools")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def plain(value: Any) -> Any:
    """JSON-ready copy of a request part: Ollama message objects become dicts via model_dump."""
    if isinstance(value, dict):
        return {str(key): plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [plain(item) for item in value]
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    dump = getattr(value, "model_dump", None)
    if callable(dump):
        try:
            return plain(dump(exclude_none=True))
        except TypeError:
            return plain(dump())
    return str(value)


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


class TelemetrySuite:
    """Archives each run's events, result and model requests, and reads them back."""

    def __init__(self, root: Path | None = None, max_runs: int = MAX_RUNS):
        self.root = Path(root) if root else Path(__file__).resolve().parent / "data"
        self.max_runs = max_runs
        self._lock = threading.RLock()
        # (run_id, call_key) -> (request_id, canonical messages, canonical inherited fields)
        self._chains: dict[tuple[str, str], tuple[str, list[str], dict[str, str]]] = {}
        self._request_counts: dict[str, int] = {}

    # --- paths -----------------------------------------------------------------------

    @staticmethod
    def valid_run_id(run_id: Any) -> bool:
        return isinstance(run_id, str) and bool(RUN_ID_RE.match(run_id))

    def _run_dir(self, run_id: str) -> Path:
        return self.root / "runs" / run_id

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
        with path.open("a+b") as handle:
            # A crash mid-write leaves the last line unfinished: start a new one so this row stays readable.
            if handle.seek(0, os.SEEK_END):
                handle.seek(-1, os.SEEK_END)
                if handle.read(1) != b"\n":
                    handle.write(b"\n")
            handle.write((json.dumps(row, ensure_ascii=False, default=str) + "\n").encode("utf-8"))

    @staticmethod
    def _write_json(path: Path, data: dict[str, Any]) -> None:
        handle = tempfile.NamedTemporaryFile("w", encoding="utf-8", newline="\n", dir=path.parent,
                                             prefix=f".{path.stem}.", suffix=".tmp", delete=False)
        try:
            with handle:
                json.dump(data, handle, ensure_ascii=False, indent=1, default=str)
            os.replace(handle.name, path)
        finally:
            if os.path.exists(handle.name):
                os.unlink(handle.name)

    def _open_run(self, run_id: str) -> Path:
        """The run's folder, created (and old runs pruned) on first use."""
        folder = self._run_dir(run_id)
        if not folder.is_dir():
            folder.mkdir(parents=True, exist_ok=True)
            self._prune(keep=run_id)
        return folder

    def _prune(self, keep: str) -> None:
        runs = self.root / "runs"
        folders = sorted((p for p in runs.iterdir() if p.is_dir() and p.name != keep),
                         key=lambda p: p.stat().st_mtime)
        for folder in folders[: max(0, len(folders) + 1 - self.max_runs)]:
            shutil.rmtree(folder, ignore_errors=True)

    def _meta(self, run_id: str) -> dict[str, Any]:
        path = self._run_dir(run_id) / "meta.json"
        try:
            return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
        except (OSError, json.JSONDecodeError):
            return {}

    def _update_meta(self, run_id: str, **changes: Any) -> None:
        meta = {"run_id": run_id, **self._meta(run_id)}
        meta.update({key: value for key, value in changes.items() if value not in (None, "")})
        meta["updated_at"] = _now()
        self._write_json(self._run_dir(run_id) / "meta.json", meta)

    # --- events and results ----------------------------------------------------------

    def record_event(self, event: dict[str, Any]) -> None:
        """Archive one telemetry event (streamed tokens are skipped)."""
        run_id = event.get("trace_id")
        if not self.valid_run_id(run_id) or event.get("event_type") in LIVE_ONLY_EVENTS:
            return
        with self._lock:
            folder = self._open_run(run_id)
            self._append(folder / "events.jsonl", event)
            data = event.get("data") or {}
            if event.get("event_type") == "RUN_STARTED":
                self._update_meta(run_id, squad_id=data.get("squad_id"), pattern=data.get("pattern"),
                                  status="running", started_at=event.get("timestamp"))
            elif event.get("event_type") == "RUN_COMPLETE":
                self._update_meta(run_id, status=data.get("status"), finished_at=event.get("timestamp"))
                for key in [key for key in self._chains if key[0] == run_id]:
                    self._chains.pop(key, None)

    def record_result(self, run_id: str, result: dict[str, Any]) -> None:
        """Archive a run's final result (the same dict the run-results store keeps)."""
        if not self.valid_run_id(run_id):
            return
        with self._lock:
            folder = self._open_run(run_id)
            self._write_json(folder / "result.json", plain(result))
            self._update_meta(run_id, status=result.get("status"), squad_id=result.get("squad_id"),
                              pattern=result.get("pattern"), query=str(result.get("query") or "")[:300],
                              has_result=True)

    def read_result(self, run_id: str) -> dict[str, Any] | None:
        if not self.valid_run_id(run_id):
            return None
        path = self._run_dir(run_id) / "result.json"
        try:
            return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None
        except (OSError, json.JSONDecodeError):
            return None

    def read_events(self, run_id: str, after: int = 0) -> list[dict[str, Any]]:
        """The run's archived events after sequence ``after``, in sequence order."""
        if not self.valid_run_id(run_id):
            return []
        rows = self._read_lines(self._run_dir(run_id) / "events.jsonl")
        return sorted((row for row in rows if int(row.get("sequence") or 0) > after),
                      key=lambda row: int(row.get("sequence") or 0))

    def run_info(self, run_id: str) -> dict[str, Any] | None:
        if not self.valid_run_id(run_id) or not self._run_dir(run_id).is_dir():
            return None
        return {"run_id": run_id, **self._meta(run_id)}

    def list_runs(self) -> list[dict[str, Any]]:
        """Archived runs, newest first."""
        runs = self.root / "runs"
        if not runs.is_dir():
            return []
        found = [{"run_id": folder.name, **self._meta(folder.name)}
                 for folder in runs.iterdir() if folder.is_dir() and self.valid_run_id(folder.name)]
        return sorted(found, key=lambda row: str(row.get("started_at") or row.get("updated_at") or ""),
                      reverse=True)

    # --- exact model requests --------------------------------------------------------

    def record_request(self, run_id: str, call_key: str, request: dict[str, Any], *, agent: str = "",
                       task_id: str = "", round_index: int = 0) -> str | None:
        """Archive what one model call was sent ({model, messages, tools, options, format}) and return its id
        (R1, R2, ...). Calls sharing ``call_key`` (one agent turn) are chained: when this call's messages start
        with the previous call's, only the new messages are kept."""
        if not self.valid_run_id(run_id):
            return None
        payload = plain(request)
        messages = list(payload.get("messages") or [])
        canonical = [_canonical(message) for message in messages]
        fields = {name: _canonical(payload.get(name)) for name in INHERITED_FIELDS}
        with self._lock:
            folder = self._open_run(run_id)
            path = folder / "requests.jsonl"
            if run_id not in self._request_counts:
                self._request_counts[run_id] = len(self._read_lines(path))
            self._request_counts[run_id] += 1
            request_id = f"R{self._request_counts[run_id]}"
            row: dict[str, Any] = {"request_id": request_id, "call_key": str(call_key)[:200],
                                   "agent": str(agent)[:120], "task_id": str(task_id)[:40],
                                   "round": int(round_index or 0), "recorded_at": _now(),
                                   "message_count": len(messages),
                                   "digest": hashlib.sha256("".join(canonical).encode("utf-8")).hexdigest()[:16]}
            previous = self._chains.get((run_id, call_key))
            if previous and canonical[: len(previous[1])] == previous[1]:
                base_id, base_messages, base_fields = previous
                row.update({"base": base_id, "base_messages": len(base_messages),
                            "messages": messages[len(base_messages):]})
                inherits = [name for name in INHERITED_FIELDS if fields[name] == base_fields[name]]
                row["inherits"] = inherits
                row.update({name: payload.get(name) for name in INHERITED_FIELDS if name not in inherits})
            else:
                row.update({"base": None, "base_messages": 0, "messages": messages, "inherits": []})
                row.update({name: payload.get(name) for name in INHERITED_FIELDS})
            self._append(path, row)
            self._chains[(run_id, call_key)] = (request_id, canonical, fields)
            while len(self._chains) > MAX_OPEN_CHAINS:
                self._chains.pop(next(iter(self._chains)))
            return request_id

    def list_requests(self, run_id: str) -> list[dict[str, Any]]:
        """One summary line per recorded request (no message text)."""
        if not self.valid_run_id(run_id):
            return []
        keys = ("request_id", "call_key", "agent", "task_id", "round", "recorded_at", "message_count", "base",
                "digest")
        return [{key: row.get(key) for key in keys}
                for row in self._read_lines(self._run_dir(run_id) / "requests.jsonl")]

    def read_request(self, run_id: str, request_id: str) -> dict[str, Any] | None:
        """The exact request, rebuilt from its chain: {request_id, agent, task_id, round, call_key, recorded_at,
        model, options, format, tools, messages, chain}."""
        if not self.valid_run_id(run_id) or not REQUEST_ID_RE.match(str(request_id or "")):
            return None
        rows = {row.get("request_id"): row for row in self._read_lines(self._run_dir(run_id) / "requests.jsonl")}
        row = rows.get(request_id)
        if row is None:
            return None
        chain = [row]
        while chain[-1].get("base") and chain[-1]["base"] in rows and len(chain) < 1000:
            chain.append(rows[chain[-1]["base"]])
        chain.reverse()  # oldest first
        messages: list[Any] = []
        fields: dict[str, Any] = {}
        for link in chain:
            messages = messages[: int(link.get("base_messages") or 0)] + list(link.get("messages") or [])
            for name in INHERITED_FIELDS:
                if name not in (link.get("inherits") or []):
                    fields[name] = link.get(name)
        return {key: row.get(key) for key in ("request_id", "agent", "task_id", "round", "call_key", "recorded_at")} \
            | fields | {"messages": messages, "chain": [link["request_id"] for link in chain]}
