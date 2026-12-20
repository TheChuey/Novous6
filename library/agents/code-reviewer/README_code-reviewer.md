# Code Reviewer

**One job:** review one code file with code-run checks and give a verdict label.

| | |
| --- | --- |
| Single input | One file path (`input_contract: file_path`) |
| Single output | A verdict + issues (`output_contract: issues`) |
| Tools | `read_file` — locked to the one path; the checks run in plain Python (`ast`) |
| The model's one choice | CLEAN or ISSUES over the code-computed findings |
| Code does | Runs the checks and lists findings (`prepare`); attaches them (`assemble`) — the model only labels |
| Output line | `LABEL <name>` or `NONE <why>` |

## Diagnostic cases (`cases/`)

| Case | Expected |
| --- | --- |
| `normal` | `success` — a clean file is labelled CLEAN |
| `missing-input` | `nothing_found` — no file path |
| `has-issues` | `success` — a file with a bare except is labelled ISSUES |
| `invalid-reply` | `error` — a label outside {CLEAN, ISSUES} is refused |

Run them in Agent Diagnostics; the part must clear its reliability bar (all cases to their expected
status through `run_part`) before a squad uses it.
