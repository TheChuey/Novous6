# Lessons learned: orchestration (Lead and Manager runs)

What real runs of Lead squads and the Manager taught. Each lesson gives what was seen, what it means, and its
status: **addressed** (with where) or **open** (with the proposed fix). App-wide lessons, and the index of
every lessons document, are in
[../app_documentation/Novous6_Test_Results_and_Lessons.md](../app_documentation/Novous6_Test_Results_and_Lessons.md).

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

### Literature Review test runs (2026-12-09)

The first real runs after the squad moved to five database finders, PDF reading and the checked graph
(lesson 3). One run per topic the user gave, on `qwen2.5-coder:14b` with the squad's limits raised to 14
cycles and a 60-minute run timeout (the backup path alone takes 8 Lead decisions).

| Run | Topic | Trace | Time | Ended | Route and what happened |
| :--- | :--- | :--- | :--- | :--- | :--- |
| A | ai agent for business consulting | `tr_2faf90…` | 10 min 46 s | error | worldbank_finder (6 off-topic reports) → source_finder (backup) → url_finder → page_reader (5 Wikipedia pages) → review_writer → build-references (18 references built; 3 in-text citations malformed) → review_writer (failed: claimed a notepad read it did not make) → review_writer (fixed all 3) → the Lead's "Build the references" refused 3 times as a repeat of T6 → stopped (lesson 7). |
| B | news on electronics technology | `tr_852485…` | 2 min 45 s | blocked | news_finder (8 AP/Reuters articles, half off-topic; task said "current events and technology") → source_finder, sent because the Lead judged news "not suitable for a literature review" (8 OpenAlex papers) → finished blocked from source_finder, saying "the task is to gather news". Its final answer said page_reader and review_writer "did not receive any citable notes"; neither ran. |
| C | hottest jobs for 2027 | `tr_68c530…` | 3 min 15 s | blocked | worldbank_finder (task said "development, jobs and labor markets, poverty, trade": 4 poverty and jobs reports from 2002–2017) → source_finder with the raw request "hottest jobs for 2027" (7 results, mostly matched on "2027": climate plans, a conflict study) → finished blocked from source_finder. Its final answer was accurate. url_finder and news_finder were never tried. |
| D | transitioning careers in late fortys | `tr_6ec7a7…` | 3 min 30 s | blocked | worldbank_finder with "career change in midlife workers", the example phrase in the Lead's prompt (no reports) → source_finder (8 on-topic papers on midlife career change) → url_finder (5 off-topic Wikipedia pages: *Dexter: Resurrection*, *Crazy, Stupid, Love*) → finished blocked, although its own assessment said the review would be written from source_finder's papers. Its final answer said those papers had no DOIs or URLs; 5 of 8 had DOIs. |

- **Time:** a Lead decision takes 10–15 s, a finder 4–95 s, the page reader about 45 s, a writer turn 70–156 s,
  Build references under a second and a blocked consolidation 8–70 s. The blocked runs ended in about 3
  minutes; run A, with one rework, took 11.
- **Context:** the largest prompt in any run was 4,674 tokens (source_finder, run C), 14% of the 32,768-token
  window; the Lead's largest was 4,154 (run A, cycle 9). Context size is not what limits this squad.
- **Shown:** the finders, the OpenAlex backup, page reading, Build references and the writer's rework all work
  on the real model. No run reached Check citations: one stopped on a code rule (lesson 7), three stopped as
  blocked before the writer (lessons 8–10).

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
   - *Addressed 2026-12-08:* the graph now ends review_writer → build-references → check-citations → FINISH,
     with rework arrows from both steps back to review_writer and no direct review_writer → FINISH arrow.
     Build references writes the REFERENCES list in code and briefs the writer with the sources it may cite.
     This came with the squad's move to five database finders (PubMed Central, World Bank reports, NASA
     NTRS, SEC EDGAR, AP/Reuters news) and PDF reading in `scrape_urls`.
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
   - *Addressed in the prompt 2026-12-08:* the Lead prompt now requires three to six words, never one, fixes
     spelling and adds the asked-about aspect, with examples ("cats" → "domestic cat behavior and health").
     A blocked final answer must state only what tasks produced.
   - *Still open:* a check in code that a blocked consolidation claims no results that no task produced.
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
7. **The no-repeat rule blocked the build → fix → build loop.** (Literature Review run A)
   - After the writer fixed its citations, the Lead sent build-references "Build the references" again, as
     its prompt says. The decision check refused it three times as a repeat of T6, and the run stopped with
     `lead_invalid_decisions` after the fix had succeeded. The 14B Lead did not reword the task although the
     refusal asked for a different one.
   - The rule rejects a delegation whose agent and task words match a task already done. A Novous step acts
     on the latest work, not on its task words, so the same words on a new draft are a new job. The squad's
     own test passed only because it used different words the second time ("Build the references again").
   - *Addressed 2026-12-09:* `LeadPattern.validate_decision` lets a Novous step (`novous_steps/`) take the
     same task again when an agent's work finished after the latest matching task
     (`LeadPattern.new_work_since`); with nothing new it is still refused. Test:
     `test_a_step_takes_the_same_task_again_only_on_new_work`. Documented in
     [LEAD_ORCHESTRATION.md](LEAD_ORCHESTRATION.md) (decision checks, rule 5).
8. **The Lead copies nearby text into the task instead of writing the search phrase.** (Literature Review
   runs A–D)
   - The finders search for what their task says. In three runs the Lead's task was the finder's own role
     description, with its field list in place of the topic:
     - "Finds World Bank economic and policy reports (development, labor markets, poverty, trade)" became
       the task "Find World Bank economic and policy reports on development, jobs and labor markets, poverty,
       trade" (run C);
     - the news finder's "on current events and technology" became run B's task, not "electronics technology";
     - run A's task said "business and consulting" and put "AI agent for business consulting" in the note,
       which members never see.
   - In run D the phrase was right, but it is the worked example in the Lead's prompt. In run C the backup got
     the raw request "hottest jobs for 2027", and OpenAlex matched on "2027" (climate plans for 2024–2027).
   - The prompt rule (three to six words, the same phrase in every task) was not followed once on its own.
   - *Open:* drop the field lists from the finders' descriptions; give the Lead a task template with the
     phrase in quotes (`Search for "<phrase>" and report every source the tool returned.`); have each finder
     use the quoted phrase in its task, else the squad objective.
9. **The graph leaves the Lead no way to the writer when a step returns nothing useful.** (Runs B, C, D)
   - From source_finder the only next step is url_finder, and from url_finder only page_reader. In run D
     source_finder found 8 on-topic papers, url_finder found off-topic Wikipedia pages, and the Lead finished
     blocked rather than have them read. In runs B and C it finished blocked straight after source_finder.
   - The writer does not need page notes to cite: Build references gives it every source from the tools' data.
   - *Open:* add arrows from the finders and url_finder to review_writer, so reading pages is optional, and
     say in the Lead prompt to finish blocked only when no finder returned a source on the topic.
10. **The Lead's own idea of a literature review overrides the routing.** (Runs A–D)
    - Run B: it called 8 AP and Reuters articles "not suitable for a literature review" because they are not
      peer-reviewed, although news_finder is the squad's route for news topics.
    - It chose worldbank_finder for three of the four topics (AI agents in consulting, jobs in 2027, midlife
      career change). World Bank reports are about developing economies, and none of its 10 results across
      those runs addressed the topic asked.
    - *Open:* in the Lead prompt, state that news articles, reports and filings are sources this squad
      reviews; narrow the World Bank line to development economics and named countries; send careers,
      workplaces, management and AI research to source_finder.
11. **Database finders drop the `Read:` line.** (Runs A, B, C)
    - The World Bank finder (runs A, C) and the news finder (run B) left out every `Read:` line that their
      output format asks for, and the news finder left out its key findings too. The Lead prompt sends
      page_reader straight after a finder only when it sees `Read:` lines, so that route never ran.
    - *Open:* in the Lead prompt, send page_reader after any finder that returned sources (page_reader reads
      the `Read:` links, else every URL); or take the read links from the tool data in code.
12. **The writer cites what is listed, not what the sources say.** (Run A)
    - It cited all 19 listed sources in one opening sentence. It credited a World Bank randomized study of
      business training in Nigeria with a point about transparent AI systems, and said Mistral AI tailors
      chatbots to healthcare and finance; no source said either.
    - Three citations were malformed (a missing opening quote, dropped quotes); Build references caught them
      and the writer fixed them.
    - One rework turn failed because the writer claimed a notepad read it never made; the tool-call tester
      caught it, and that turn cost 2 minutes 36 seconds.
    - *Open:* Check citations proves each reference exists, not that a claim matches its source. A check that
      every cited sentence draws on that source's text would close the gap.
- **Lesson 5 seen again:** two of the three blocked final answers described work that never happened. Run B
  said page_reader and review_writer had found no citable notes, but neither ran. Run D said the papers had
  no DOIs or URLs, but 5 of 8 had DOIs. The prompt rule alone does not stop it; the code check is still open.
