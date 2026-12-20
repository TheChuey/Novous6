"""Code Reviewer assemble: the verdict label the model gave, with the issues code computed in prepare."""

from __future__ import annotations


def assemble(opts, accepted, context):
    label = accepted[0]["label"] if accepted else None
    return {"verdict": label, "issues": context.extras.get("issues", []), "path": context.extras.get("path", "")}
