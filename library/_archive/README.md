# Pre-Novus7 archive

These are the Novous6 agents and squads, archived on 2026-12-19 at the start of the Novus7 rebuild
(see [Novus7/](../../Novus7/)). They are kept for reference and for the lessons they produced; they are
**not loaded** by the app.

The library scanner skips any folder named `_archive` (see `core_engine/logic_library_sources.py`,
`PRUNED_DIRS`), so nothing here appears in the agent catalog, the squad list, or any run.

## What moved here

| From | Why archived |
| --- | --- |
| `library/squads/research-squad/` | Rebuilt from matrix parts in Novus7 (its flow is the `prepare → pick → assemble` precedent). |
| `library/squads/topic-explorer/` | Archived with its lessons; superseded by the Novus7 agent matrix. |
| `library/squads/webpage-developer-squad/` | Superseded by Build/Command-Runner matrix agents. |
| `library/squads/skill-software-squad/` | Superseded by the Command Runner / skill parts. |
| `library/agents/codingagent/` | Standalone Novous6 agent; not part of the Novus7 matrix. |
| `library/agents/knowledge/` | Standalone agent + a duplicate `rag-retriever.yaml` (rag-squad keeps its own copy). |

The tests that exercised these definitions were moved to `tests/_archive/` at the same time.

## Still live (not archived)

`library/squads/code-squad/` and `library/squads/rag-squad/` remain loaded so the app still launches
during the Novus7 build. They are the built-in registry fallbacks and will be revisited in a later phase.

## Lessons

The run history and 38 lessons that these squads produced are in
[app_documentation/Novous6_Test_Results_and_Lessons.md](../../app_documentation/Novous6_Test_Results_and_Lessons.md)
and the plan docs under [app_documentation/](../../app_documentation/).
