# Parts field guide — the 10 agents, in plain words

A quick reference you can read next to the part folders in this directory. Each folder here
(`web-searcher/`, `page-reader/`, …) is one **part**: a tiny agent that does one job.

## How any part works (the 4 steps)

A part is mostly **code**. The LLM (the model) is only used for **one small choice** — like a clerk
ticking a box on a form the manager prepared.

1. **Prepare (code)** — takes your one input, calls the part's tool, and turns the real results into a
   numbered multiple-choice list.
2. **Ask the model (the LLM)** — the model sees its job + the numbered options, and replies with **one
   fixed line** (e.g. `PICK 1 a`), or `NONE <why>` when nothing fits.
3. **Check (code)** — confirms the pick is a real option (not invented). One retry if the line is wrong.
4. **Assemble (code)** — code builds the final result from the ticked options. The model never writes the
   URLs, quotes or numbers itself — that's what stops it making things up.

So every part takes **one input** and gives back **one kind of output**, and the LLM's whole job is to
point at which prepared options to keep.

## The 10 parts

| Part | You give it | You get back | Tool it uses | What the model decides | How it works (plain) |
| --- | --- | --- | --- | --- | --- |
| **web-searcher** | a search `query` | a list of `url`s | internet search | which results are worth reading | Code runs your search and lists the hits (title + source); the model ticks the on-topic ones; code returns those links. |
| **link-collector** | a page `url` | a list of `url`s | page links | which links on the page fit | Code pulls every link on that page; the model ticks the ones whose text fits the question; code returns those links. |
| **knowledge-searcher** | a `query` | `document_id`s | knowledge search | which indexed docs are on-topic | Code searches your knowledge base and lists each matching document with a snippet; the model ticks the on-topic ones; code returns their ids. |
| **file-finder** | a `folder` ⚠ | `file_path`s | map files | which files match | Code lists the files under the folder; the model ticks the ones whose path matches the question; code returns those paths. |
| **page-reader** | a page `url` | `passages` (quotes) | fetch / search page | which passages answer the question | Code fetches the page and splits it into lettered passages; the model ticks the ones that answer the question; code returns those quotes. |
| **pdf-reader** | a `pdf_url` | `passages` | open / search PDF | which PDF passages answer it | Code searches the PDF and groups matching passages by page; the model ticks the answering ones; code returns them with page numbers. |
| **knowledge-doc-reader** | a `document_id` | `passages` | read indexed doc | which doc passages answer it | Code reads that indexed document and splits it into passages; the model ticks the answering ones; code returns them. |
| **file-reader** | a `file_path` ⚠ | `passages` | read file | which file lines answer it | Code reads the file and splits it into passages; the model ticks the ones that answer the question; code returns them. |
| **code-reviewer** | a `file_path` ⚠ | an `issues` verdict | read file | one verdict word | Code reads the file and runs fixed checks (parse the Python, look for bare `except:`), then the model only says **CLEAN** (nothing found) or **ISSUES**; code attaches the findings. |
| **command-runner** | a task in `text` | a pass/fail `label` | run a skill's command | which offered command to run | Code lists the commands the skill offers (here `project-tests`); the model picks the fitting one with a `RUN` line; code runs it and keeps the result only if it passed. |

⚠ **Known issues to revisit (from live testing):**
- **file-finder** — its input is labelled `file_path` but it actually wants a **folder**. Mislabelled contract; needs fixing.
- **file-reader / code-reviewer** — `read_file` returns nothing unless the app has an allowed **workspace root** set for that path.

## How to read an expanded case (in the Parts tab)

Click a part → **Recorded cases** → expand a case. You're looking at the exact handoff between code and
the model:

| Panel label | What it is |
| --- | --- |
| **Sent to the model** | the exact message the LLM receives — its job + the numbered options code prepared |
| **Model must reply `PICK …`** | the only answer shape allowed; `NONE <why>` means "nothing here fits" |
| **Recorded example reply** | the saved, known-good tick (e.g. `PICK 1 a`) |
| **Model actually replied** | what *your* live model said (only shown on "Run against model") |
| **Deliverable** | what code built from the tick — the actual output |

## The two buttons = who ticks the box

Both feed the same frozen tool output; only **who answers step 2** changes.

- **Replay recorded** — uses the saved known-good tick. Shows the part working as designed (no model, no
  internet). Answers: *"is the part wired correctly?"* — all 10 pass this.
- **Run against model** — makes your live local model tick the box right now. Answers: *"is my model good
  enough to choose correctly?"* — this is the real reliability check, and the slow one.
