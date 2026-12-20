# Knowledge Searcher

**One job:** search one knowledge branch and pick the on-topic document hits.

| | |
| --- | --- |
| Single input | One query and one branch (`input_contract: query`) |
| Single output | Chosen document paths (`output_contract: document_id`) |
| Tools | `search_knowledge_branch` — locked to the one query/branch |
| The model's one choice | Which branch hits are on-topic |
| Code does | Runs the search (`prepare`); `check_choices` keeps only real listed hits |
| Output line | `PICK <n> a` or `NONE <why>` |

## Diagnostic cases (`cases/`)

| Case | Expected |
| --- | --- |
| `normal` | `success` — on-topic hits are picked |
| `missing-input` | `nothing_found` — no query |
| `tool-error` | `nothing_found` — the search failed |
| `misleading-evidence` | `nothing_found` — hits exist but none is on-topic |

Run them in Agent Diagnostics; the part must clear its reliability bar (all cases to their expected
status through `run_part`) before a squad uses it.
