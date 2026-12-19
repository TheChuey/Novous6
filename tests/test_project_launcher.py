"""Tests for the Project Starter launcher: POST /api/project-manager/start launches NPM."""
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from project_launcher import interface_project_launcher as interface
from project_launcher import logic_project_launcher as logic


class _FakeProc:
    def __init__(self, pid=4321):
        self.pid = pid


def _client():
    app = FastAPI()
    app.include_router(interface.router)
    return TestClient(app)


def _reset_cooldown(monkeypatch):
    monkeypatch.setattr(logic, "_last_launch_ts", 0.0)
    monkeypatch.setattr(logic, "_last_pid", None)


def test_start_launches_npm_with_resolved_command(monkeypatch, tmp_path):
    _reset_cooldown(monkeypatch)
    calls = {}

    def fake_popen(cmd, cwd=None, **kwargs):
        calls["cmd"] = cmd
        calls["cwd"] = cwd
        return _FakeProc()

    monkeypatch.setenv("PROJECT_MANAGER_APP_DIR", str(tmp_path))
    monkeypatch.setenv("PROJECT_MANAGER_PYTHON", "python")  # skip the venv-path existence check
    monkeypatch.setattr(logic.subprocess, "Popen", fake_popen)

    res = _client().post("/api/project-manager/start")
    assert res.status_code == 200
    body = res.json()
    assert body["started"] is True and body["pid"] == 4321
    assert calls["cmd"] == ["python", "-m", "app"]
    assert calls["cwd"] == str(tmp_path)


def test_start_debounces_rapid_second_call(monkeypatch, tmp_path):
    _reset_cooldown(monkeypatch)
    monkeypatch.setenv("PROJECT_MANAGER_APP_DIR", str(tmp_path))
    monkeypatch.setenv("PROJECT_MANAGER_PYTHON", "python")
    monkeypatch.setattr(logic.subprocess, "Popen", lambda *a, **k: _FakeProc())

    client = _client()
    first = client.post("/api/project-manager/start").json()
    second = client.post("/api/project-manager/start").json()
    assert first["started"] is True
    assert second["started"] is False and second["already_running"] is True


def test_start_bad_app_dir_returns_400(monkeypatch):
    _reset_cooldown(monkeypatch)
    monkeypatch.setenv("PROJECT_MANAGER_APP_DIR", str(Path("does_not_exist_xyz_123")))
    res = _client().post("/api/project-manager/start")
    assert res.status_code == 400
    assert "not found" in res.json()["detail"].lower()
