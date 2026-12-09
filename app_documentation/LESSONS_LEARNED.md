# Lessons learned: Novous5

What building and really running Novous5 has taught: lessons that hold across the app, plus an index of the
lessons documents kept by each component. Read it before changing how agents, squads or the Manager work,
and add to it after any real run that surprised you.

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
| [../orchestration/LESSONS_orchestration.md](../orchestration/LESSONS_orchestration.md) | Lead and Manager runs: the first Manager runs (2026-12-08), the handoff, squad metrics, and the open fixes |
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
     claim work no task did.
3. **"Complete" must be earned in the graph, not claimed.**
   - **Seen in:** Literature Review finished "complete" with no citation check, because the check step was
     missing from its graph (orchestration lesson 3).
   - **Lesson:** a squad whose result must be checked needs the check as a Novous step on the only path to
     FINISH. Prompt instructions alone are skipped.
   - **Status:** open (add `check-citations` back to Literature Review).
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
   - **Status:** open (an idea for Squad Developer's readiness check).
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
    - Drive E: does not record file ownership, so git needs
      `git config --global --add safe.directory E:/Novous5`.
    - Files mix CRLF and LF line endings: keep each file's own when editing. Git stores LF
      (`core.autocrlf=true`).
    - Only the files `.gitignore` allows are on GitHub. `app_documentation/` keeps only its README and the
      lessons documents in git; the generated snapshots stay local.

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
