# Web Searcher

**One job:** search the web for one query and choose which result URLs are worth reading.

| | |
| --- | --- |
| Single input | One search query (`input_contract: query`) |
| Single output | Chosen result URLs with titles (`output_contract: url`) |
| Tools | `internet_Search_URL_finder` |
| The model's one choice | Which numbered results are on-topic |
| Output line | `PICK <n> a` per useful result; `SKIP <n> <why>`; `NONE <why>` |

Feeds **Page Reader**: its `url` output satisfies Page Reader's `url` input, so a squad can chain
Web Searcher → Page Reader and the Lead loops Page Reader once per chosen URL.

Cases: `normal` (success), `missing-input`, `tool-error`, `misleading-evidence` (all `nothing_found`).
