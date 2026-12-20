from __future__ import annotations

import ast
import json

from parts import PreparedOptions, options


def _load(raw):
    try:
        return json.loads(raw) if raw else {}
    except (ValueError, TypeError):
        return {}


def prepare(task, context) -> PreparedOptions:
    """Read the one file, run deterministic checks (code decides the findings), and show them. The model
    only gives the verdict label over what code found; assemble attaches the code-computed issues."""
    path = str(task.input.get("file_path") or task.input.get("path") or "").strip()
    if not path:
        return PreparedOptions()
    data = _load(context.tool("read_file", path=path))
    if not isinstance(data, dict) or data.get("error"):
        return PreparedOptions()
    code = str(data.get("content") or "")
    issues = []
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        issues.append("Syntax error at line " + str(exc.lineno or "?") + ": " + str(exc.msg))
        tree = None
    if tree is not None:
        for node in ast.walk(tree):
            if isinstance(node, ast.ExceptHandler) and node.type is None:
                issues.append("Bare 'except:' at line " + str(node.lineno) + "; catch a specific exception.")
    context.extras["issues"] = issues
    context.extras["path"] = path
    summary = issues if issues else ["No syntax errors or bare-except handlers were found."]
    return options([{"id": "1", "title": path, "passages": summary}], max_groups=1, cap_chars=6000)
