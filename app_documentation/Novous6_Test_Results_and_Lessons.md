# Novous6 test results and lessons

This log preserves lessons from Novous5 development and records verified Novous6 test runs. Read it before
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

### 2026-12-09 — Novous6 architecture and engine checks
- Command: `python -m pytest E:\Novous5-misc\tests\test_architecture.py E:\Novous5-misc\tests\test_engine_architecture.py -q`
- Result: passed, 92 tests.
- Notes: `python about\about.py` synchronized the Novous6 heading and browser-tab titles.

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
