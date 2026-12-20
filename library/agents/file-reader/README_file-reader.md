# File Reader

**One job:** read one local file and return the answering passages.

| | |
| --- | --- |
| Single input | One file path and one question (`input_contract: file_path`) |
| Single output | Exact passages (`output_contract: passages`) |
| Tools | `read_file` — locked to the one path |
| The model's one choice | Which file lines answer it |
| Code does | Reads and splits the file (`prepare`); `check_choices` keeps only real passages |
| Output line | `PICK 1 <letter>` or `NONE <why>` |

## Diagnostic cases (`cases/`)

| Case | Expected |
| --- | --- |
| `normal` | `success` — answering passages picked |
| `missing-input` | `nothing_found` — no file path |
| `tool-error` | `nothing_found` — the file could not be read |
| `misleading-evidence` | `nothing_found` — passages exist but none answers |

Run them in Agent Diagnostics; the part must clear its reliability bar (all cases to their expected
status through `run_part`) before a squad uses it.
