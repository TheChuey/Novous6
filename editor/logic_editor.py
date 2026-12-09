"""Editor domain logic: sandboxed workspace file operations."""

import json
import os
from pathlib import Path

from editor.schemas_editor import FileContent, FileWritten, PathCreated, PathDeleted, TreeNode
from path_change.interface_path_change import app_paths


class EditorFileOperations:
    """Workspace-relative file CRUD confined to the project root, the agent library
    (``library/`` and its subfolders), any absolute folders listed in
    ``path_change/paths.json`` (``file_manager_roots``) and the agent definitions contributed by the extra
    sources in ``library/library_paths.json``."""

    REPO_ROOT = Path(__file__).resolve().parent.parent
    # The workspace: the File Manager's default root and where agents' file tools save by default. It is a
    # data folder of the file_manager component; the path is set here because file_manager imports editor.
    PROJECT_ROOT = REPO_ROOT / "file_manager" / "workspace"
    LIBRARY_ROOT = REPO_ROOT / "library"
    # Sub-agents live in library/ too; the old name is kept for callers that still use it.
    SUBAGENT_LIBRARY_ROOT = LIBRARY_ROOT
    ALLOWED_PATHS_CONFIG = app_paths.PATH

    def _configured_write_roots(self) -> list[Path]:
        """Folders from path_change/paths.json that absolute paths may point into (re-read on every call)."""
        try:
            data = json.loads(self.ALLOWED_PATHS_CONFIG.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            return []
        roots = []
        for entry in data.get("file_manager_roots", []):
            raw = entry.get("path") if isinstance(entry, dict) else entry
            if raw:
                roots.append(Path(os.path.expandvars(str(raw))).expanduser().resolve())
        return roots

    def resolve_project_path(self, relative_path: str, root: Path | None = None) -> Path:
        if not relative_path:
            raise ValueError("A project-relative path is required.")

        clean_rel = relative_path.replace("\\", "/")
        if clean_rel == "library" or clean_rel.startswith("library/"):
            base_root = self.REPO_ROOT.resolve()
            allowed_root = self.LIBRARY_ROOT.resolve()
            candidate = (base_root / clean_rel).resolve()
            try:
                candidate.relative_to(allowed_root)
            except ValueError:
                raise ValueError(f"Access outside agent library '{allowed_root}' is forbidden.") from None
            if candidate.suffix.lower() == ".py" or any(
                part.startswith(".") or part == "__pycache__" for part in candidate.relative_to(allowed_root).parts
            ):
                raise ValueError("Code, cache and hidden index files in the agent library cannot be edited here.")
            return candidate

        if root is None and Path(relative_path).is_absolute():
            absolute = Path(os.path.expandvars(relative_path)).expanduser().resolve()
            if self._is_extra_definition(absolute):
                return absolute
            allowed_roots = self._configured_write_roots()
            for allowed in allowed_roots:
                try:
                    absolute.relative_to(allowed)
                    return absolute
                except ValueError:
                    continue
            allowed_list = ", ".join(str(r) for r in allowed_roots) or "none configured"
            raise ValueError(f"Absolute path '{absolute}' is outside the allowed folders: {allowed_list}")

        base_root = (root or self.PROJECT_ROOT).resolve()
        candidate = (base_root / clean_rel).resolve()

        try:
            candidate.relative_to(base_root)
        except ValueError:
            raise ValueError(f"Access outside root path '{base_root}' is forbidden.")

        return candidate

    def _is_extra_definition(self, path: Path) -> bool:
        """An agent file contributed by a folder or file listed in a library sources JSON."""
        # Lazy: core_engine imports this component when it loads, so this one reaches back only at call time.
        from core_engine.interface_core_engine import library_sources

        configs = [self.LIBRARY_ROOT / library_sources.LIBRARY_PATHS_FILE]
        return any(
            library_sources.is_inside_sources(path, self.LIBRARY_ROOT, configs, suffix)
            for suffix in library_sources.DEFINITION_SUFFIXES
        )

    def read_file_content(self, relative_path: str) -> FileContent:
        abs_path = self.resolve_project_path(relative_path)
        if not abs_path.is_file():
            raise FileNotFoundError(f"File not found: {relative_path}")
        content = abs_path.read_text(encoding="utf-8")
        return {"path": relative_path, "content": content}

    def write_file_content(self, relative_path: str, content: str) -> FileWritten:
        abs_path = self.resolve_project_path(relative_path)
        abs_path.parent.mkdir(parents=True, exist_ok=True)
        abs_path.write_text(content, encoding="utf-8")
        return {"path": relative_path, "bytes_written": len(content.encode('utf-8'))}

    def delete_path(self, relative_path: str) -> PathDeleted:
        abs_path = self.resolve_project_path(relative_path)
        if abs_path.is_dir():
            if any(abs_path.iterdir()):
                raise IsADirectoryError(f"Directory not empty: {relative_path}")
            abs_path.rmdir()
        elif abs_path.is_file():
            abs_path.unlink()
        else:
            raise FileNotFoundError(f"Path not found: {relative_path}")
        return {"path": relative_path, "deleted": True}

    def create_path(self, relative_path: str, kind: str = "file") -> PathCreated:
        abs_path = self.resolve_project_path(relative_path)
        if abs_path.exists():
            raise FileExistsError(f"Path already exists: {relative_path}")
        if kind == "directory":
            abs_path.mkdir(parents=True)
        else:
            abs_path.parent.mkdir(parents=True, exist_ok=True)
            abs_path.write_text("", encoding="utf-8")
        return {"path": relative_path, "created": kind}

    def get_directory_tree(self, relative_path: str = "") -> TreeNode:
        library_requested = relative_path == "library" or relative_path.startswith("library/")
        if library_requested:
            target_dir = self.resolve_project_path(relative_path)
            tree_root = self.LIBRARY_ROOT
            path_prefix = "library"
        else:
            target_dir = self.resolve_project_path(relative_path) if relative_path else self.PROJECT_ROOT
            tree_root = self.PROJECT_ROOT
            path_prefix = ""

        def _build_tree(p: Path, tree_root: Path = tree_root, path_prefix: str = path_prefix):
            rel = str(p.relative_to(tree_root)).replace("\\", "/")
            if path_prefix:
                rel = path_prefix if rel == "." else f"{path_prefix}/{rel}"
            if p.is_file():
                return {"name": p.name, "type": "file", "path": rel}
            children = []
            for child in sorted(p.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower())):
                is_python_cache = child.is_dir() and child.name.lower() in {"__pycache__", "_pycache__"}
                if child.name.startswith(".") or is_python_cache or (
                    child.is_file() and child.suffix.lower() == ".py"
                ):
                    continue
                children.append(_build_tree(child, tree_root, path_prefix))
            return {"name": p.name, "type": "directory", "path": rel, "children": children}

        if not target_dir.exists():
            raise FileNotFoundError(f"Directory not found: {relative_path}")
        result = _build_tree(target_dir)
        if not relative_path and self.LIBRARY_ROOT.is_dir():
            # The agent library with its subfolders (squads/, agents/, uncategorized/ ...).
            result["children"].append(_build_tree(self.LIBRARY_ROOT, self.LIBRARY_ROOT, "library"))
        return result


# Shared doorway instance used across the application.
editor_files = EditorFileOperations()
