# Lessons learned: orchestration (Lead and Manager runs)

What real runs of Lead squads and the Manager taught. Each lesson gives what was seen, what it means, and its
status: **addressed** (with where) or **open** (with the proposed fix). App-wide lessons, and the index of
every lessons document, are in [../app_documentation/LESSONS_LEARNED.md](../app_documentation/LESSONS_LEARNED.md).

Add a lesson after any real run that surprised you: give the run (date, request, trace id), the evidence from
its scratchpad, the lesson, and the status. If it holds beyond orchestration, add it to the app-wide document
too.

## How to read a run

1. Open the run's squad scratchpad in the **Context window** view. For a Manager run, its timeline reads
   `C1 manager → T1 <squad> → …`.
2. For each squad task, use **Open squad run** to see that squad's own Lead run.
3. In a Lead run:
   - the **decisions** show why the Lead chose each step or stopped;
   - the **result** entries show what each member returned, and what Novous discarded and why (for
     example, an invented `RESULT:` line);
   - the **notes** show what the user answered in windows (project folder, page type, content folder).
4. The result payload (`GET /api/orchestration/runs/{trace}`) has the ledger, the outcome and `last_work`.

## The runs

### Run 1: one squad (2026-12-08)

- **Request:** "Write a very short literature review (about 3 sources) on how sleep affects memory
  consolidation."
- **Run:** trace `tr_568360…`, graph START → Literature Review → FINISH, about 8 minutes.
- **What happened:**
  - The Manager delegated twice. Both times Literature Review ended `incomplete`: its Lead said the
    citation check had not been performed.
  - The Manager's second task named the missing check, and then it finished as blocked with an accurate
    final answer.
- **Shown:** the Manager mechanics work on the real model: delegation, child runs, status mapping, retries
  and consolidation. The squad's own problem was the first sign of lesson 3.

### Run 2: two squads (2026-12-08)

- **Request:** "Research cats and build a website about them."
- **Run:** trace `tr_d2c537…`, graph START → Literature Review → Webpage Developer → FINISH, about 14
  minutes. It ended **blocked**:

| Step | What happened |
| :--- | :--- |
| T1 Literature Review | Failed. The Lead searched for just "cats", got off-topic pages (the musical, *Gunsmith Cats*) and stopped before a review was written. Its final answer then described a review "with 8 references" that never existed. |
| T2 Literature Review | Succeeded, but unchecked: the Lead finished right after the writer, and the citation check never ran. |
| T3, T4 Webpage Developer | Failed twice. The review existed only as text inside the run, so the user chose "No content" in the content window. The design architect read the tool's "The user chose no folder" note as a blocker and replied with a made-up `RESULT: BLOCKED` line (discarded by Novous) instead of running `analyze_content` with starter content. |
| Finish | Blocked. The final answer said the review was still blocked, although T2 had succeeded. |

## Lessons

1. **Squads must be wired by data, not only by text.** (Run 2)
   - A squad's answer is its Lead's summary, not its deliverable, and members that read content take it
     from a folder the user picks.
   - The Manager passed only the summary, as text, so the review never reached Webpage Developer.
   - *Addressed 2026-12-08:* the handoff. Lead runs return `last_work`; the Manager writes it to a handoff
     folder; the next squad's content window opens pre-filled with it. See
     [MANAGER_ORCHESTRATION.md](MANAGER_ORCHESTRATION.md#handoff).
2. **A tool note's tone steers a 14B model.** (Run 2)
   - "The user chose no folder" made the design architect stop, although its prompt says no folder is fine
     and means starter content.
   - *Open:* reword the note in `SkillsHost.choose_assets_folder` (logic_orchestration.py) to say this is
     fine and to run the skill commands now.
3. **Literature Review has lost its `check-citations` step.** (Runs 1 and 2)
   - Its Lead's prompt says to run the step after review_writer, but the step is not in the squad's graph
     (`library/squads/literature-review/squad.json`). The Lead cannot choose it, so the squad either stops
     (Run 1) or finishes "complete" unchecked (Run 2).
   - *Open:* in Squad Developer, add it back: review_writer → check-citations → FINISH, with a rework arrow
     back to review_writer, and no direct review_writer → FINISH arrow.
4. **The Manager retries blindly and misreads superseded failures.** (Run 2)
   - It re-ran Webpage Developer with nearly the same task, which could not supply the missing folder, so
     the user answered the same windows twice.
   - Its final answer took T1's failure for the current state.
   - *Open:*
     - a protocol rule: retry a squad only with a change; finish blocked when only the user can supply what
       is missing;
     - labelling failures that a later success superseded in the consolidation's Results.
5. **Squad prompt quality: Literature Review.** (Run 2)
   - The Lead searched for one word although its prompt asks for 3–6 words.
   - When it stopped as blocked, its final answer described work that was never done.
   - *Open,* for Squad Developer: tighten the Lead prompt. Consider a check that a blocked consolidation
     claims no results that no task produced.
6. **Squad metrics counted every run that wasn't an error as a success.** (Runs 1 and 2)
   - After the runs, `orchestration/data/orchestration_squad_metrics.json` showed every squad as `healthy`:
     - Literature Review: 4 of 4 runs "successful", though 3 of them ended `incomplete`;
     - Webpage Developer: 3 of 3 "successful", though all 3 ended `incomplete` (Run 2's T3 and T4, and a
       standalone run on 2026-12-06).
   - Cause: a squad run ends as `success`, `incomplete`, `cancelled` or `error`, and
     `SquadRegistry.record_squad_run` was passed `status != "error"`. A Lead that stops as blocked or at a
     limit ends `incomplete`, so it was counted as a success. The code squad had the opposite flaw: a user's
     Stop counted as a failure.
   - The health badge on the Orchestrator Manager page comes from these counts, so it said `healthy` for two
     squads that had not delivered.
   - *Addressed 2026-12-08:* `record_squad_run(squad_id, status, duration_ms)` counts `successful_runs`
     (`success`), `failed_runs` (`error`), `cancelled_runs` (`cancelled`) and `incomplete_runs` (every other
     status, such as `incomplete` or `nothing_found`). Health is the share of runs, not counting cancelled
     ones, that did not succeed: `failing` above 30%, `degraded` above 10%. See
     [README_orchestration.md](README_orchestration.md).
   - Counts saved before the fix still include those `incomplete` runs as successes. New runs are counted
     correctly.
