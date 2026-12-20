# PDF Reader

**One job:** read one PDF and return the passages that answer one question.

| | |
| --- | --- |
| Single input | One PDF URL and one question (`input_contract: pdf_url`) |
| Single output | Exact passages with pages (`output_contract: passages`) |
| Tools | `find_in_pdf`, `open_pdf`, `read_pdf_pages` — locked to the one PDF |
| The model's one choice | Which PDF passages answer it |
| Code does | Searches the PDF (`prepare`); `check_choices` keeps only real passages |
| Output line | `PICK <page> <letter>` or `NONE <why>` |

## Diagnostic cases (`cases/`)

| Case | Expected |
| --- | --- |
| `normal` | `success` — answering passages picked |
| `missing-input` | `nothing_found` — no PDF URL |
| `tool-error` | `nothing_found` — the PDF could not be opened |
| `misleading-evidence` | `nothing_found` — passages exist but none answers |

Run them in Agent Diagnostics; the part must clear its reliability bar (all cases to their expected
status through `run_part`) before a squad uses it.
