"""Page Reader extra check: every accepted passage must appear in this task's tool results, so a quote
can only be one the page really contains (the verify_quotes rule, enforced for a part)."""

from __future__ import annotations


def _norm(text: str) -> str:
    return " ".join(str(text or "").split())


def check(accepted, context, opts):
    evidence = _norm(context.evidence_text())
    problems = []
    for pick in accepted:
        quote = _norm(pick.get("text"))
        if quote and quote not in evidence:
            problems.append(
                f"PICK {pick['group_id']} {pick['letter']}: its passage is not in the page's fetched text."
            )
    return problems
