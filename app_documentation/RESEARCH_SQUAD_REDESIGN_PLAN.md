<!-- Approved 2026-12-12. Copy of C:\Users\43319\.claude\plans\redesign-research-squad-lets-lazy-trinket-of-bb1e7586-5e09-46da-9717-c8eaeefc081a.md : keep both copies the same. -->

# Plan: Research Squad redesign (Lead dispatches Web Researcher, PDF Reader, Evidence Summarizer; a Lead micro agent writes the report)

## Context

The Research Squad receives Topic Explorer's TOPIC PLAN (phase 2 works), but no research happens. In 22 of 24 live
tasks the 14B discovery-agent wrote "BLOCKED" before it called any tool, and nothing reached extraction (see
`app_documentation/RESEARCH_SQUAD_DISCOVERY_REDESIGN_PREP.md`). Discovery does 9 jobs in one turn. It fails the
mechanical ones (running a list of exact calls) and does the judgment job (relevance) well.

**What you decided:**
- The **Lead evaluates the Topic Explorer output** and gives each subagent **one specific job**.
- **Subagents are tool-using agents.** A URL may be a page to read, a page with something to download, or a start
  page that has to be searched within.
- **Search is part of the web agent's task.** **Novous runs the plan's exact calls** when that task starts, and the
  agent works from the results.
- **Old members are retired.** Their names are kept where they fit the new job.
- **A Lead micro agent writes the report** with all the facts and URLs. The **Lead writes only an abstract** of the
  failures and problems.

**Facts from the 5 test outputs (`Desktop\TEST TOPIC DEV Agent`) that the design handles:**
- **They are not the plan itself.** They are the Topic Explorer Lead's markdown summaries, in 5 different formats:
  one has no subtopic ids and one has no calls. The squad keeps reading the **code-built TOPIC PLAN** through
  `build_topic_plan.parse()`.
- **Suggested URLs are mostly start or search pages**, for example sba.gov/business-guide, investopedia `search?q=`,
  plato contents, hal.science/ and ourworldindata.org/. Article and PDF links come from the searches and from
  searching within those pages. That is the Web Researcher's job.
- **Many subtopics have no PDF source.** "No PDFs" is a normal result.
- **The Background link can be off-topic**, for example an "OpenAI rogue agent breach" page for "AI agent consultation
  business". It is treated like any other page and judged.
- **Every subtopic often gets the same 3 sites** (lesson 30). When all of a subtopic's calls find nothing, code adds
  one general search.

## The squad: names, jobs, outputs

| Member (id) | What it is | Its one job | Its output |
|---|---|---|---|
| **Research Squad Lead** (`research-squad-lead`, kept) | model, no tools | Reads the code-built **PLAN REVIEW** and **progress table**. Sends one task at a time, copied from its prompt with the ids filled in. Retries a gap once. Finishes. | Its tasks, and a final **ABSTRACT**: what failed and why |
| **Web Researcher** (`discovery-agent`, name kept, rebuilt) | model + tools | For **one subtopic per task**: works through the search results Novous already ran for it and through its suggested URLs. Opens pages, searches within start and search pages, follows links to articles and downloads, and runs its own extra searches when the planned ones found nothing. | **WEB RESULTS** lines, accepted by `check_web_results` |
| **PDF Reader** (`document-processing-agent`, name kept, rebuilt) | model + tools | For **one subtopic per task**: downloads and opens the PDFs waiting for it, searches inside each one for the subtopic's phrase and key terms, and reads the matching pages. Reports scans, password-protected files and files that are too large. | **PDF RESULTS** lines, accepted by `check_pdf_results` |
| **Evidence Summarizer** (`analysis-agent`, name kept, rebuilt) | model + check tool | For **one subtopic per task**: reads only the accepted web and PDF results, judges which are relevant and credible, and summarizes each useful source in its own words with one exact quote. Names a gap when nothing is useful. | **NOTES**, accepted by `check_evidence_notes` |
| **Report Writer** (`research-report-writer`, new micro agent of the Lead, role `editor`) | micro agent, 4k context | At finish, for **one subtopic at a time**: turns that subtopic's accepted notes into a readable report section, with every fact followed by its URL. Python refuses any link or number that the notes lack. Code joins the sections. | **RESEARCH REPORT** sections |
| Retired to `library/squads/research-squad/_retired/` | | `extraction-agent` and `verification-agent`; the micro checkers `research-tool-check`, `research-search-check`, `research-evidence-check` and `research-query-rephraser` | |

### Output formats (fixed lines, so code can check them, as Topic Explorer's tools do)

```text
WEB RESULTS S1.1 "AI agent consultation business model"
PAGE W1 https://www.sba.gov/business-guide/plan-your-business/write-your-business-plan | Write your business plan | 2,412 chars | "exact passage"
PAGE W2 https://www.investopedia.com/terms/b/business-model.asp | Business Model | 2,500 chars | "exact passage"
PDF https://www.sba.gov/sites/…/business-plan-guide.pdf | found on W1, link "Download the guide"
NOTHING https://www.sba.gov/business-guide | start page: no link about the phrase
NOTHING call 3 (site:ftc.gov) | the search returned no results

PDF RESULTS S1.1
DOC D1 https://www.ftc.gov/…/ai-guidance.pdf | Keep your AI claims in check | 14 pages | p.3 "exact passage" | p.7 "exact passage"
NOTHING https://…/scan.pdf | the PDF has no text layer (it may be a scan)

NOTES S1.1
NOTE W1 | R1 | SBA says a business plan should cover services, market and funding | "exact words from W1"
NOTE D1 p.3 | R1 | The FTC warns firms not to overstate what AI agents can do | "exact words from D1 page 3"
GAP none

RESEARCH REPORT: AI agent consultation business (plan tr_222d…)
ABSTRACT (Lead): 24 planned searches ran; 9 found links. S1.2 and S2.3 found nothing usable. 2 PDFs could not be read (a scan, HTTP 403). …
FINDINGS
R1 A business model that provides services and advice related to AI agents…
  S1.1 business model analysis: <the Report Writer's section, each fact followed by its URL>
SOURCES  [W1] Write your business plan, https://www.sba.gov/…   [D1] Keep your AI claims in check, https://www.ftc.gov/…
COVERAGE S1.1: 4 of 4 calls, 3 pages, 1 PDF, 5 notes | S1.2: GAP (4 of 4 calls and a general search, 2 pages, none relevant)
```

### How the Lead evaluates and dispatches

Code builds two sections in the Lead's state. This extends `lead_section` in `orchestration/logic_topic_plan.py`.
- **PLAN REVIEW.** Topic, readings and subtopics; calls per subtopic; suggested URLs split into content pages and
  start/search pages; PDF sources; weak spots, such as the same sites in every subtopic or no general search.
- **Progress table.** One row per subtopic:
  `S1.1 searched 4/4 (9 links) | web ✓ 3 pages | PDFs: 1 waiting | notes: –`.

The Lead's rules are fixed and short, in the style of the Topic Explorer Lead, the one that works live:
1. `discovery-agent`: "Research S1.1 on the web."
2. When the row shows PDFs waiting, `document-processing-agent`: "Read the PDFs for S1.1."
3. When the row shows at least one accepted source, `analysis-agent`: "Summarize the evidence for S1.1."
4. When a subtopic found nothing, send it once more: "Research S1.2 on the web; the planned searches found nothing,
   so search it your own way." After that it is a gap.
5. When every subtopic has notes or is a gap, finish. The final answer is only the **ABSTRACT** of the failures and
   problems. Novous then runs the Report Writer and assembles the RESEARCH REPORT.

## Implementation

**0. Copy of this plan.** The first thing after approval is a copy of this plan at
`app_documentation/RESEARCH_SQUAD_REDESIGN_PLAN.md`. It gets the progress checklist at the end of this file, and the
checklist is ticked after each phase so a later session can carry on from it. Keep the two copies the same, as with
the prep doc.

**A. Tools** (`tools/web_tools.py`, reusing `_fetch_page`, `_page_text`, `_pdf_read` and `_store_found`)
- `page_links(url, contains)`: the links on a page (text, URL, and whether each is a page, a PDF or a download),
  filtered by words.
- `find_in_page(url, terms)`: the passages of a page's **whole** text that contain the terms, not only the first
  2,500 characters.
- `open_pdf(url)`: downloads the PDF (25 MB at most) and stores it. Returns its id, title, page count, whether it has
  a text layer, and the first page. Needs a page-aware `_pdf_pages()` next to `_pdf_read`.
- `find_in_pdf(pdf_id, terms)` and `read_pdf_pages(pdf_id, pages)`.

**B. Check tools** (new `tools/research_checks.py`, in the style of `tools/topic_sources.py`)
- The three tools are `check_web_results`, `check_pdf_results` and `check_evidence_notes`. Each returns
  `{ok, problems, next}`.
- What they check:
  - every URL, title, page number and quote is in a tool result of this task (for notes: in an accepted result);
  - every planned URL and call is accounted for, as PAGE or NOTHING;
  - every subtopic id exists.
- They read the run's evidence through `tool_results(trace_id)`, imported lazily, as `_store_found` does. A task id is
  added to the recorded `ToolResult` if one is needed.
- They use `novous_steps.check_claims` and `normalise` for the quotes.

**C. Engine** (`orchestration/logic_topic_plan.py`, `orchestration/logic_orchestration.py`)
- **Running the plan's calls.** When a Web Researcher task starts, Novous runs the subtopic's exact calls at the same
  time through `StepsHost.call_tool`. Each call is recorded with `record_live_tool_result(…, "discovery-agent", …)`
  and emits `TOOL_CALL_START`/`END` inside the run's telemetry context. When every call comes back empty, one general
  search of the phrase follows.
- **What each agent receives.** Code sorts the results: web links go into the agent's task section, and PDF links go
  to the "PDFs waiting" queue. `_plan_calls_check` is removed, because code runs the calls.
- **Member sections.** Each member's section is built in code from `pick` and `task_ids`:
  - Web Researcher: the phrase, reading, exclude and never-use lists, the search results, and the suggested URLs
    with their labels;
  - PDF Reader: the queued PDF links;
  - Summarizer: the accepted results with page excerpts, and artifact ids for `read_artifact`.
- **Lead state.** The PLAN REVIEW and progress table go into the Lead's state. Coverage is computed from the recorded
  results (`coverage`, `searches`).
- **No topic plan.** A plain request becomes a one-subtopic plan `S0`, with general, factual and scholar calls built
  by `build_topic_plan.assignments`. Plain requests then take the same path.
- **The report at finish.** A new pipeline key `report_micro` (validated in `squads/logic_squad_folders.py` and
  `squads/schemas_squads.py`) works like this:
  - at the Lead's finish, the engine runs that micro agent once per subtopic, on the subtopic's accepted notes;
  - code assembles the RESEARCH REPORT: ABSTRACT, FINDINGS by reading, SOURCES and COVERAGE;
  - the report becomes the run's final answer and `last_work`, so the Manager handoff and Save to file get it.

**D. Squad files** (`library/squads/research-squad/`)
- **Rewrite the four prompts:** `discovery-agent.yaml`, `document-processing-agent.yaml`, `analysis-agent.yaml` and
  `research-squad-lead.md`.
  - There is no "BLOCKED" ending. A result is fixed lines, and NOTHING lines need a tool's reason.
  - Each agent has `require_tool_call`, its own check tool, and a reminder to call that check tool until it returns
    `ok: true`.
- **Add two micro agents** to `micro/`:
  - `research-results-check`: a checker decided in Python with `pass_when`, like `topic-plan-check`. It passes when the
    member's check tool returned `ok: true` this turn.
  - `research-report-writer`: an editor.
- **Change `squad.json`:**
  - members are the Lead plus the 3 agents;
  - edges: START → discovery; discovery → PDF / analysis / discovery / FINISH; PDF → analysis / PDF; analysis →
    discovery / FINISH;
  - `topic_plan_calls` stays on `discovery-agent`;
  - micro: `research-results-check` on all 3 agents, and `report_micro: research-report-writer`;
  - limits: `max_cycles` 40 and `run_timeout_s` 5400, because one subtopic per task means more tasks.
- **Retire the old files.** Move them to `_retired/`, and confirm that the folder loader ignores that subfolder.

**E. Tests**
- **New `tests/test_research_pipeline.py`**, with fake tools:
  - pre-run: every call of the picked subtopic runs; the general fallback runs when all calls are empty; never-use
    links are dropped; PDFs go to the queue;
  - the new page and PDF tools, using a small PDF made with PyMuPDF;
  - each check tool rejects a wrong quote, an unknown URL, an unknown subtopic and an unaccounted planned URL;
  - the report assembly and the editor's link rule;
  - the `S0` path for a request with no plan;
  - `_retired/` is ignored.
- **Update** `tests/test_topic_plan_input.py`, `tests/test_research_evidence.py` and `tests/test_research_search.py`.

**F. Docs and memory**
- `Novous6_AI_Application_Guide.md`: the section "From plan to research".
- `Novous6_Test_Results_and_Lessons.md`: a new entry and lesson.
- `novous_steps/README_novous_steps.md` and `micro_agents/README_micro_agents.md`: `report_micro`.
- The prep doc: mark both copies superseded.
- The memory note `topic-explorer-plans-only`: change "proposed fix" to the approved design.

**Order of work:** in phases, each of which ends with its tests passing, so the work can stop between any two
phases and nothing is left broken (see the progress checklist). `server.py` runs with reload, so edit `.py` files
only while no live run is going. Nothing is committed unless you ask.

**Constraints kept:**
- Topic Explorer never searches.
- The Lead splits the plan by subtopic ids.
- Plans arrive by run id, by the picker and by the Manager chain.
- Plain requests keep working.
- `parse()` and the plan's text format are unchanged.

## Verification

- `python -m pytest tests/test_research_pipeline.py tests/test_topic_plan_input.py tests/test_research_evidence.py
  tests/test_research_search.py tests/test_topic_explorer.py -q`, plus `Novous5-misc/tests/test_micro_agents.py` and
  `Novous5-misc/tests/test_novous_steps.py`.
- **A live run from the Orchestrator Manager with plan `tr_222d694da567463081e1e376b174123a`.** It passes when:
  - all 24 planned calls appear as `TOOL_CALL_END` events under `discovery-agent`;
  - the Web Researcher uses `page_links` or `find_in_page` on at least one start page;
  - PDFs are opened and searched;
  - every member's lines are accepted by its check tool;
  - the final answer is ABSTRACT, then FINDINGS with URLs, then SOURCES, then COVERAGE;
  - weak subtopics show as GAP lines rather than as a blocked run.
- **A live plain request with no plan** ("research the history of solar panels") reaches a report through `S0`.

## Decisions after Phase 1 (2026-12-12, built in Phase 2)

**1. At most 3 to 5 PDFs per subtopic.**
- The PDF queue of one subtopic holds at most `max_pdfs_per_subtopic` PDFs: a new key on the
  `document-processing-agent` node in `squad.json`, from 3 to 5, default 4.
- **The order slots are filled:** the plan's own PDF sources first (its PDF suggested URLs and the results of its
  `filetype:pdf` calls), then the PDF links the Web Researcher found on pages, in the order they were found.
- PDFs over the cap are not opened. They are listed in the progress table and under COVERAGE as "not read (over the
  cap of N)", so the report says what was left out.

**2. Every PDF that is downloaded is saved in the file manager's folder.**
- **Who saves it:** `open_pdf` saves each PDF it opens successfully during a squad run. The PDF Reader cannot skip
  it, because code does it as part of opening (lesson 27). Its result gains `saved_to`, the path inside the file
  manager.
- **Where:** the file manager's active root (`file_backend.workspace_root()`, the folder it points at), under
  `research_pdfs/<topic>_<date>/<subtopic>_<title>.pdf`. For example
  `research_pdfs/ai-agent-consultation-business_2026-12-12/S1.1_keep-your-ai-claims-in-check.pdf`.
  - Names are slugs: lower case, hyphens, at most about 60 characters each.
  - The topic and subtopic come from the task brief, which gains `topic`.
  - Without a brief: `research_pdfs/unsorted_<date>/<title>.pdf`.
  - **Never overwritten:** a name already taken gets `-2`, `-3`, and so on, as Save to file does in `squad_reports/`.
  - The same PDF opened twice in one run is saved once.
- **How:** a small `write_bytes(relative_path, data)` beside `write_file` in `file_manager/logic_file_manager.py`
  (today's `write_file` writes text only). It uses `resolve_workspace_path`, so it cannot write outside the folder.
  `web_tools` imports `file_manager.interface_file_manager` lazily. A failure to save never stops the PDF from being
  read; `save_error` says why.
- **Where it shows up:** the accepted DOC lines and the report's SOURCES give each PDF's saved path next to its URL.
- **Tests:** a PDF is saved under the expected name in a temporary root; nothing is overwritten; a PDF opened twice
  is saved once; a save failure still returns the PDF's text.

## Progress checklist (copied to app_documentation; ticked after each phase)

| Phase | Work | Stops safely? | Status |
|---|---|---|---|
| 0 | Copy this plan to `app_documentation/RESEARCH_SQUAD_REDESIGN_PLAN.md` | yes | done 2026-12-12 |
| 1 | A + B: page and PDF tools, check tools, and their unit tests. The squad's behaviour does not change yet. | yes | done 2026-12-12 |
| 2 | C: engine. Novous runs the plan's calls, member sections, PLAN REVIEW and progress table, the `S0` path, `report_micro`, the PDF cap, and saving PDFs to the file manager. Tests updated. | yes, old squad still loads | done 2026-12-12 |
| 3 | D: squad files. New prompts, micro agents, `squad.json`, old files moved to `_retired/`. Full test suite. | yes | done 2026-12-12 |
| 4 | E + F: remaining tests, docs and memory | yes | done 2026-12-12 |
| 5 | Live runs: plan `tr_222d…`, and a plain request | yes | stopped by the user 2026-12-13 after 5 live runs, none with a useful report; see [RESEARCH_SQUAD_LIVE_RUN_FINDINGS.md](RESEARCH_SQUAD_LIVE_RUN_FINDINGS.md) |

## Build notes (kept up to date as phases finish)

**Phase 1 (done 2026-12-12)**
- `tools/web_tools.py` section 2b: `page_links`, `find_in_page`, `open_pdf`, `find_in_pdf`, `read_pdf_pages`. Each
  document is fetched once into a small cache keyed by the link given (`_doc_cache`, 16 documents) and stored
  once per squad run as an artifact. New helpers: `_pdf_pages` (page by page) and `_pdf_title` (shared with `_pdf_read`).
- **Change from the plan:** the PDF tools take the PDF's **url**, not a `pdf_id`, so a small model never has to
  carry an id between calls.
- `tools/research_checks.py`: `check_web_results`, `check_pdf_results` and `check_evidence_notes`, built on plain
  functions (`check_web_lines`, `check_pdf_lines`, `check_note_lines`, `accepted_sources`, `accepted_notes`,
  `build_evidence`, `task_results`) that Phase 2 reuses. They read the run through `tool_results`, now exported by
  `orchestration/interface_orchestration.py`.
- **What Phase 2 must provide:** when it hands a member a task, Novous records a tool result named
  `research_task_brief`, attributed to that member, whose content is JSON
  `{topic, subtopic, phrase, reading, urls: [{url, label}], pdfs: [{url, found_on}], never_use: [domain]}`
  (`topic` was added for naming saved PDFs; see Decisions after Phase 1). The checks treat
  everything after the member's latest brief as "this task". Source ids for the summarizer come from
  `accepted_sources(results, subtopic)`: W1, W2, ... and D1, D2, ... in order of acceptance.
- Tool wording for prompts was added to `tools/data/tool_prompts.json`.
- **Novous's docstring tools.** Novous reads each tool's arguments, allowed values and `Returns JSON` shape from its
  docstring and signature (`novous_steps.tool_spec`), checks real calls against them (`check_input`,
  `check_output`), and builds the agent's "## Available Tools" section from the catalog: the one-line wording in
  `tool_prompts.json` plus each argument's description from the function's `parameter_descriptions`. Every new
  tool has all three; `test_novous_reads_every_new_tools_docstring_and_arguments` and
  `test_the_new_tools_outputs_match_their_docstrings` keep them in step.
  **Rule for later phases:** any field a tool adds, such as `saved_to?` and `save_error?` on `open_pdf` in Phase 2,
  goes into its docstring's `Returns JSON` shape (optional fields end in `?`), and any new argument gets a
  `parameter_descriptions` entry and a `tool_prompts.json` line in the same change.
- Tests: `tests/test_research_pipeline.py` (19 tests). Full suite: 137 passed and 2 failed. The 2 failures were there
  before this work: `tests/test_topic_explorer.py::test_no_member_can_search_or_read_pages` (the Topic Explorer
  members now have `ask_micro_agent`) and `::test_lead_finishes_as_soon_as_the_plan_is_built` (the Lead prompt's
  wording changed).

**Phase 2 (done 2026-12-12)**
- **New module `orchestration/logic_research_flow.py`** holds the flow; `logic_orchestration.py` only calls it
  (about 220 lines of hooks, all in `LeadPattern`, named `research_*`). The flow is on when the squad has
  `research_role` nodes **and** the run has a plan (`LeadPattern.research_on`). The current `squad.json` has no
  `research_role` yet, so the old flow runs unchanged until Phase 3.
- **Settings** (validated in `squads/logic_squad_folders.py` and `squads/schemas_squads.py`, kept by the builder in
  `frontend/static/js/squads/pipeline_model.js`; set them in `squad.json`, the builder has no fields for them):
  - node `research_role`: `web`, `pdf` or `notes`, at most one node each; the `web` node must be the node with
    `topic_plan_calls`;
  - node `max_pdfs_per_subtopic`: 3 to 5 (default 4), only on the `pdf` node;
  - pipeline `report_micro`: the Report Writer's micro agent id; needs `research_role` nodes; the engine uses it
    only when it is an editor.
- **Before a research member's turn** (`LeadPattern._research_start`): the task's subtopic is the first id the
  Lead named (`S0` included), else the first subtopic waiting for that member; a task naming several gets a note
  that it covers only the first. Novous records the task brief (`research_flow.brief`, now with `topic` and
  `role`), **then**, on the Web Researcher's first task for a subtopic, runs all of the subtopic's calls at the
  same time (`research_flow.run_calls`, 4 at once) through `LeadPattern.research_call`: each call shows as the
  member's own `TOOL_CALL_START`/`END` and is kept as its tool evidence. One general search of the phrase is added
  when every call is empty, unless the plan already has that exact general search. Wikipedia fallback results of
  a `site:` search are dropped (prep doc, section 3). Links are de-duplicated, Never use links dropped, and `.pdf`
  links go to the PDF queue. A scratchpad note `T1 plan calls for S1.1` lists every call and what it found.
- **The PDF queue** (`research_flow.pdf_queue`): the subtopic's suggested `.pdf` URLs, then the PDF links its
  searches found, then those the Web Researcher reported from pages; at most the cap; the rest are listed as
  "over the cap" in the progress row and COVERAGE.
- **Member sections** (`research_flow.web_section`, `pdf_section`, `notes_section`) replace the topic-plan
  section and the previous member's reply. The Summarizer sees each accepted source with its quotes and up to
  1,500 characters of the text read (12,000 in all).
- **The Lead** sees `Research plan and progress`: the PLAN REVIEW (sizes, start/search pages, weak spots) and one
  row per subtopic with its next task, copied from `research_flow.next_step`: web, then PDFs while any wait (2
  tries), then the summary when a source is accepted (2 tries), else one web retry "search it your own way", then
  a gap. A named plan that cannot be loaded tells the Lead to finish "blocked" (no `S0`, which would search the
  run id). The automatic reworded search retry (`search_retry_micro`) is off in this flow.
- **Change from the plan: the result check is done in code, not by a micro agent.** After a research task,
  `LeadPattern._research_end` counts it only when the member's check tool returned `ok: true` for its subtopic in
  that task; otherwise the task fails with the check's last problems. Accepted lines count even when the reply
  after them said BLOCKED or ran out of rounds. So **Phase 3 does not need the `research-results-check` micro
  agent**; only `research-report-writer` is new.
- **The finish** (`LeadPattern._research_finish`): the Lead gets `research_flow.ABSTRACT_PROTOCOL` and the
  progress, failed searches and recorded problems, and writes only the ABSTRACT. The Report Writer runs once per
  subtopic with accepted notes (`micro_agents.run_micro`, the notes as the work and their quotes as evidence);
  its section is used only when it passed and kept every note's URL, otherwise the notes themselves are shown and
  COVERAGE says why. `research_flow.report` assembles ABSTRACT, FINDINGS by reading, SOURCES (cited sources only,
  `[S1.1 D1] Title. URL (saved: path)`) and COVERAGE. The report is the final answer, an artifact (`kind:
  report`) and `last_work` (agent = `report_micro`), so the Manager handoff and Save to file get it.
- **Saving PDFs:** `file_backend.write_bytes` and `unique_path` in `file_manager/logic_file_manager.py`;
  `web_tools._save_pdf` names the file from the member's latest brief.
- Tests: new `tests/test_research_flow.py` (18) and 4 PDF-saving tests in `tests/test_research_pipeline.py` (now
  23). Full suite: 159 passed and the same 2 pre-existing Topic Explorer failures. The plan's
  `Novous5-misc/tests/test_micro_agents.py` and `test_novous_steps.py` are not in this checkout.
- **Left for Phase 3:** the new prompts must tell each member to call its check tool until `ok: true` and reply
  with its lines; `squad.json` gets the three `research_role` values, `max_pdfs_per_subtopic`, `report_micro`,
  the new edges and limits; then remove `_plan_calls_check`, `topic_plan_member_section`'s old use for this squad,
  and update `tests/test_topic_plan_input.py` (it reads the current `squad.json`).

**Phase 3 (done 2026-12-12)**
- **The three members were rewritten** (`discovery-agent.yaml`, `document-processing-agent.yaml`,
  `analysis-agent.yaml`, version 2). Ids are kept and the names now say the job: **Web Researcher**, **PDF Reader**,
  **Evidence Summarizer**. Each has `require_tool_call` and `remind_every_turn`, numbered steps, its fixed line
  format, and the reminder "call your check tool with your lines until it returns `ok: true`, then reply with your
  lines exactly as you passed them". There is no BLOCKED ending.
  - Web Researcher tools: `find_in_page`, `page_links`, `scrape_urls`, `internet_Search_URL_finder`,
    `factual_lookup`, `check_web_results`; 16 tool rounds. **`scrape_urls` was added** (not in the plan) because
    the other tools' descriptions point to it.
  - PDF Reader tools: `open_pdf`, `find_in_pdf`, `read_pdf_pages`, `check_pdf_results`; 18 tool rounds.
  - Evidence Summarizer tool: `check_evidence_notes`; 6 tool rounds.
  - The "## Available Tools" section of each prompt was rendered by Novous's own
    `AgentLibrary._render_tools_section` (the docstring tools), not written by hand.
- **The Lead** (`research-squad-lead.md`, version 2) copies the four fixed tasks from the progress row ("Research
  S1.1 on the web.", "Read the PDFs for S1.1.", "Summarize the evidence for S1.1.", and the web retry). Its final
  answer is only the ABSTRACT. It finishes "blocked" when limits stop it or the plan could not be loaded.
- **New micro agent `micro/research-report-writer.yaml`**: role `editor`, no tools, `input: work`, one item,
  2 attempts, then an error (the engine then shows the notes themselves). **No `research-results-check`**: Phase 2
  does that check in code.
- **`squad.json`**: members are the three agents; nodes `discovery-agent` (web, `topic_plan_calls` 8, `max_calls`
  20, 900 s), `document-processing-agent` (pdf, `max_pdfs_per_subtopic` 4, `max_calls` 12, 900 s) and
  `analysis-agent` (notes, `max_calls` 16, 600 s); `report_micro: research-report-writer`; limits `max_cycles` 40
  and `run_timeout_s` 5400; no `micro` key. **Change from the plan: the edges are a full mesh** (START → Web
  Researcher, every member → every member and → FINISH, 13 edges), because the Lead's next task comes from the
  progress row and can be any member.
- **Retired** with `git mv`, so the history follows the files: `extraction-agent.yaml` and
  `verification-agent.yaml` → `_retired/`; the micro agents `research-tool-check`, `research-search-check`,
  `research-evidence-check` and `research-query-rephraser` → `_retired/micro/`. `_retired/README.md` says why.
  **The loader did not skip `_retired/` on its own**, so `"_retired"` was added to `PRUNED_DIRS` in
  `core_engine/logic_library_sources.py`. The micro loader reads only `micro/*.yaml`, so it never sees them.
- **Engine cleanup:** `LeadPattern._plan_calls_check` and `logic_topic_plan.unrun_calls` were removed, and
  `topic_plan_coverage` no longer counts unrun planned calls. The old topic-plan member flow
  (`topic_plan_member_section`, `merged_member_input`, coverage) **is kept** for any squad that has
  `topic_plan_calls` but no `research_role`.
- **Tests:** 4 new tests in `tests/test_research_flow.py` (now 22), the last a whole run from plan to report: the real
  squad, a fake site and Lead, the real tools and check tools. `tests/test_topic_plan_input.py` now checks that the
  Web Researcher receives the plan. Its test that every planned call must be tried is gone, because code runs
  them. `tests/test_research_evidence.py` loads the retired rephraser from `_retired/micro/` for its retry tests
  and checks the full-mesh routing. Full suite: **162 passed** and the same 2 pre-existing Topic Explorer
  failures.
- **Left as is:** the builder's unsaved draft `library/squads/research-squad/.builder-draft.json` (gitignored,
  2026-12-11) still lists the 5 old members. The builder restores it when the squad is opened and only notes that
  the saved squad changed. **Discard draft** there, or saving it brings the old members back without the
  research roles.
- **Left for Phase 4:** the docs and memory (section F), and the README notes on `report_micro` and
  `max_pdfs_per_subtopic`.

**Phase 4 (done 2026-12-12)**
- **Docs:**
  - application guide: the section "Research Squad" replaces "Research Squad status"; "From plan to research" is
    rewritten; the tests section names `tests/`;
  - lessons doc: the test log entry, **lesson 32** ("Give a small model one job per task, and let code do the
    mechanical steps") and dated status lines on lessons 21, 22, 23, 25 and 31;
  - `squads/README_squads.md`: a table of the research settings; `micro_agents/README_micro_agents.md`:
    `pipeline.report_micro`; `novous_steps/README_novous_steps.md`: the other users of its checks;
    `orchestration/README_orchestration.md`: `logic_topic_plan.py` in the module tree;
    `orchestration/LEAD_ORCHESTRATION.md`: the other node fields; `tools/README_tools.md` and
    `Novous_Software_Architecture.md`: the tool plugin list;
  - both copies of the prep doc are marked superseded.
- **Memory:** `topic-explorer-plans-only` is trimmed, and two new notes were added: `research-squad-redesign`
  (the user's decisions) and `novous-docstring-tools`.
- **The outside test suite (`E:\Novous5-misc\tests`) found 5 failures caused by phases 1 to 3**, all against
  the architecture rules (`Novous_Software_Architecture.md`):
  - A component may have at most two `logic_<topic>.py` and 7 files. **`orchestration/logic_research_flow.py`
    was merged into `orchestration/logic_topic_plan.py`** as its last section, "The research flow". Its
    `lead_section` is now `research_lead_section`, the Phase 2 aliases `context_lines` and `sub_title` are gone,
    and `LeadPattern` reaches the flow as `topic_plans.*`. Where earlier notes say `research_flow.X` or
    `logic_research_flow.py`, read `logic_topic_plan.X`.
  - `tools/research_checks.py` is a tool plugin. It was added to `PLUGINS` in `test_architecture.py`, to the tools
    folder list in `test_tools_and_components.py`, to the architecture doc and to `tools/README_tools.md`.
    `topic_sources.py` was added to the last two as well, because they lacked it.
  - The tool count in `test_tools_and_components.py` (41 → 49) and the tool list in `test_interfaces.py` now
    include the 8 new tools.
- **Correction:** the Phase 2 notes say `test_micro_agents.py` and `test_novous_steps.py` are not in this
  checkout. They are in `E:\Novous5-misc\tests`, and they pass in the combined run.
- `tests/test_research_search.py` needed no change.
- Tests: repo suite 162 passed (the same 2 pre-existing failures). Combined with `E:\Novous5-misc\tests`: 1037
  passed, 7 failed, all known (see the lessons doc's test log for 2026-12-12).
- **Left for Phase 5:** the live runs. Before them, discard the builder's stale draft (see Phase 3).

**Phase 5 (in progress, 2026-12-12 and 13; nothing committed since Phase 4's `9d69822`)**
- **Your decisions after live run 1:**
  - **Web reading:** "Try another model first". The Web Researcher runs on `mistral-nemo:latest` instead of
    qwen2.5-coder:14b (`discovery-agent.yaml`).
  - **Lead tasks:** "Reject a wrong task". Novous refuses a research task that is not a row's next task and
    names the one to send (`logic_topic_plan.check_task`, `LeadPattern.research_task_or_reject`). It refuses a
    finish while a row has a task a member can still take (`research_finish_or_reject`).
  - **Failures:** "the lead agent should try other subagents and skip the failed agents results and skip to
    another subagents work. the final summary will contain an empty space where the subagents was skipped and why
    the error occurred". Built as follows:
    - a member whose task failed is skipped for that subtopic (`Subtopic.skipped`, `task_done(reason=...)`);
    - its row moves on to the next member's work (`next_step`);
    - under each subtopic the report shows a slot line for each member: `[skipped] <member>: <why>`,
      `[empty] ...` or `[not reached] ...` (`member_slots`);
    - when all of the Lead's decisions are refused, Novous sends the first open task itself
      (`research_fallback`).
- **Other changes:**
  - **Limits and routing:**
    - `run_timeout_s` is now 2700, because the Manager caps a node at 3600 s.
    - Each member has `required_tools` set to its own check tool, so a turn that never calls the check is sent
      back (`_build_profile`, `listed_tools`).
    - **Routing:** added START → PDF Reader, START → Evidence Summarizer and START → FINISH (16 edges). A
      failed task leaves the run at START, which before only led to the Web Researcher. So when the Web
      Researcher failed, the Lead could not send any other member.
  - **Wording:**
    - The skip reason is one line: "T1 timed out after 900 s; check_web_results never accepted its lines
      (last problem: ...)." or "T2 failed: it never called check_web_results." (`check_summary`).
    - A run that ends blocked says "the run finished as blocked".
- **Fixes after live run 3:**
  - The engine (`core_engine/logic_core_engine.py`):
    - a bad-argument error names the tool's real arguments and the ones sent (mistral-nemo sent `query` to
      `find_in_page`, which takes `terms`);
    - a reply while the member's check tool last said `ok: false` gets one correction to fix the lines and
      check again.
  - The quote check (`tools/research_checks.py` `_plain`) forgives PDF line-break hyphens ("AI- enabled") and
    unreadable characters (U+FFFD). Before this, a correct quote was refused 4 times until the task timed out.
- **Live runs** (Manager → research-squad, plan `tr_222d694da567463081e1e376b174123a`, test server on port
  8011):
  1. **Manager `tr_339d…`, qwen Web Researcher.** It made up page quotes and resent the same lines; 3 web tasks
     timed out. A report was built with GAPs.
  2. **Manager `tr_17d4…`, mistral-nemo.** It never called its check tool, so every web task failed. The run
     was stuck at START (see Routing above).
  3. **Manager `tr_2ff21f711b414a9690488baf456b3484`, squad `tr_2f4dbea0e2e04886882ac72c8ed09e97`.**
     - **What worked:**
       - Novous ran S1.1's 4 planned calls.
       - The refused task was handled: the Lead's retry of the skipped Web Researcher was refused, and it sent
         the PDF Reader.
       - The PDF Reader (qwen) opened 3 PDFs and saved one under `research_pdfs/`. One PDF was refused by
         robots.txt.
     - **What failed:**
       - T1 Web Researcher failed: wrong argument name, then it replied without re-checking.
       - T2 PDF Reader timed out at 900 s: its correct quote was refused (fixed above), it kept a quote over
         500 characters, and each round took about 2 minutes.
     - I cancelled the run at 23:34 to restart with the fixes.
  4. **Manager `tr_4954f12d088b403a902a161d605ba7bd`, squad `tr_9292179d510943ffa5df26cc038d7841`
     (2026-12-13, 13:06).**
     - **What worked:**
       - The skip rule: the Lead's early finish was refused, and it moved on to the PDF Reader and the
         Summarizer.
       - The PDF Reader's lines for S1.2 were accepted (T5).
       - The Evidence Summarizer ran and its notes were accepted (T6).
     - **What failed:**
       - T1 Web Researcher "done", but with only three NOTHING lines for the suggested start pages. The planned
         searches had found 10 links, and it opened none.
       - T2 PDF Reader used all 18 rounds on 4 PDFs: its first check missed 3 PDFs, a DOC line had no `D1`, and
         it reopened a PDF it had read.
       - T3, T4, T7 and T8 Web Researcher (mistral-nemo) failed within about 45 s each:
         - its lines were near misses: the header over two lines (`WEB RESULTS`, then `S1.2`), `PAGE <url>`
           without `W1`, and a literal `\n` in a quote;
         - after one missing-tool correction and one refused-check correction, the turn ended after 6 of its 20
           rounds.
       - T9: 16 `find_in_page` calls with the url alone (no `terms`), all errors. It then wrote its calls as a
         Python block, with an argument `page_links` does not take.
- **Your decision after live run 4:** a Research Squad run stopped by its time limit stays "incomplete", but the
  Manager keeps its report as the deliverable and does not send that squad again ("Incomplete, no rerun").
  Built as follows:
  - `SquadStoppedAtLimit` (`logic_orchestration.py`): the Manager's `_run_task` raises it when a squad ended
    `incomplete` with outcome `limit_reached` and a research report (`last_work.task_id == "report"`);
  - the task's status is `incomplete`, the squad counts as reached (position), and the report is the
    deliverable that the next squad is handed (`last_success` includes `incomplete`);
  - `validate_decision` refuses sending a squad again after its `incomplete` task;
  - the Manager's run then ends `incomplete`, even if it finished "complete" (`ManagerPattern._consolidate`).
  - Other squads' `incomplete` runs fail their task as before.
- **Why run 4 kept going with no useful work** (it was cancelled at 34 minutes with 3 weak notes, all from FTC
  policy PDFs):
  - the Web Researcher failed 7 of its 8 tasks;
  - the plan gives every subtopic the same three government sites, and its 8 suggested URLs are all start pages;
  - nothing stopped a failing member: the skip rule moves on to the next subtopic, so every subtopic was tried.
- **Your decisions after run 4 (second):**
  - **Stop a failing member:** after a member fails 2 tasks in a row (`STOP_AFTER_FAILURES`), Novous sends it no
    more tasks in the run (`stop_member`, `Subtopic.stopped`, called from `_research_end`). Its unreached work
    shows as `[skipped] <member>: stopped after 2 failed tasks in a row (T1, T3); ...` in the report and as
    `stopped (...)` in the progress rows.
  - **Web Researcher model:** `gemma3:12b`. Ollama gives it no tool support, so the engine
    (`Agent._chat_with_tools`) sends the request again without tools when Ollama says "does not support tools".
    It adds `TEXT_TOOL_INSTRUCTION` (write calls as JSON) to the system message, and returns each result as a
    user message, because gemma3's chat template drops `tool` messages. A smoke test against the real model
    passed.
  - The plan's sources (Topic Explorer) were not changed.
- **Fixes after live run 4:**
  - **The checks** (`tools/research_checks.py`) forgive layout when the evidence is right:
    - a PAGE or DOC line without its id is numbered (W1, D1, ...);
    - a header over two lines is joined, and a header without an id takes the brief's subtopic;
    - a literal `\n` in a quote reads as a space.
  - **One new check rule:** with no PAGE line, at least one of the links the searches found must be reported
    (`search_links`, and the brief's new `found` list for later tasks).
  - **The engine:** a reply while the check still refuses is sent back up to 3 times a turn
    (`Agent.MAX_CHECK_CORRECTIONS`), and each correction repeats the check's problems.
  - **`find_in_page`:** `terms` is optional; empty gives the start of the text. The docstring,
    `parameter_descriptions`, `tool_prompts.json` and the Web Researcher's generated tool section changed
    together.
  - **The PDF Reader:** `max_pdfs_per_subtopic` is now 3. It needs about 3 calls a PDF, so 4 PDFs left too few
    of its 18 rounds.
- **Tests:**
  - repo suite: 179 passed, plus the 2 known Topic Explorer failures (after run 3 it was 171, first recorded as
    172);
  - `tests/test_research_flow.py` has 35 tests and `tests/test_research_pipeline.py` has 27;
  - `E:\Novous5-misc\tests\test_manager.py`: 16 passed, 2 of them new (the time-limit rule).
- **Live run 5: Manager `tr_c22cc5e9bf4143cfb38b0bc9e2fb52b5`, squad `tr_8aa921aed7834be499fd03835717aa2d`
  (2026-12-13, 13:48 to 14:08; gemma3:12b Web Researcher).**
     - T1 web S1.1 used all its rounds (16 calls) without getting lines accepted.
     - T2 PDF Reader called its check 11 times, none accepted, and timed out at 900 s.
     - T3 web S1.2 was accepted, with 2 pages: the first accepted web pages in five runs.
     - Argument errors fell to 1, and gemma3's text tool calls worked.
     - The user stopped the test.
- **Status:** Phase 5 was stopped by the user after run 5. What the five runs taught, and what is still open, is in
  [RESEARCH_SQUAD_LIVE_RUN_FINDINGS.md](RESEARCH_SQUAD_LIVE_RUN_FINDINGS.md). The plain request (S0) was not run.
  Nothing has been committed since `9d69822`.
- **Left on disk by the live runs:**
  - PDFs in `file_manager/workspace/research_pdfs/` (untracked);
  - telemetry runs, scratchpad entries, and the Manager's handoff folders.
