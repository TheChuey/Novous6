# Command Runner

**One job:** choose and run one of a skill's offered commands, and report the result.

| | |
| --- | --- |
| Single input | One task and a skill's commands (`input_contract: text`) |
| Single output | The command + its PASS result (`output_contract: label`) |
| Tools | `run_skill` — only the listed commands |
| The model's one choice | Which offered command (and choice) to run |
| Code does | Lists the commands (`prepare`); runs the picked one and checks it PASSed (mode check) |
| Output line | `RUN <command> <choice>` or `NONE <why>` |

## Diagnostic cases (`cases/`)

| Case | Expected |
| --- | --- |
| `normal` | `success` — a command runs and passes |
| `missing-input` | `nothing_found` — fewer than 2 commands |
| `command-fails` | `error` — the command ran but did not pass |
| `exit` | `nothing_found` — the model writes `NONE` |

Run them in Agent Diagnostics; the part must clear its reliability bar (all cases to their expected
status through `run_part`) before a squad uses it.
