# Link Collector

**One job:** list the links on one web page and pick the ones that fit the question.

| | |
| --- | --- |
| Single input | One URL and one question (`input_contract: url`) |
| Single output | Chosen links with URLs (`output_contract: url`) |
| Tools | `page_links` — locked to the one URL |
| The model's one choice | Which on-page links fit the question |
| Code does | Fetches the links (`prepare`); `check_choices` keeps only real listed links |
| Output line | `PICK <n> a` or `NONE <why>` |

## Diagnostic cases (`cases/`)

| Case | Expected |
| --- | --- |
| `normal` | `success` — fitting links are picked |
| `missing-input` | `nothing_found` — no URL |
| `tool-error` | `nothing_found` — the page could not be read |
| `misleading-evidence` | `nothing_found` — links exist but none fits; model writes `NONE` |

Run them in Agent Diagnostics; the part must clear its reliability bar (all cases to their expected
status through `run_part`) before a squad uses it.
