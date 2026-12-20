# Novous7 test results and lessons

This log preserves lessons from Novous5 development and records verified Novous7 test runs. Read it before
changing how agents, squads or the Manager work, and add to it after a test run or real run reveals something
worth retaining.

## Test results log

Record only tests that were actually run. Include the date, command, outcome, and any relevant failure or
environment note; keep raw logs and machine-specific secrets out of this file.

Use this format:

```text
### YYYY-MM-DD — brief scope
- Command:
- Result:
- Notes:
```

### 2026-12-19 — Agent diagnostics and stability control
- **Command:** `python -m pytest tests\test_agent_diagnostics.py tests\test_research_flow.py tests\test_research_pipeline.py E:\Novous5-misc\tests\test_architecture.py E:\Novous5-misc\tests\test_engine_architecture.py -q -p no:cacheprovider`
- **Result:** 174 passed. This was a targeted run, not the full suite.
- **Local-model and browser checks:** On an isolated test server, `gemma4:e2b` called the diagnostic in-memory
  tool and read back its result. A Research Report Writer micro-agent test completed and was unassessed. An
  Evidence Summarizer diagnostic produced a tool call, but the missing exact fixture was reported as an error;
  this was not a validated research result. A draft handoff did not insert the squad objective.
- **Lesson:** Prompt-generated examples can misunderstand the input contract or describe a test instead of
  providing usable input. Review and, when needed, correct the inferred contracts and regenerate; do not treat
  simulated check results as proof of real validation. See the
  [diagnostics plan](AGENT_DIAGNOSTICS_STABILITY_CONTROL_PLAN.md).

### 2026-12-13 — Research Squad live run 5 (phase 5, stopped)
- **Command:** Manager run `tr_c22cc5e9bf4143cfb38b0bc9e2fb52b5`, same plan; squad run
  `tr_8aa921aed7834be499fd03835717aa2d`; Web Researcher on gemma3:12b, with the stop rule and the run 4 fixes.
- **Result:**
  - 3 tasks in 20 minutes: the first web task ran out of rounds, and the PDF Reader timed out after 11 refused
    checks.
  - The second web task was accepted, with 2 pages.
  - The user stopped the test.
- **Command:** `python -m pytest tests -q -p no:cacheprovider`
- **Result:** 179 passed, plus the 2 known Topic Explorer failures.
- **Notes:** what all five runs taught is in
  [RESEARCH_SQUAD_LIVE_RUN_FINDINGS.md](RESEARCH_SQUAD_LIVE_RUN_FINDINGS.md).

### 2026-12-13 — Research Squad live run 4 (phase 5)
- **Command:** Manager run `tr_4954f12d088b403a902a161d605ba7bd` on the test server (port 8011), plan
  `tr_222d694da567463081e1e376b174123a`; squad run `tr_9292179d510943ffa5df26cc038d7841`.
- **Result:**
  - What worked: the skip rule and the refused finish; the PDF Reader's lines for S1.2 and the Summarizer's notes
    were accepted.
  - What failed: the Web Researcher (mistral-nemo) failed 6 of its 7 tasks with near-miss lines, and the one it
    passed reported only start pages. Lesson 33 has the details.
  - The PDF Reader ran out of rounds on 4 PDFs.
- **Fixes:**
  - checks that forgive layout and require one found link;
  - up to 3 corrections that repeat the check's problems;
  - `find_in_page` with no terms;
  - 3 PDFs per subtopic;
  - the user's rule for a time-limited run.
- **Command:** `python -m pytest tests -q -p no:cacheprovider`
- **Result:** 175 passed, plus the 2 known Topic Explorer failures. `E:\Novous5-misc\tests\test_manager.py`:
  16 passed, 2 of them new.

### 2026-12-13 — Research Squad live runs 1 to 3 (phase 5, in progress)
- **Command:** Manager runs on a test server (port 8011) with plan `tr_222d694da567463081e1e376b174123a`.
- **Result:**
  - **Run 1 (qwen Web Researcher):** made-up quotes and repeated lines; 3 web tasks timed out.
  - **Run 2 (mistral-nemo):** never called its check tool, and the run stayed at START, where only the Web
    Researcher could be sent.
  - **Run 3:**
    - What worked: the planned calls ran, and refused tasks were handled. The PDF Reader opened and saved PDFs.
    - What failed:
      - the Web Researcher used a wrong argument name and replied without checking again;
      - the PDF Reader timed out because a correct quote was refused: the PDF text had "AI- enabled".
    - Run 3 was cancelled to restart with the fixes.
- **Fixes:**
  - the skip rule and report slots (the user's decision);
  - routes from START to every member and to FINISH;
  - `required_tools`;
  - argument names in bad-argument errors;
  - one correction for a reply after a refused check;
  - the quote check forgives line-break hyphens and U+FFFD.
- **Command:** `python -m pytest tests -q -p no:cacheprovider`
- **Result:** 171 passed, plus the 2 known Topic Explorer failures (173 tests; first recorded as 172 passed).
- **Notes:** details and next steps are in `RESEARCH_SQUAD_REDESIGN_PLAN.md`, "Phase 5".

### 2026-12-12 — Research Squad redesign (phases 1 to 4)
- Command: `python -m pytest tests -q -p no:cacheprovider`
- Result: 162 passed, 2 failed. The 2 failures predate this work: `tests/test_topic_explorer.py`'s
  `test_no_member_can_search_or_read_pages` (Topic Explorer's members now have `ask_micro_agent`) and
  `test_lead_finishes_as_soon_as_the_plan_is_built` (the Lead prompt's wording changed). New tests:
  `tests/test_research_pipeline.py` (23) and `tests/test_research_flow.py` (22, one of them a whole run from plan
  to report against a fake site).
- Command: `python -m pytest tests E:/Novous5-misc/tests -q -p no:cacheprovider`
- Result, first run: 1032 passed, 12 failed, 1 skipped. Five failures came from this work, all against the
  architecture rules, and were fixed:
  - orchestration had a third `logic_<topic>.py` and an eighth file, so `logic_research_flow.py` was merged into
    `logic_topic_plan.py`;
  - `tools/research_checks.py` was not listed as a tool plugin;
  - two tests count or list the built-in tools, and these now include the 8 new ones.
- Result, after the fixes: 1037 passed, 7 failed, 1 skipped. The failures are the 2 Topic Explorer ones above and
  the known ones (lesson 12): the load-sensitive Manager test, which passes alone; the skills library list;
  `html-components`; `test_closing_the_stream_kills_the_process`; and the timing test `test_timeout_is_clamped`,
  which passed in a smaller run.
- Notes: offline only. The rebuilt squad has not run live.

### 2026-12-10 — Research Squad receives the TOPIC PLAN (phase 2)
- Command: `python -m pytest tests -q`
- Result: 120 passed. That includes 23 new tests in `tests/test_topic_plan_input.py` and the updated routing
  test in `tests/test_research_evidence.py`.
- Command: `python -m pytest tests E:/Novous5-misc/tests -q -p no:cacheprovider`
- Result: 996 passed, 4 failed, 1 skipped. The 4 failures are the known ones (lesson 12):
  - the load-sensitive Manager test, which passes alone (85 of 85 Manager, Lead and squad-folder tests);
  - the skills library list;
  - `html-components`;
  - `test_closing_the_stream_kills_the_process`.
- Command: `node --test E:/Novous5-misc/tests/test_*.mjs`
- Result: 104 passed.
- Live run 1, Manager `tr_a80e36587ad84a2ab184ca43f6cdbba1`: request "Research the topic in the chosen topic
  plan.", with `topic_plan_run` = `tr_222d694da567463081e1e376b174123a`. It ended incomplete.
  - The Manager was told a plan was given and sent research-squad first.
  - The squad loaded the plan (6 subtopics, 24 calls). The Lead split it on its own ("Search S1.1 and S1.2
    from the topic plan."), and discovery got exactly those subtopics' calls and URLs.
  - Every search link was a relative `/go/v1/…` redirect, so scrape_urls read nothing.
  - Discovery ran 1 of its 8 calls before reporting no usable sources. The rephrasing retry then replaced the
    plan with reworded topics that drifted off it.
  - The Manager re-planned with Topic Explorer. The second Research Squad run loaded that plan from the
    Manager's handoff.
- Fixes, then live run 2, Manager `tr_437a4477a6b344a5a493c7437c24158c`. It ended incomplete (lesson 31).
  - Relative links: gone, and absolute sba.gov URLs were scraped with text.
  - The new call check fired as designed ("did not run 7 of their 8 planned calls"). The count of calls not
    yet run fell from 5 to 3 across tasks, and one task ran 9 searches for S2.1–S2.3.
  - Discovery still ran only 1 or 2 calls in most turns, and the micro checkers failed most replies.

### 2026-12-10 — Topic Explorer, planning-only rebuild
- Command: `python -m pytest tests\test_topic_explorer.py -q`
- Result: passed, 63 tests, after the Lead's finish fix (lesson 28).
- Command: `python -m pytest tests E:\Novous5-misc\tests -q`, run before `pass_when` was added (lesson 27).
- Result: 967 passed, 5 failed.
  - Four failures were known before:
    - the Manager test that fails only under full-suite load (14 of 14 pass alone);
    - the skills library test (`research-query-rephrase` is not in its expected list);
    - the `html-components` case;
    - `test_closing_the_stream_kills_the_process`.
  - The fifth, `test_timeout_is_clamped`, is open. It fails under pytest even alone, while the same call made
    directly returns SUCCESS. The code sandbox was not changed.
  - After `pass_when` was added, the micro agent and Topic Explorer tests passed (106 tests). The full suite
    has not been rerun since.
- Command: `node --test E:/Novous5-misc/tests/test_*.mjs`, and `node --input-type=module --check` on the two
  edited files, `pipeline_model.js` and `squad_developer.js`.
- Result: 104 passed; both files passed the check.
- Source-list check: a development script read each site's URLs with Novous's own `scrape_urls` and ran one
  `site:` search per site.
  - About 35 start pages passed.
  - Six search pages answer with results: MedlinePlus, Investopedia, ERIC, PubMed, NASA NTRS and PBS.
  - Left out:
    - oecd.org, doaj.org and europepmc.org (403);
    - loc.gov, usda.gov, rand.org, gao.gov, iea.org, weforum.org and mayoclinic.org (robots.txt);
    - nrel.gov (not a public host);
    - mckinsey.com and npr.org (timeout);
    - plos.org (502).
  - After about 120 searches the search engine began timing out, so `filetype:pdf` searches are unconfirmed
    (lesson 29).
- Runs: on a separate local server, all with the request `research the topic of ai agent cosulation business`.
  - `tr_e177ccff8a5e425d986209334153509a`: incomplete. The checker's model failed breakdowns that the check
    tool had accepted. Fixed with `pass_when` (lesson 27).
  - `tr_222d694da567463081e1e376b174123a`: complete in 10 cycles.
    - The TOPIC PLAN had 2 readings and 6 subtopics, with sources for each, the exact search calls, a
      background Wikipedia URL and 9 suggested URLs.
    - The only search was the interpreter's one Wikipedia lookup.
    - Members failed 3 turns, each for a real reason, then passed: one turn did not call its check tool, one
      put 5 subtopics in one reading and used an unknown category, and one wrote a phrase without the anchor.
    - After the plan was built, the Lead sent the source planner its task again and rebuilt (lesson 28).
    - Afterwards the 9 suggested URLs were opened with the page reader: 6 gave readable pages. 3 were
      Investopedia search pages that loaded but showed no result list for their long phrases.
  - `tr_ef0e5e7412dd46f3a1720a220987b215`: started to confirm the Lead fix and stopped by the user at cycle
    2. The fix is not yet confirmed live.
- Notes:
  - The plan's quality is weak (lesson 30).
  - Records from these runs and from the stopped `tr_e9f57a1049fe4fd39bc39c7b2ce7caee` remain in Novous: run
    records, squad metrics, scratchpad entries and artifacts.

### 2026-12-09 — automatic research search retry
- Command: `python -m pytest tests\test_research_evidence.py tests\test_research_search.py E:\Novous5-misc\tests\test_micro_agents.py E:\Novous5-misc\tests\test_squad_folders.py E:\Novous5-misc\tests\test_lead_pattern.py -q`
- Result: passed, 146 tests.
- Notes: a separate local-model test used simulated no-sources responses and real web searches; it did
  not run the whole squad. See lesson 24 for the successful search and the subsequent exhausted budget.

### 2026-12-09 — Research Squad live retry run
- Run: `tr_7608878cd5c6498391d8f62645278aa6`, requested topic `research the topic of ai agent cosulation business`.
- Result: incomplete, blocked after four Discovery calls. Each returned ten web search results; the
  rephraser produced and Discovery searched all three distinct retry queries. No `scrape_urls` calls
  were recorded. See lesson 25 for unsupported claims in the blocked results and final answer.
- Notes: run through a separate local Novous server with the updated code; the run's records remain in
  Novous. The broader architecture/skill runtime suite had 131 passes and the previously documented
  `html-components` case failure.

### 2026-12-09 — Novous7 architecture and engine checks
- Command: `python -m pytest E:\Novous5-misc\tests\test_architecture.py E:\Novous5-misc\tests\test_engine_architecture.py -q`
- Result: passed, 92 tests.
- Notes: `python about\about.py` synchronized the Novous7 heading and browser-tab titles.

### 2026-12-09 — Research Squad application build
- Command: created and saved `Research Squad` through Squad Developer, then started
  `tr_ab9d8cfceda24ec395dae689f67ddc0b` through `/api/orchestration/run/start`.
- Result: partial. The live run reached Discovery, Extraction, Document Processing, Analysis and Verification.
  Discovery through Analysis completed and handed off artifacts; Verification failed, and the Lead's final
  status was `incomplete`.
- Notes: the run was inspected in Run Inspector under Execution and Context Window. It recorded 27
  telemetry events, 10 scratchpad entries, 5 artifacts, and model context for the Lead and members.
  No dedicated research skill, browser interaction, PDF/DOCX-specific extraction, OCR, citation-verification,
  or conditional-routing capability was available to complete the build. No application source-code change
  was made for this build.

## How to add a lesson

- **Where:** a lesson about one component goes in that component's `LESSONS_<component>.md` (for example
  [../orchestration/LESSONS_orchestration.md](../orchestration/LESSONS_orchestration.md)). A lesson that
  holds across the app goes here as well, linked to the component lesson that showed it.
- **What to write:**
  - **Seen in:** the run (date, request, trace id) or the change, and the evidence (a scratchpad entry, a test,
    a screenshot);
  - **Lesson:** what it means for how Novous should work;
  - **Status:** *addressed* (what changed, and where) or *open* (the proposed fix).
- Leave out private content and local paths; describe them instead.
- When an open lesson is fixed, change its status; don't delete the lesson.

## Lessons documents

| Document | Covers |
| :--- | :--- |
| [../orchestration/LESSONS_orchestration.md](../orchestration/LESSONS_orchestration.md) | Lead and Manager runs: the first Manager runs (2026-12-08), the handoff, squad metrics, Literature Review's checked graph, its first four test runs with times and context sizes (2026-12-09), the repeat rule, and the open fixes |
| [RESEARCH_SQUAD_LIVE_RUN_FINDINGS.md](RESEARCH_SQUAD_LIVE_RUN_FINDINGS.md) | The rebuilt Research Squad's five live runs (2026-12-13): why none produced a useful report, what was fixed, and what is open |
| [WEBPAGE_DEVELOPER_SQUAD_LEARNINGS.md](WEBPAGE_DEVELOPER_SQUAD_LEARNINGS.md) | Real Webpage Developer runs (2026-12-05): working folders and permissions, reading supplied content, scripted runs. Some file paths in it predate later moves. |
| FLASK_SQUAD_LEARNINGS.md | The Python Flask squad that first proved fixed skill commands (2026-12-04). The application guide links it, but the file is missing. |
| SKILL_SOFTWARE_SQUAD_LEARNINGS.md | What building the Skill Software Squad taught, and a recipe for the next skills squad. The application guide links it, but the file is missing. |

## Working with small local models

Most runs use `qwen2.5-coder:14b`. These lessons are about how such a model behaves inside Novous.

1. **The tone of a tool's output outweighs the prompt.**
   - **Seen in:** the first two-squad Manager run (orchestration lesson 2). The prompt said "no content folder
     is fine". The tool's note said "The user chose no folder", and the model stopped as blocked.
   - **Lesson:** a tool result must state the next action plainly ("this is fine; now run …"). Don't rely on the
     prompt to override a discouraging note.
   - **Status:** open for `choose_assets_folder`. Apply it to every new tool's output.
2. **Models invent evidence, so evidence must come from code.**
   - **Seen in:** Webpage Developer replied with `RESULT:` lines no command printed, and Novous discarded them.
     A Lead's final answer described a review "with 8 references" that was never written (orchestration
     lesson 5). The 2026-12-05 runs show the same pattern.
   - **Lesson:** keep verification in code: skill results, the check that a reply quotes only commands that
     ran, and Novous check steps. Never let a model's claim stand in for a check.
   - **Status:** addressed in the skill runner and the Lead's result checks. Open for consolidations that
     claim work no task did: seen again in two of three blocked Literature Review runs on 2026-12-09
     (orchestration lesson 5).
3. **"Complete" must be earned in the graph, not claimed.**
   - **Seen in:** Literature Review finished "complete" with no citation check, because the check step was
     missing from its graph (orchestration lesson 3).
   - **Lesson:** a squad whose result must be checked needs the check as a Novous step on the only path to
     FINISH. Prompt instructions alone are skipped.
   - **Status:** addressed 2026-12-08: Literature Review's only path to FINISH is now
     review_writer → build-references → check-citations → FINISH (orchestration lesson 3).
4. **A retry helps with chance, not with something missing.**
   - **Seen in:** a Webpage Developer member that skipped a required command succeeded when retried
     (2026-12-05). The Manager re-ran a squad whose missing content folder only the user could supply, and
     got the same failure (orchestration lesson 4).
   - **Lesson:** retry when the failure looks random, and change the task when retrying. When only the user
     can supply what is missing, stop and say what is needed.
   - **Status:** open for the Manager's protocol.

## Squads working together

5. **Hand over deliverables, not summaries, in the form the receiver reads.**
   - **Seen in:** the Manager passed Literature Review's summary as text; Webpage Developer reads content from
     a folder (orchestration lesson 1).
   - **Lesson:** a run's deliverable is the last member's work, not the Lead's summary. Pass it as a file where
     the next squad reads files.
   - **Status:** addressed 2026-12-08: the Manager's handoff folder and the pre-filled content window.
6. **Prompts and graphs drift apart.**
   - **Seen in:** a Lead prompt told the Lead to use a step that is not in its graph. Squad Developer already
     warns when a prompt names a tool its agent doesn't have (for example "prompt still names factual_lookup").
   - **Lesson:** when a graph changes, check its Lead's prompt. A readiness check could flag steps a prompt
     names that the graph lacks.
   - **Status:** open (an idea for Squad Developer's readiness check). The Literature Review case is fixed:
     its graph now has the step its prompt names.
7. **Windows make long runs interactive.**
   - **Seen in:** a Manager run that included Webpage Developer asked for a project folder, a page type and a
     content folder, and asked again when the squad was retried.
   - **Lesson:** a Manager run with squads that open windows needs the user present. Retries repeat the
     windows, and scripted answers (`output_folder`, `assets_folder`, `choices`) avoid them.
   - **Status:** noted. Pre-filling helps: the handoff pre-fills the content window.

## Developing and testing the app

8. **Tests prove the mechanics; only real runs show the behaviour.**
   - **Seen in:** the Manager passed its tests, which use a scripted model and stubbed squads. Its first real
     two-squad run exposed the handoff gap.
   - **Lesson:** after a change to how agents or squads work, do a real run on the local model, read its
     scratchpad, and record what it taught here.
9. **A browser check finds what unit tests can't.**
   - **Seen in:** the Orchestrator Manager canvas drew FINISH hidden behind the second squad. Only a Playwright
     screenshot showed it; the layout tests passed.
   - **Lesson:** after a UI change, load the page in a browser (Playwright with Chrome), click through it and
     look at screenshots.
10. **`node --check` misses syntax errors in ES modules here.**
    - **Seen in:** with Node 24, `node --check file.js` passed a broken quote in a `.js` file that uses
      `import`.
    - **Lesson:** check frontend modules with `node --input-type=module --check < file.js`. The node suite
      (`node --test "E:/Novous5-misc/tests/test_*.mjs"`) still catches errors in the modules it imports.
11. **Test against a separate server, and know what a real test leaves behind.**
    - **How:** start a temporary server with
      `NOVOUS_RAG_AUTOSTART=0 NOVOUS_RAG_STOP_WITH_NOVOUS=0 python -m uvicorn server:app --port 8011`, so the
      usual server and the RAG daemon are untouched.
    - **What it leaves:**
      - saving the Manager writes `library/manager/`;
      - runs leave scratchpads in the Run dropdown and add to squads' metrics;
      - Manager runs write handoff folders in `orchestration/data/manager_handoffs/`.
    - Clean up, or say what was left.
12. **Known test failures, and load-sensitive tests.**
    - Two tests fail for reasons unrelated to recent work: the `html-components` built-in skill case, and
      `test_closing_the_stream_kills_the_process`.
    - Timing tests (for example `test_timeout_is_clamped`) can fail while a model is running on the same
      machine. Rerun them alone before suspecting a change.
13. **Repository housekeeping.**
    - When Git reports dubious ownership for a checkout, add that repository path with
      `git config --global --add safe.directory <repository-path>`.
    - Files mix CRLF and LF line endings: keep each file's own when editing. Git stores LF
      (`core.autocrlf=true`).
    - Only the files `.gitignore` allows are tracked. `app_documentation/` keeps the AI guide, this log, and
      the Webpage Developer learnings in git; generated snapshots stay local.

## Measuring runs

14. **"Not an error" is not "success".**
    - **Seen in:** after the first Manager runs, squad metrics called Literature Review and Webpage Developer
      `healthy`, with every run "successful", though 6 of their 7 runs had ended `incomplete` (orchestration
      lesson 6).
    - **Lesson:** a run has more outcomes than pass and fail. Count each status on its own, give a success
      only for `success`, and leave a user's Stop out of a squad's health. Check that a metric agrees with the
      runs it counts.
    - **Status:** addressed 2026-12-08 in `SquadRegistry.record_squad_run`. Counts saved before the fix stay
      as they were.

## Working with outside sources

15. **Check each outside source live before a squad depends on it.**
    - **Seen in:** adding PubMed Central, World Bank reports, NASA NTRS, SEC EDGAR and AP/Reuters news to
      `factual_lookup` (2026-12-08). The offline tests passed, but live calls showed:
      - PMC article pages answer bots with a captcha, Europe PMC's PDF links answer 403, and its search API
        timed out or answered empty 3 times in 4: NCBI's own API is the dependable route, and PMC full text
        can't be read;
      - NCBI lists PMC's newest papers first unless the search asks for `sort=relevance`;
      - GDELT answered 429 to most calls even 15 seconds apart, so AP and Reuters now come from the news
        search engine first, with GDELT as the fallback;
      - Reuters forbids reading its pages (robots.txt and HTTP 401), so its articles are cited from their
        snippets and never offered to the page reader;
      - NTRS sends its PDFs from a signed S3 link whose bucket answers 403 for robots.txt, and World Bank PDFs
        redirect to another host. Both broke reading or matching a PDF to its record until handled;
      - a single author written "Surname, Given" was split in two by the comma.
    - **Lesson:** an outside source's behaviour (rate limits, robots.txt, redirects, name formats, default
      sort order) only shows on live calls. Before wiring a source into a squad, call it live and run its
      results through the whole chain (lookup, page reading, Build references, Check citations). Then turn
      each surprise into an offline test.
    - **Status:** addressed for these five sources; offline tests in the test suite (`test_web_tools.py`,
      `test_novous_steps.py`) cover each case above.

## Lead squads on the real model

16. **A small model copies the nearest text; it does not compose what a rule describes.**
    - **Seen in:** four Literature Review runs (2026-12-09, orchestration lessons 8 and 11). The Lead's prompt
      says to turn the request into a three-to-six-word phrase and use it in every task. Instead the Lead
      copied each finder's role description, field list included, into the task. The one correct phrase was
      the prompt's own worked example. The finders left out the optional `Read:` lines in their output format.
    - **Lesson:** put the exact words a model must write where it writes them (a task template, a required
      line). Keep words you don't want searched for out of the descriptions it reads. A value every step needs,
      such as the search phrase, is safer carried in a field or by code than restated by the model.
    - **Status:** open (orchestration lessons 8 and 11 give the proposed fixes).
17. **Every step in a graph needs a way forward when its output is useless.**
    - **Seen in:** Literature Review's backup path, source_finder → url_finder → page_reader → review_writer.
      When url_finder found only off-topic pages, the Lead finished blocked with eight good papers in hand,
      rather than send junk to the page reader (orchestration lesson 9).
    - **Lesson:** when drawing a graph, ask of each step what the Lead can do if the step returns nothing
      useful. An optional step (such as reading pages) needs an arrow around it.
    - **Status:** open for Literature Review.
18. **A test that rewords what the prompt says hides rule conflicts.**
    - **Seen in:** the Lead prompt says to send "Build the references" after every writer result. The squad's
      test sent "Build the references again" the second time, so it passed, while the real Lead used the
      prompt's words and was refused as a repeat until the run stopped (orchestration lesson 7).
    - **Lesson:** script tests with the exact words the prompt tells the model to use, including on second
      and third rounds.
    - **Status:** addressed 2026-12-09: the repeat rule now lets a Novous step take the same task on new work,
      and a test uses the prompt's exact words.

19. **A built squad is only partial until its real capabilities are proven.**
    - **Seen in:** the 2026-12-09 Research Squad build. Novous7 created and registered a Lead, five
      sub-agents, assigned reusable tools, and saved a linear pipeline. A live run reached every pipeline
      member, but Verification failed and the final run ended `incomplete`.
    - **Lesson:** separate application existence from execution success. Save and Run Inspector can prove
      that a squad definition is registered and that handoffs occurred, but they do not prove evidence quality,
      browser rendering, document conversion, OCR, or citation verification. Record unavailable capabilities
      explicitly and do not call the build complete until a final answer survives Verification.
    - **Status:** open. The Research Squad now exists with a lead and five specialized members. The
      requested reusable research skills, browser/document-specific tools, and automatic evidence-directed
      routing remain absent. The initial build made no source-code changes; later evidence safeguards and
      Lead-directed follow-up edges are described below.

20. **A source list and a success status do not prove accessible, verified evidence.**
    - **Seen in:** Research Squad run `tr_53b5a8bc698644e8acc087f62a4aa169`, about AI consulting for small
      businesses. The user reported that two links they checked were paywalled or blocked. The run returned
      `success` and its final answer labeled all findings verified, while the Verification Agent's output
      marked one finding incomplete.
    - **Lesson:** prefer relevant open primary sources and public datasets, check retrieved content instead
      of assuming a URL is accessible, and label access unknown when it is not confirmed. Verify claims
      against actual source passages; a search snippet, another agent's assertion, or a successful run is not
      proof. Report missing evidence rather than inventing details or verification.
    - **Status:** prompts and bounded follow-up routing were updated. Access checking depends on tool
      results, and Verification has no web retrieval tool. Automated replacement of blocked sources and
      end-to-end verification remain untested.

21. **A plausible research report can be produced without any tool calls.**
    - **Seen in:** run `tr_2e8aa0d7e09c447cbc6a79c6d089cb3d` recorded zero tool calls, but included source
      records, apparent quotations, and verified claims. Independent checks found two URLs returned 404,
      two returned 403, and one timed out. A 403 or timeout alone does not establish that a URL was invented;
      none of the run's source content or quotations was supported by its recorded tool evidence.
    - **Lesson:** require actual recorded search and reading results, not a model's description of a tool
      call. Preserve uncertainty and failed access in the final report; never turn an incomplete verification
      into a verified claim.
    - **Status:** Discovery and Extraction require tool calls. Squad-specific strict micro checkers fail on
      missing search/page results and links absent from recorded tool results; Analysis and Verification
      receive evidence checks. Strict checkers fail on uncertainty, errors, empty input, and automatic
      checker-tool failures. The Lead can retry failed tasks or revisit Discovery after Verification, within
      existing limits. These checks occur after each agent turn, not each tool call. They do not prove a URL
      is open, assess every claim, or enforce final-report fidelity. Focused automated
      tests pass; the updated squad has not yet completed a validated live research run.
    - **Update 2026-12-12:** the rebuilt Research Squad checks its members' lines in code. A check tool accepts
      a URL, title, page number or quote only when it is in a tool result of the same task, and the report is
      assembled from accepted notes only (lesson 32). Not yet confirmed live.

22. **Search failure, lack of relevant evidence, and checker failure are different problems.**
    - **Seen in:** run `tr_f6b2eb41ed15479db74df1db63ad27b0` made one search, received broad Wikipedia
      fallback results, did not scrape pages, and stopped without using its remaining retries. Its assertion
      that sources could not be accessed was not established by page reads. Run
      `tr_89f3b167371743d4a1f97ac338274689` searched and retrieved five pages, but its first Discovery
      task failed when a checker could not validate its own quote and a strict search checker returned
      unclear despite a recorded search. Later attempts used the same search phrase, contrary to the final
      answer's claim of various search terms.
    - **Lesson:** expose search errors and fallback provenance, refine search language rather than repeating
      a narrow phrase, and do not confuse a checker failure with proof that no evidence exists. Preserve
      accessible retrieved material as unverified until its relevance and claims are checked.
    - **Status:** the search tool reports primary-search status, bounded errors and budget exhaustion, and
      whether results came from web search or Wikipedia. Discovery permits four calls. After an explicit
      no-usable-sources response backed by a completed search, the orchestrator now automatically requests
      up to three distinct queries and retries Discovery, subject to run and call limits. A search error,
      budget exhaustion, or checker failure does not activate this path. Failed task outputs are not
      promoted to verified results. The checker false negative remains unresolved and can still block a
      useful result; this change has not yet been validated in a full live squad run.
    - **Update 2026-12-12:** in the rebuilt squad, Novous runs the planned searches itself and records each
      call's outcome: links, empty, an error, or Wikipedia fallback results it dropped. The automatic
      rephrasing retry is off, and a subtopic that found nothing gets one task in which the Web Researcher
      searches its own way. The micro checkers whose false negatives blocked useful results were retired
      (lesson 32). Not yet confirmed live.

23. **A rephrasing helper needs explicit inputs and cannot assume intent is preserved.**
    - **Seen in:** run `tr_73b12edc08f7479394d83ec9a8ba833c` retrieved five pages but failed on the
      strict search checker. A second search used a synonym, ran out of its individual search budget, and
      fell back to Wikipedia. The Lead stopped with two Discovery calls still available. Its final report
      implied no material was retrieved and did not distinguish the individual search budget from the
      overall run limits.
    - **Lesson:** isolate query generation from search and checking, keep the topic's key terms, record
      prior phrases, and do not treat a checker failure as evidence that no source exists.
    - **Status:** the `research-query-rephraser` micro worker uses the
      `research-query-rephrase` skill. It proposes one query for a supplied strategy; the command checks
      required inputs, duplicate phrases, and a model-selected anchor in the topic and query. Its first
      model test exposed a non-string argument and a query that replaced "AI agent" with "AI assistant";
      instructions and anchor checking were strengthened. It is now configured for automatic Discovery
      retries; it runs in temporary folders without a folder prompt. A local-model trial produced three distinct phrases retaining both "AI agent"
      and consulting intent; five skill cases and the focused micro-agent tests passed. The command does
      not enforce strategy semantics or guarantee that the selected anchor captures the full topic, and
      it does not search or verify sources. The strict search-checker false negative remains unresolved.
    - **Update 2026-12-12:** the rephraser was retired with the old Research Squad members
      (`library/squads/research-squad/_retired/micro/`). The Web Researcher's own retry replaces it
      (lesson 32).

24. **A rephrased query is not itself a search or a source.**
    - **Seen in:** a connected test using the local model generated `AI agent advisory services` and
      searched it successfully, returning five web results. The next query, `AI agent consulting for
      financial services automation`, returned an incomplete primary search with an exhausted budget
      and five Wikipedia fallback results. The test stopped the automatic no-sources retry path rather
      than misclassifying the search failure. The no-sources response was simulated for this test; it was
      not a full squad run and the returned pages were not assessed.
    - **Lesson:** record the actual search arguments and provenance, and distinguish a query proposal from
      the search and page-reading steps. The worker does not select alternative URLs or validate facts;
      Discovery selects and checks returned sources. Topic meaning and strategy fit remain model judgments.

25. **Blocked results can also make unsupported claims.**
    - **Seen in:** live run `tr_7608878cd5c6498391d8f62645278aa6` automatically generated and searched
      three retries: `AI agent advisory services`, `AI agent consulting for financial services automation`,
      and `AI agent consulting services for retail industry`. All four primary searches returned ten web
      results. Discovery nevertheless reported no usable sources; its first result claimed it had checked
      pages with `scrape_urls`, and the final answer repeated that claim. The run recorded four search
      calls and no page-reading calls, so those page-check claims are unsupported and the outcome does
      not establish that suitable sources do not exist.
    - **Lesson:** a completed search is not proof that its results were inspected. `BLOCKED` replies
      bypass the post-turn micro checkers, so the retry trigger currently trusts Discovery's
      no-usable-sources classification even when results were not read. A future fix should validate
      blocked replies and page-reading evidence, and prevent the final report from asserting checks that
      never happened. The run confirms retry handoff, not successful research or reliable source assessment.
    - **Status:** addressed offline 2026-12-12, not yet confirmed live. The rebuilt members have no BLOCKED
      ending, and a task counts only when its check tool accepted its lines. The report's COVERAGE is built in
      code from what was run and accepted, so a claim in the Lead's abstract can be checked against it
      (lesson 32).

26. **A planning squad must not search: keep each squad to its purpose.**
    - **Seen in:** Topic Explorer's first build (2026-12-10) had a source scout and a link checker that ran
      searches and read pages. Live run `tr_e9f57a1049fe4fd39bc39c7b2ce7caee` was stopped by the user after
      the scout failed five turns on the tool-call tester. That searching was the Research Squad's job,
      done twice.
    - **Lesson:** a squad that prepares work for another squad hands over a plan; it does not do the
      receiver's work. Give its members tools that check their own lines, not tools that do the next squad's
      job. Build what the receiver needs (exact calls, suggested URLs from a checked source list) in code
      from accepted tool results, so no model writes a call or a URL.
    - **Status:** addressed. Topic Explorer was rebuilt with three members: an interpreter (one Wikipedia
      definition lookup), a subtopic planner and a source planner. Each has only its own checking tool, and
      `tests/test_topic_explorer.py` fails if a member gets a search or page-reading tool. The live check of
      the source list found that most sites' own search pages are closed to bots by robots.txt, so most
      suggested URLs are fixed start pages (lesson 15). Live run `tr_222d694da567463081e1e376b174123a`
      produced a complete TOPIC PLAN with no search beyond the one Wikipedia lookup.

27. **When a tool has already decided, don't ask a model to decide again.**
    - **Seen in:** Topic Explorer live run `tr_e177ccff8a5e425d986209334153509a` (2026-12-10).
      `check_topic_breakdown` returned `ok: true`, but the model behind the `topic-plan-check` micro agent read
      "5 subtopics" as breaking the rule of at most 3 per reading, and failed the accepted breakdown.
    - **Lesson:** a model asked to confirm a result that code has already checked can still get it wrong. When
      the deciding facts are in a tool result, let Python decide, and keep the model for judgement calls.
    - **Status:** addressed 2026-12-10. Checker micro agents take a `pass_when` list of tool fields
      (`micro_agents/README_micro_agents.md`). When no `fail_when` rule fires and every `pass_when` field is
      set, Python passes the item without asking the model. `topic-plan-check` uses
      `pass_when: [check_topic_plan.found]`. Tests are in `test_micro_agents.py` and
      `tests/test_topic_explorer.py`. In run `tr_222d694da567463081e1e376b174123a`, every accepted turn passed
      this way.

28. **A Lead reads notes in a result as problems unless told otherwise.**
    - **Seen in:** run `tr_222d694da567463081e1e376b174123a`. build-topic-plan succeeded at T7. Its plan
      included the line "No PDF source chosen for: S1.1, ...", and the Lead saw the result shortened. The Lead
      took the note, and the cut-off search calls, as problems: it sent the source planner its task again to
      "consider including PDF sources", then rebuilt. That used 2 of its 10 cycles.
    - **Lesson:** a Lead's prompt must say what to do when the last step succeeds, not only when finishing is
      allowed. Word information meant for the next squad as a note, not as something missing. Tell the Lead
      that its view of a long result is shortened.
    - **Status:** addressed 2026-12-10 but not yet confirmed live; the confirming run was stopped.
      - The Lead's prompt now says: "When build-topic-plan succeeds, finish at once", and that its notes are
        information for the Research Squad, not problems to fix.
      - The step writes "Note for the Research Squad: no PDF source was chosen for ...".
      - `test_lead_finishes_as_soon_as_the_plan_is_built` checks both.

29. **Pace live checks of outside sources, and save each result as it comes.**
    - **Seen in:** the Topic Explorer source-list check (2026-12-10).
      - A time limit killed one check script, and its output was lost.
      - After about 120 searches the search engine began timing out. `site:` searches that failed then passed
        when run slowly, and no `filetype:pdf` search could be confirmed.
    - **Lesson:**
      - Write each result to a file as soon as it is known.
      - Run long checks in the background, without a time limit that can cut them off.
      - Space out searches.
      - Count a search that times out during a long check as unknown, not as a failure. Throttling can also
        briefly slow real runs from the same machine.
    - **Status:** addressed in the development check scripts. `filetype:pdf` remains unconfirmed and is noted
      in `tools/data/topic_sources.json` (`_checked`).

30. **Lines that each pass their checks can still make a weak plan.**
    - **Seen in:** run `tr_222d694da567463081e1e376b174123a`. Every line passed its check, but:
      - all 6 subtopics were filed under business, with the same three sources;
      - some phrases repeat the anchor's words, such as "AI agent consultation AI agent utilization";
      - 3 of the 9 suggested URLs were search pages that showed no results for such long phrases.
    - **Lesson:** rules that check each line alone do not check the plan as a whole. A spread across
      categories and plain phrases need rules over the whole plan.
    - **Status:** open. Proposed: require at least 2 categories across the subtopics, and reject a phrase
      that repeats the anchor's words. Not changed without the user's approval.

31. **A plan handed over in full still needs a member that can carry it out.**
    - **Seen in:** the first Research Squad runs with a TOPIC PLAN (2026-12-10): Manager runs
      `tr_a80e36587ad84a2ab184ca43f6cdbba1` and `tr_437a4477a6b344a5a493c7437c24158c`. The hand-off worked:
      - the plan was loaded from the picker's run and from the Manager's handoff;
      - the Lead split it by subtopic id;
      - discovery received the exact calls.

      The research still ended blocked:
      - The search tool returned relative `/go/v1/…` links that no reader can open.
      - Discovery (qwen2.5-coder:14b) usually ran 1 or 2 of its 6 to 8 calls, then reported no usable sources.
      - The automatic rephrasing retry swapped the plan for reworded topics.
      - The micro checkers failed most replies, for example "No non-empty scrape_urls page was recorded in
        this turn", or for quotes.
      - The plan's `site:` searches on sba.gov, investopedia.com and ftc.gov are mostly empty for such phrases
        (lesson 30).
    - **Lesson:**
      - Giving a small model the exact calls does not make it run them. Check in code what it ran.
      - A search result must be usable, not only present: check that links are absolute.
      - Automatic helpers that replace the task must defer to a plan the run was given.
    - **Status:** partly addressed 2026-12-10:
      - Search drops relative links and tries the next backend (`tests/test_research_search.py`).
      - "No usable sources" with untried plan calls fails the task with the calls not run, and the Lead resends
        them.
      - The rephrasing retry waits until the plan is searched.
      - The Lead is told not to finish while subtopics and discovery tasks remain.
    - **Still open:** discovery's low call count and the checkers' rejections. Options, not chosen without the
      user:
      - Novous runs each task's exact calls in code and discovery judges and reads the results;
      - a lower `topic_plan_calls`, so each task carries one subtopic;
      - a stronger model for discovery;
      - lesson 30's whole-plan rules, so plans choose sources that have content.
    - **Status 2026-12-12:** the user chose the first option, and it is built and tested offline, not yet
      confirmed live. Novous runs each subtopic's planned calls before the Web Researcher's turn, and members
      check their own lines with check tools instead of micro checkers (lesson 32).

32. **Give a small model one job per task, and let code do the mechanical steps.**
    - **Seen in:** the 24 discovery tasks of the first Research Squad runs with a TOPIC PLAN (2026-12-10 and
      2026-12-11; `RESEARCH_SQUAD_DISCOVERY_REDESIGN_PREP.md`, section 2). Discovery had nine jobs in one turn,
      among them running a list of exact calls, telling search outcomes apart, reading pages, judging
      relevance and writing checked lines. In 22 of the 24 tasks it wrote BLOCKED before calling any tool. The
      one task that started by searching ran all 9 of its calls. It did the judgement job, relevance, well.
    - **Lesson:**
      - When a small model fails a job that code can do, such as running a fixed list of calls, let code do
        it and give the model the results (lesson 27).
      - Split what is left into one job per member and per task: one subtopic, one kind of source.
      - Make a member's result fixed lines that a check tool can accept, and count the task only when the check
        accepted them, rather than asking a model whether the work is done.
      - Don't offer a way out such as a BLOCKED ending. The check's problems tell the member what to fix.
    - **Status:** addressed offline 2026-12-12. The Research Squad was rebuilt (application guide, "Research
      Squad"; `RESEARCH_SQUAD_REDESIGN_PLAN.md`). Novous runs each subtopic's planned calls; the Web Researcher,
      PDF Reader and Evidence Summarizer each check their own lines with a check tool; the Lead writes only an
      abstract of what failed; and a Report Writer micro agent writes the report from accepted notes. Tests:
      `tests/test_research_flow.py` and `tests/test_research_pipeline.py`.
    - **Live, 2026-12-13 (phase 5, runs 1 to 4):** the planned calls ran every time, and no member wrote
      BLOCKED. The members' failures moved to their own lines and checks (lesson 33). In run 4 the PDF Reader's
      and the Summarizer's lines were accepted, but the Web Researcher failed most of its tasks.
33. **Check the evidence strictly and the layout loosely, and repeat the problems in every correction.**
    - **Seen in:** Research Squad live runs 3 and 4 (2026-12-13; `RESEARCH_SQUAD_REDESIGN_PLAN.md`, Phase 5).
      The members had read real pages and PDFs, but the checks refused their lines for layout alone:
      - a quote copied correctly from a PDF that reads "AI- enabled";
      - a header written over two lines;
      - `PAGE <url>` without `W1`, and `DOC <url>` without `D1`;
      - a literal `\n` in a quote.
      mistral-nemo also lost sight of a check's problems after one more tool call. With one correction a turn,
      its turns ended after 6 of their 20 rounds.
    - **Lesson:**
      - A check tool should be strict about what proves the work: the link was read, the quote is in what was
        read, the page number is right.
      - It should repair what code can repair: number a line, join a split header, read `\n` as a space.
      - A correction should repeat the check's problems, and a member with rounds left should get more than one.
      - A tool argument a small model often leaves out should have a useful default. `find_in_page` with no terms
        now gives the start of the page, where it used to give an error, 16 times in one round.
    - **Status:** addressed 2026-12-13 (`tools/research_checks.py`, `Agent.MAX_CHECK_CORRECTIONS`,
      `find_in_page`), with tests. Live run 5 checks it.
34. **Skipping a failing member is not enough; stop it.**
    - **Seen in:** Research Squad live run 4 (2026-12-13). The skip rule moved each failure on to the next
      subtopic, so the squad sent the failing Web Researcher to every subtopic. After 34 minutes it had 3 weak
      notes.
    - **Lesson:** a rule that moves past one failure also needs a limit on repeated failures. Otherwise a
      member that cannot do its job is tried on everything, until the time runs out.
    - **Status:** addressed 2026-12-13. A member that fails 2 tasks in a row gets no more tasks in the run (the
      user's rule).
35. **A model without tool support needs its calls and results in plain messages.**
    - **Seen in:** `gemma3:12b`, the user's choice for the Web Researcher (2026-12-13). Ollama refuses a request
      with tools for it ("does not support tools"), and its chat template drops `tool` messages, so a result sent
      that way never reaches the model.
    - **Lesson:** check a model's capabilities (`/api/show`) before giving it a tool-using job. Without `tools`,
      send no tool schemas, ask for calls as JSON text, and return results as user messages.
    - **Status:** addressed 2026-12-13 in `Agent._chat_with_tools` and `Agent.observe`; a smoke test against
      the real model passed.
36. **A standalone diagnostic cannot judge a check that reads the run context.**
    - **Seen in:** a 3× live Agent Diagnostics run of the Web Researcher (discovery-agent, `gemma3:12b`,
      2026-12-19). The model opened its pages first, called `check_web_results` 2–4 times a run and invented
      nothing, yet every run ended `rounds_exhausted`: the checker answered "you did not read <url>" for pages the
      agent had just read. `check_web_results` (and `check_pdf_results`, `check_evidence_notes`) read the task's
      tool results from the orchestration telemetry bus (`_run_results()` → `telemetry_bus.current_context()`),
      which the standalone diagnostics harness never sets, so the checker sees no evidence.
    - **Lesson:** a diagnostic that runs an agent outside the orchestration engine cannot exercise a tool that
      depends on the run context. Such a diagnostic gives these members a false negative on the check loop; test
      them in a real squad run, or give the harness the evidence first (populate a run context, or route these
      `@tool` checkers through the harness's evidence as micro-tool checks are). Generalises lesson 8.
    - **Status:** addressed 2026-12-19. `tools/research_checks.py` now offers `capture_evidence()` (a context
      manager + `TOOL_RESULT_HOOKS` hook) that feeds the harness's own collected tool results to the `@tool`
      checkers when no run context is set; `agent_diagnostics/logic_agent_diagnostics.py` wraps member and micro
      turns in it. A re-run (diagnostic `49815c6a`) then had `check_web_results` accept in all 3 runs. See
      [RESEARCH_SQUAD_LIVE_RUN_FINDINGS.md](RESEARCH_SQUAD_LIVE_RUN_FINDINGS.md) ("Testing discovery in isolation",
      2026-12-19) and
      [AGENT_DIAGNOSTICS_STABILITY_CONTROL_PLAN.md](AGENT_DIAGNOSTICS_STABILITY_CONTROL_PLAN.md).
37. **Divide the Web Researcher's work: code opens the pages, the model only chooses.**
    - **Seen in:** Research Squad live runs 1–5 (2026-12-13). The Web Researcher's one task was ~10–20 model calls
      (open each page → judge → hand-copy the exact url/title/quote → format with ids → cover every suggested URL →
      check → fix → re-check). On the slow local model the check loop ran out of rounds before the research was
      done. Decomposition built and live-validated 2026-12-19.
    - **Lesson:** split the task along the code/model line (as Topic Explorer does, lessons 27 & 32), not into more
      model sub-agents. Novous now opens the suggested and found web pages in code (`logic_topic_plan.open_pages`),
      shows the member numbered pages with lettered passages, and the member writes one short `PICK <n> <letter>` /
      `SKIP <n> <why>` line per page. `check_web_results` builds every url, title and quote from the chosen passage,
      so the model copies nothing and the exact-string and coverage burdens disappear. ~15 model calls become ~2.
    - **Live validation (in-process, real `gemma3:12b`, real network, 2026-12-19):** `check_web_results` accepted
      the model's choices in a single ~6 s round, where the old design hit `rounds_exhausted`. Two bugs the
      fake-site integration test could not surface showed up here and were fixed:
      1. the task brief was recorded *before* `open_pages` ran, so its `candidates` were empty and the check could
         not read them — the brief is now recorded *after* the pages are opened (it is still the member's latest
         brief, so `task_results` still scopes the task correctly);
      2. the model writes sloppy choice lines (`CHOICES [2] PICK b` — a repeated header word, the page number in
         brackets) — `research_checks._norm_choice_line` now normalises these, and a concrete `"PICK 1 a"` example
         in the prompt stopped the prefixing. A page chosen twice (one PICK, one SKIP) is still refused, by design.
    - **Lesson (method):** a run-context feature like this cannot be exercised by the standalone diagnostic (it does
      not run `open_pages`); validate it with an in-process run of the real engine + model, or a live Manager run.
    - **Status:** addressed 2026-12-19 (`orchestration/logic_orchestration.py` brief order; `logic_topic_plan.py`
      `open_pages` + CHOICES section; `tools/research_checks.py` normaliser + `check_web_choices`;
      `library/squads/research-squad/discovery-agent.yaml`), with tests (142 in the research + diagnostics suites)
      and a passing in-process live run.
38. **Why a run passes: cheap first-turn retries plus a code assembly step (Topic Explorer tr_999).**
    - **Seen in:** live run `tr_999bd1ef…` (2026-12-19), a Topic Explorer run — *"Create a TOPIC PLAN for 'how local
      AI agents will help business be more productive'"*, anchor "local AI agents". Status **success** in ~9m44s,
      `qwen2.5-coder:14b` for every member. The deliverable was a complete plan: 3 readings, 8 anchored subtopics,
      terms, exclude, never-use and suggested URLs per subtopic.
    - **What happened:** every member **failed its first attempt** with a first-turn `no_tool_call` (it replied
      without calling its required tool) — topic-interpreter ×1, subtopic-planner ×2, source-planner ×1 — and each
      **succeeded on the retry** the Lead re-sent. No member hit `rounds_exhausted`; there were no `unknown_tool`,
      `bad_arguments` or `tool_error` failures. The code step `build-topic-plan` then assembled the plan
      deterministically.
    - **Why it passed (the lesson, as a contrast with the discovery-agent failures of lessons 33 & 37):** Topic
      Explorer searches nothing and has **no per-line check loop**, so a first-turn slip costs **one cheap retry**,
      not a round of a slow strict-check loop; and the deliverable is **assembled in code** (`build-topic-plan`), so
      once each member's single judgment lands, success does not depend on the model formatting a long result. The
      very same first-turn `no_tool_call` slip that is survivable here is the kind of thing that exhausted the
      discovery agent's rounds — the fix there was to make the work equally cheap and code-assembled (lesson 37).
    - **Status:** observation (2026-12-19); validates the require-tool-call retry (lesson 33's "more than one
      correction") and the code-assembly pattern (lessons 27, 32, 37). No change needed.
