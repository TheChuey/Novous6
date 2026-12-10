"""Generate a local source snapshot from Git files, excluding runtime and local configuration."""

from __future__ import annotations

import hashlib
import os
import re
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUTPUT = ROOT / "app_documentation" / "docs" / "NOVOUS6_COMPLETE_CODE_SNAPSHOT.md"
OUTPUT_RELATIVE = OUTPUT.relative_to(ROOT).as_posix()

LANGUAGES = {
    ".bat": "batch",
    ".css": "css",
    ".html": "html",
    ".ini": "ini",
    ".js": "javascript",
    ".json": "json",
    ".md": "markdown",
    ".py": "python",
    ".sh": "bash",
    ".svg": "xml",
    ".toml": "toml",
    ".txt": "text",
    ".yaml": "yaml",
    ".yml": "yaml",
}
BINARY_EXTENSIONS = {".gif", ".jpeg", ".jpg", ".pdf", ".png", ".pyc", ".zip"}
EXCLUDED_PREFIXES = (
    "app_documentation/docs/",
    "file_manager/workspace/",
    "library/.trash/",
    "modelProfiles/data/",
    "orchestration/data/",
    "ragMemory/data/",
    "scratchpadMemory/data/",
    "tools/data/",
    "test_reports/",
    "test_agents/",
    "model_logs/",
)
EXCLUDED_FILES = {
    "library/.library_index.json",
    "library/.subagent_index.json",
    "library/library_paths.json",
    "mcpServers/mcp_servers.json",
    "path_change/paths.json",
    "ragMemory/rag_config.json",
}


def included(relative: str) -> bool:
    if relative == OUTPUT_RELATIVE or relative in EXCLUDED_FILES:
        return False
    name = relative.rsplit("/", 1)[-1].casefold()
    if name.startswith(".env") or name in {"credentials.json", "secrets.json", "id_rsa", "id_ed25519"}:
        return False
    if Path(name).suffix in {".key", ".pem", ".p12", ".pfx"}:
        return False
    if relative.startswith(EXCLUDED_PREFIXES):
        return False
    if relative.startswith("orchestration_engine/") and "/data/" in relative:
        return False
    if relative.startswith("code_sandbox/data/saved_suites/results/"):
        return False
    if relative.startswith("workspace/saved_test_suites/results/"):
        return False
    parts = relative.split("/")
    if "__pycache__" in parts or ".pytest_cache" in parts or "node_modules" in parts:
        return False
    if "scripts-skills" in parts and any(part in {"input", "output"} for part in parts):
        return False
    return True


def source_files() -> list[Path]:
    result = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
        cwd=ROOT,
        check=True,
        stdout=subprocess.PIPE,
    )
    paths = {
        os.fsdecode(item)
        for item in result.stdout.split(b"\0")
        if item and included(os.fsdecode(item))
    }
    existing = [
        ROOT / Path(*relative.split("/"))
        for relative in paths
        if (ROOT / Path(*relative.split("/"))).is_file()
    ]
    symlinks = [path for path in existing if path.is_symlink()]
    if symlinks:
        raise ValueError(f"Refusing to snapshot a symlink: {symlinks[0]}")
    return sorted(existing, key=lambda path: path.relative_to(ROOT).as_posix().casefold())


def render(path: Path) -> tuple[str, bool]:
    data = path.read_bytes()
    relative = path.relative_to(ROOT).as_posix()
    digest = hashlib.sha256(data).hexdigest()
    header = f"### `{relative}`\n\n"
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        text = None
    if text is None or path.suffix.lower() in BINARY_EXTENSIONS or (
        text is not None and any(ord(char) < 32 and char not in "\t\r\n" for char in text)
    ):
        return header + f"Binary file; {len(data)} bytes; SHA-256: `{digest}`. Contents not embedded.\n\n", False

    longest_fence = max((len(run) for run in re.findall(r"`+", text)), default=0)
    fence = "`" * max(3, longest_fence + 1)
    language = LANGUAGES.get(path.suffix.lower(), "")
    separator = "" if text.endswith(("\n", "\r")) else "\n"
    return (
        header
        + f"UTF-8; {len(data)} bytes; SHA-256: `{digest}`.\n\n"
        + f"{fence}{language}\n{text}{separator}{fence}\n\n",
        True,
    )


def main() -> None:
    files = source_files()
    rendered = [render(path) for path in files]
    text_count = sum(is_text for _, is_text in rendered)
    binary_count = len(files) - text_count
    generated = datetime.now().astimezone().isoformat(timespec="seconds")
    commit = subprocess.run(
        ["git", "rev-parse", "--short", "HEAD"],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    content = [
        "# Novous6 complete source snapshot\n\n",
        "**Local generated file:** runtime data and machine-specific configuration are excluded. "
        "The repository files remain the source of truth.\n\n",
        f"Generated: {generated}\n\n",
        f"Based on commit: `{commit}` (includes current tracked changes and non-ignored untracked files).\n\n",
        f"Files: {len(files)} total; {text_count} UTF-8 text files; {binary_count} binary files listed by hash.\n\n",
        "Refresh from the repository root with `python app_documentation/generate_code_snapshot.py`.\n\n",
        "## File contents\n\n",
        *(document for document, _ in rendered),
    ]
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="wb", dir=OUTPUT.parent, delete=False) as handle:
            temporary = Path(handle.name)
            for part in content:
                handle.write(part.encode("utf-8"))
        os.replace(temporary, OUTPUT)
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()
    print(f"Wrote {OUTPUT} ({len(files)} files: {text_count} text, {binary_count} binary).")


if __name__ == "__main__":
    main()
