# Page Reader

**One job:** read one web page and return the exact passages that answer one question.

| | |
| --- | --- |
| Single input | One URL and one question (`input_contract: url`) |
| Single output | `FOUND` passages, each with its URL and title (`output_contract: passages`) |
| Tools | `find_in_page`, `scrape_urls` — locked to the one URL the task was given |
| The model's one choice | Which lettered passages of the fetched page answer the question |
| Code does | Fetches the page (`prepare`), checks each pick is really on the page (`check`), builds the records (`assemble`) |
| Output line | `PICK 1 <letter>` per answering passage; `SKIP 1 <why>`; `NONE <why>` |

## How it works

1. `prepare.py` calls `find_in_page` with keywords from the question and letters the returned passages as
   group `1` (the page).
2. The model replies with `PICK 1 a`, `PICK 1 c`, `SKIP 1 …` or `NONE …`.
3. `blocks.check_choices` accepts the lines against the options; `check.py` additionally confirms each
   picked passage appears in the page's fetched text.
4. `assemble.py` builds `{url, title, quote}` records from the accepted picks — quotes come from the page,
   never from the model.

## Diagnostic cases (`cases/`)

| Case | Expected |
| --- | --- |
| `normal` | `success` — answering passages are picked |
| `missing-input` | `nothing_found` — no URL, so no options |
| `tool-error` | `nothing_found` — the page could not be fetched |
| `misleading-evidence` | `nothing_found` — passages exist but none answers; the model writes `NONE` |

Run them in Agent Diagnostics; the part must clear its reliability bar (5/5, each case to its expected
status) before a squad uses it.

## Known limits

- Reads one page per task; finding the URLs is a separate agent's job (Web Searcher).
- Passage selection is only as good as `find_in_page`'s term search; a question with no content words
  falls back to the question text as the search terms.
