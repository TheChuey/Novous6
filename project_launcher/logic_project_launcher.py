"""Launch the Novous Project Manager (NPM) desktop app on the Novous6 host.

Novous6 and NPM run on the same machine, so the web UI's "Project Starter" button posts to the
launcher endpoint, which starts NPM here with ``<python> -m app`` in the NPM project directory. The
command is fixed — no request data builds it — and this is a local developer convenience only.
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

_DEFAULT_APP_DIR = r"E:\Novous6_copilot\NovousProject"

# ``python -m app`` under the venv spawns a short chain of launcher processes before the GUI leaf, so a
# Popen handle exits immediately and cannot tell us the app is up. Instead we debounce: a launch within
# COOLDOWN seconds of the last one is treated as "already starting", which stops double-clicks (and quick
# retries) from opening a stack of windows, while still allowing a genuine reopen a little later.
_COOLDOWN_S = 15.0
_last_launch_ts: float = 0.0
_last_pid: int | None = None


def _app_dir() -> Path:
    return Path(os.getenv("PROJECT_MANAGER_APP_DIR", _DEFAULT_APP_DIR))


def _python_for(app_dir: Path) -> str:
    override = os.getenv("PROJECT_MANAGER_PYTHON")
    if override:
        return override
    venv = app_dir / ".venv" / "Scripts" / "python.exe"
    if venv.is_file():
        return str(venv)
    return "python"


def _popen_kwargs() -> dict[str, Any]:
    """Detach the child so it outlives this request and the server, and shows its own window."""
    kwargs: dict[str, Any] = {"close_fds": True}
    if sys.platform == "win32":
        flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
        kwargs["creationflags"] = flags
    else:
        kwargs["start_new_session"] = True
    return kwargs


def launch() -> dict[str, Any]:
    """Start NPM, or report it is already starting. Raises ``ValueError`` if it cannot be launched."""
    global _last_launch_ts, _last_pid

    if time.monotonic() - _last_launch_ts < _COOLDOWN_S:
        return {"started": False, "already_running": True, "pid": _last_pid,
                "detail": "Novous Project Manager was just started."}

    app_dir = _app_dir()
    if not app_dir.is_dir():
        raise ValueError(f"Novous Project Manager folder not found: {app_dir}")
    python = _python_for(app_dir)
    if os.path.sep in python or (os.altsep and os.altsep in python):
        if not Path(python).is_file():
            raise ValueError(f"Python interpreter not found: {python}")

    try:
        process = subprocess.Popen([python, "-m", "app"], cwd=str(app_dir), **_popen_kwargs())
    except OSError as exc:
        raise ValueError(f"Could not launch Novous Project Manager: {exc}") from exc

    _last_launch_ts = time.monotonic()
    _last_pid = process.pid
    return {"started": True, "already_running": False, "pid": process.pid,
            "detail": "Novous Project Manager is starting."}
