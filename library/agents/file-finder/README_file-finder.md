# File Finder

**One job:** map a folder and pick the files that match the question.

| | |
| --- | --- |
| Single input | One folder and one question (`input_contract: file_path`) |
| Single output | Chosen file paths (`output_contract: file_path`) |
| Tools | `map_files` — locked to the one folder |
| The model's one choice | Which files match |
| Code does | Maps and flattens the tree (`prepare`); `check_choices` keeps only real listed paths |
| Output line | `PICK <n> a` or `NONE <why>` |

## Diagnostic cases (`cases/`)

| Case | Expected |
| --- | --- |
| `normal` | `success` — matching files are picked |
| `missing-input` | `nothing_found` — the tree has no files |
| `tool-error` | `nothing_found` — the folder could not be mapped |
| `misleading-evidence` | `nothing_found` — files exist but none matches |

Run them in Agent Diagnostics; the part must clear its reliability bar (all cases to their expected
status through `run_part`) before a squad uses it.
