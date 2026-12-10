---
title: Research query rephrase
description: Records one distinct search query proposed for a research retry.
section: documents
scripts:
- scripts/rephrase.py
roles:
- micro
timeout_s: 30
---
# Research query rephrase

## How to run
Choose one new search phrase for the original topic. Preserve its essential concepts and do not add
unsupported facts. Keep core technical terms: for example, if the topic says "AI agent", retain "AI agent"
in the phrase rather than replacing it with "assistant". Preserve the purpose as well: for a consulting
business, every phrase must include consulting, consultation, or advisory services. Use exactly the
requested strategy:
- `synonyms`: use a different wording for the service, such as consulting or advisory.
- `use-case`: name a concrete task, for example "AI agent consulting for customer support automation".
- `industry`: name a concrete sector, for example "AI agent consulting services for healthcare".
These are exploratory search terms, not factual claims about the user or a source. Pass the original topic,
your proposed phrase, the strategy, and all prior search phrases.
Set `anchor` to the topic's exact core technical term; when the topic is about AI agents, use "AI agent".
The candidate must contain that same term. Do not select a generic word such as "business" as the anchor.
The `previous_queries` argument must be a **string containing JSON**, not an array. For example, inside
args write `"previous_queries": "[\"AI agent consultation business\"]"` (or `"[]"` if there are none).
Run rephrase_query once and report the RESULT line. If it is BLOCKED, report the reason; do not pretend
the query was accepted or searched.

## How it works
The model proposes the phrase and anchor. The command checks that the anchor occurs in both the topic and
phrase, validates input and strategy, and rejects repeats. It cannot establish that the selected anchor
fully captures the topic's meaning, that a search was run, or that any source is factual.
