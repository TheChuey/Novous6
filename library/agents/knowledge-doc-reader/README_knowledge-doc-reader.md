# Knowledge Doc Reader

**One job:** read one indexed document and return the answering passages.

| | |
| --- | --- |
| Single input | One document path and one question (`input_contract: document_id`) |
| Single output | Exact passages (`output_contract: passages`) |
| Tools | `read_knowledge_branch_document` — locked to the one document |
| The model's one choice | Which document passages answer it |
| Code does | Reads and splits the document (`prepare`); `check_choices` keeps only real passages |
| Output line | `PICK 1 <letter>` or `NONE <why>` |

## Diagnostic cases (`cases/`)

| Case | Expected |
| --- | --- |
| `normal` | `success` — answering passages picked |
| `missing-input` | `nothing_found` — no document id |
| `tool-error` | `nothing_found` — the document could not be read |
| `misleading-evidence` | `nothing_found` — passages exist but none answers |

Run them in Agent Diagnostics; the part must clear its reliability bar (all cases to their expected
status through `run_part`) before a squad uses it.
