# Retired Research Squad definitions

These are the Research Squad's members and micro agents from before its redesign
(`app_documentation/RESEARCH_SQUAD_REDESIGN_PLAN.md`, phase 3, 2026-12-12). They are kept for reference only:
Novous never loads anything in a `_retired/` folder (`core_engine/logic_library_sources.py` skips it, and the micro
agent loader reads only `micro/*.yaml`).

- `extraction-agent.yaml`, `verification-agent.yaml`: their jobs are now done by the Web Researcher
  (`discovery-agent`), the PDF Reader (`document-processing-agent`) and the Evidence Summarizer (`analysis-agent`),
  whose check tools Novous runs on every result (`tools/research_checks.py`).
- `micro/research-tool-check.yaml`, `micro/research-search-check.yaml`, `micro/research-evidence-check.yaml`: the
  members' check tools and `LeadPattern._research_end` replace these checkers.
- `micro/research-query-rephraser.yaml`: the automatic reworded search retry (`search_retry_micro`) is off in the
  research flow; the Web Researcher searches a subtopic its own way on its second try instead.

`tests/test_research_evidence.py` still uses the micro agents here to test the micro agent features.
