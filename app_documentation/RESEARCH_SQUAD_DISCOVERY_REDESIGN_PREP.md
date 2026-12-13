# Preparation: plan to update the Research Squad (discovery redesign)

> **Superseded 2026-12-12.** This was the groundwork. The approved and built design is
> `app_documentation/RESEARCH_SQUAD_REDESIGN_PLAN.md` (with the same text in the plans folder), and the
> application guide's "Research Squad" section describes the squad as it is now. Section 6's "proposed
> redesign" became that plan's design: Novous runs the plan's calls, and three members each do one job
> (Web Researcher, PDF Reader, Evidence Summarizer). The text below is kept as the record of why.

Saved 2026-12-11 from the conversation that built phase 2: the Research Squad takes Topic Explorer's TOPIC PLAN.
This file is input for writing the plan. It is **not** an approved plan, and nothing here has been built.
There are two identical copies:
- `C:\Users\43319\.claude\plans\research-squad-discovery-redesign-prep.md`, with the plans;
- `app_documentation/RESEARCH_SQUAD_DISCOVERY_REDESIGN_PREP.md`, in the repo.

If one changes, update the other.

## 1. Where things stand

**Phase 2 is built and tested, and the hand-off works live.**
- **Loading.** A Research Squad run loads a Topic Explorer plan in full from any of three places:
  - a run id in the request;
  - the Orchestrator Manager's Topic plan picker;
  - the Manager's handoff from topic-explorer to research-squad.
- **Splitting.** The Lead splits the plan by naming subtopic ids, for example "Search S1.1 and S1.2 from the topic plan".
- **Delivery.** Code gives discovery exactly those subtopics' search calls and suggested URLs.

**Research still does not happen.** All four live Research Squad runs ended blocked:
- every one of the 24 discovery tasks failed;
- nothing reached extraction, analysis or verification.

The failure is in **discovery-agent**: `qwen2.5-coder:14b`, in `library/squads/research-squad/discovery-agent.yaml`.

### What phase 2 added (for reference)
| Piece | File |
|---|---|
| Read a plan back from its text: `parse()` | `novous_steps/steps/build_topic_plan.py` |
| Load, split, coverage and Lead/member sections | `orchestration/logic_topic_plan.py` |
| Engine wiring: plan sections, skipped-call check, merged extraction input, retry deferral | `orchestration/logic_orchestration.py` |
| Manager: "Topic plan given" note, passes `topic_plan_run` on | `orchestration/logic_manager.py` |
| Opt-in node key `topic_plan_calls` (1–40) | `squads/logic_squad_folders.py`, `squads/schemas_squads.py`, `frontend/static/js/squads/pipeline_model.js` |
| Topic plan picker | `frontend/static/js/orchestrator_manager.js`, `GET /api/orchestration/topic-plans` |
| Squad config: discovery `max_calls 8`, `timeout_s 600`, `topic_plan_calls 8`; a discovery → discovery edge; 20 cycles and 60 minutes | `library/squads/research-squad/squad.json` |
| Manager graph replaced: START → topic-explorer → research-squad → FINISH, plus START → research-squad | `library/manager/manager.json`, `orchestrator-manager.md` |
| Search links must be absolute: relative `/go/v1/…` redirects are dropped | `tools/web_tools.py` |
| Tests | `tests/test_topic_plan_input.py` (23 tests), plus updates in `tests/test_research_evidence.py` and `tests/test_research_search.py` |

The docs are updated in two places:
- **`Novous6_AI_Application_Guide.md`:** the section "From plan to research".
- **`Novous6_Test_Results_and_Lessons.md`:** the entry for 2026-12-10 and lesson 31.

## 2. The evidence

**Plan used:** Topic Explorer run `tr_222d694da567463081e1e376b174123a`, "AI agent consultation business". It has 2 readings, 6 subtopics, 24 exact calls and 9 suggested URLs.

| Manager run | Research Squad runs |
|---|---|
| `tr_a80e36587ad84a2ab184ca43f6cdbba1` | `tr_a05fb6630acf40a2b493ef8b23b9e4d4` (2 discovery tasks)<br>`tr_ea19c8e5c66b4bffb896039e754e3a96` (6) |
| `tr_437a4477a6b344a5a493c7437c24158c` | `tr_40ebbf711e134a82a85c249328037cfd` (8)<br>`tr_dad849eb74774fbfb1ab3c5d914ca1fe` (8) |

The archives are in `orchestration_engine/telemetry/data/runs/<id>/`:
- **`events.jsonl`:** `TOOL_CALL_START`/`END` per task, and `AGENT_USAGE` with `tool_calls` and `rounds_exhausted`.
- **`requests.jsonl`:** each model round with its messages, stored as deltas.
- **`result.json`:** the ledger, with each task's error.

The checker results are in `scratchpadMemory/data/squad_scratchpad.json`.

### Totals across the 24 discovery tasks
- **The first reply was a finished BLOCKED answer, before any tool call, in 22 of 24 tasks.**
  - It usually said "After running the specified search calls…", which was not true.
  - Novous's reminder ("You replied without calling any of your tools…") then got **one** search out of it, and it went back to the answer it had already written.
- **19 of 20 plan tasks ran only 1–3 of the 6–8 calls they were given.**
- **It never hit its 12-round tool limit** (`rounds_exhausted: 0` every time): it stopped by choice.
- **It usually runs the first call in its list, even when that call is marked "[already run in T1; do not repeat]".** In `tr_40ebbf71`, T2, T4, T5 and T6 all re-ran `AI agent consultation business model site:sba.gov`. That is why the skipped-call check kept saying "7 of 8 not run".
- **36 searches and 10 page reads in total.** Not one source record was written.
- **The one plan task whose first reply was a tool call, `tr_dad849eb` T8, ran all 9 of its calls.** When it starts by searching, it can work through the list. When it starts by answering, it never recovers.

## 3. Discovery's 9 jobs, and which ones fail

These are counted from its current prompt. They all happen in one turn on a 14B model.

| # | Job | Kind | Failing in the live runs? |
|---|---|---|---|
| 1 | Run the searches: the Lead's phrase, or every exact call in the topic plan | carry out | **Yes: the root failure.** See section 2. |
| 2 | A fallback general search when all of a subtopic's calls come back empty | carry out | Never reached. |
| 3 | Read candidate pages with `scrape_urls`, including the plan's suggested URLs | carry out | **Yes, in 4 tasks:** `tr_40ebbf71` T7 and `tr_dad849eb` T2, T3 and T4 read nothing. |
| 4 | Tell search outcomes apart: empty, error, budget exhausted, Wikipedia fallback | diagnose | It looks like it, but the cause is the same as job 1. `SEARCH_UNAVAILABLE` was written in the first reply, before any search, in `tr_ea19c8e5` T5, `tr_40ebbf71` T2 and `tr_dad849eb` T4 and T5. |
| 5 | Mark each source's access: full text, abstract, partial, blocked or unknown | diagnose | Never reached. |
| 6 | Judge relevance and credibility; drop excluded meanings and never-use domains | **judge** | **No.** Its rejections look right, for example a Wikipedia "Greenland crisis" page returned for a `site:sba.gov` query. |
| 7 | Look for an open alternative when a source is paywalled or blocked | judge + carry out | Never reached. |
| 8 | Write a source record (9 fields) per source, grouped by subtopic, with the calls run and the gaps | report | Never reached: 0 records. |
| 9 | Choose the right BLOCKED ending and satisfy 3 checkers (exact quotes, a tool behind each fact) | report | **Yes, caused by job 1.** Misquotes and claims about calls it never ran appear in `tr_ea19c8e5` T4, `tr_40ebbf71` T1, T3 and T8, and `tr_dad849eb` T3. The checkers were catching the answer it wrote before searching. |

**Conclusion.**
- **What it fails** is the mechanical job of doing the calls before deciding the answer.
- **What it does well** is the one judgment job, job 6.

More prompt rules will not change this:
- the prompt already says to run every call;
- the code check already names the skipped calls;
- the model still runs one call.

This is lesson 27 again: when code can do the job, don't ask a model.

**A hypothesis, not tested:** the prompt offers `BLOCKED: …` as a legitimate ending, and the model takes it at once.

### Failures that are not discovery's fault
- **The search tool.** The same `site:sba.gov` query returned SBA pages once and a Wikipedia "Greenland crisis" page another time. When the main search returns nothing, the fallback backend ignores `site:`. The search budget also ran out once (`tr_ea19c8e5` T2).
- **The model checker `research-search-check`** made complaints unrelated to discovery's work in 5 tasks, for example "Give at least one quote…" and "No specific search results were provided in the Evidence".
- **The plan's sources are weak (lesson 30).** All 6 subtopics got the same three sites (sba.gov, investopedia.com, ftc.gov), and those `site:` searches mostly came back empty. A redesign will run these calls faithfully and still find little. `tr_dad849eb` T8 ran all 9 of its calls and found nothing usable for S2.2 and S2.3.
- **A gap in the skipped-call check.** `_plan_calls_check` in `logic_orchestration.py` only turns `BLOCKED: NO_USABLE_SOURCES` into a "did not run N of M" error. A `BLOCKED: SEARCH_UNAVAILABLE` ending gets past it, as in `tr_40ebbf71` T6 and `tr_dad849eb` T5.

## 4. The ideal output of discovery

The later steps need three things from discovery:
- **extraction** needs to know which pages to read;
- **analysis** needs to know which passages support what, tied to a source id;
- **verification** needs a way to check every claim against what the tools returned.

So the ideal output is a **checked source list grouped by subtopic, where every field comes from a tool result**. In this sketch the angle-bracket parts are placeholders:

```text
SOURCE LIST: AI agent consultation business (plan tr_222d…)
S1.1 "AI agent consultation business model"
  SRC1 <URL exactly as the search returned it>
       title: <title from the search result>
       type: government guidance | date: <from page, or unknown>
       access: open_full_text (scrape_urls read 2,400 characters)
       evidence: "<exact passage from the scraped text>"
       why: explains how small businesses use AI agents (reading R1)
  calls: 4 of 4 run; site:investopedia.com no results; filetype:pdf site:ftc.gov no results
S1.2 "AI agent consultation services advice"
  no usable source: 4 of 4 calls run, 2 pages read, both off-topic
GAPS: S1.2 (all planned calls run, nothing usable)
```

It needs three properties:
1. **Every URL, title and quote is in the evidence.** Code can check this exactly, with no model checker arguing about quotes.
2. **Coverage is explicit:** which calls ran, which came back empty, and which subtopics are gaps.
3. **A fixed line format,** so code can merge several discovery tasks and pass the result on to extraction.

## 5. Should Topic Explorer do this job instead?

**As a squad, no:**
- **It conflicts with the user's decision.** The user stopped Topic Explorer's first build because its agents searched, and Topic Explorer's rule is "plans, never searches" (see memory `topic-explorer-plans-only`). Discovery's job is evidence work: search results, page text and judging relevance.
- **Its output would balloon.** Page texts in the plan would hit the handoff limits again.

**As a method, yes.** Topic Explorer is the one squad in this app that has worked live, because its job is split like this:
1. **The model writes short lines,** for example `SUB 1.1: … | business | phrase`.
2. **A code tool checks the lines** and returns ok or a list of exact problems. The model fixes them and calls again until ok. The tools are in `tools/topic_sources.py`, for example `check_topic_breakdown` and `choose_topic_sources`.
3. **A code step builds the deliverable** from the accepted lines (`novous_steps/steps/build_topic_plan.py`), so no model writes a URL or a call.
4. **Its checker decides in Python** (`topic-plan-check` with `pass_when`), not by asking a model.

Discovery has none of this. The redesign copies the method.

## 6. The proposed redesign (not yet approved)

```text
Research Squad, with a topic plan:
  START → plan-search (Novous step, code) → discovery-agent (judges, writes SRC lines)
        → build-source-list (Novous step, code) → extraction → analysis / document-processing → verification
```

| Step | Who | Job |
|---|---|---|
| `plan-search` | code | Runs the plan's exact calls for the subtopics the Lead names, then reads the suggested URLs and the top results with `scrape_urls`. It runs all of them every time and records each result as evidence. Without a topic plan, it runs one general search of the request, so plain queries keep working. |
| discovery-agent | model | Gets those search results and page texts as its input. Writes `SRC` lines per subtopic, choosing from that evidence. Optionally runs one extra search for an open alternative (job 7). |
| `check_sources` | code tool | Checks that every URL, title and quote is in the plan-search evidence and that every subtopic id exists. Returns ok or a list of problems; the model fixes them and calls again. |
| `build-source-list` | code | Builds the SOURCE LIST: sources, access status from the page reads, coverage per subtopic, gaps, and the BLOCKED status. |

**Discovery goes from 9 jobs to 2:**
1. judge which of the pages found are relevant and credible for each subtopic (job 6);
2. write short `SRC` lines and fix them until `check_sources` accepts them (a simpler job 8).

**The rest moves to code:**
- jobs 1–5: searching, page reading, outcome diagnosis and access marks;
- job 9: the source list and the BLOCKED status.

**The checkers change.** "Did you search this turn?" becomes "is every source you cite in the plan-search evidence?", which code can check exactly. Discovery's model checker `research-search-check` and the tool-call tester can probably go or shrink.

**Cost and risk:**
- **About as much work as phase 2.** It touches a new step in `novous_steps/`, discovery's prompt, the micro checkers, the pipeline, the Lead prompt and the tests.
- **It will not fix weak plans.** Better plans need lesson 30's whole-plan rules, which still need the user's approval.

### Other options, and why they are weaker
| Option | Why it falls short |
|---|---|
| More prompt rules for discovery | Already tried: the run-every-call rule, the tool reminder and the code check naming the skipped calls. It still runs one call. |
| A lower `topic_plan_calls` (for example 2–3 per task) | Still relies on the model to run its calls, and its first reply is BLOCKED whatever the list length. It also means many more Lead cycles. |
| A stronger model for discovery | It might work, but it is slower and may not be available locally. It also doesn't use the method that already works. |
| Lesson 30's whole-plan rules in Topic Explorer | **Complements the redesign; it doesn't replace it.** Better sources help only once the calls actually get run. |

## 7. Constraints the plan must respect

- **Topic Explorer never searches or reads pages,** apart from its interpreter's one Wikipedia lookup. Searching belongs to the Research Squad. Anything the Research Squad needs is built in code, and the source list `tools/data/topic_sources.json` stays editable.
- **The Lead decides how to split a plan** over tasks by naming subtopic ids. By default, one task carries the whole plan when it fits the budget.
- **The plan arrives by run id, by the picker and by the Manager chain,** and research is run from the Orchestrator Manager.
- **Plain research requests without a topic plan must keep working.**
- **Keep the plan text format and `parse()` in step:** `tests/test_topic_plan_input.py` checks the round trip.
- **`server.py` runs with reload,** so editing `.py` files kills running live runs.
- **Nothing is committed yet.** Commit only when the user asks.

## 8. Questions the plan has to answer

1. **Where plan-search runs.** Is it a Novous step node the Lead delegates to before discovery, as `build-topic-plan` is in Topic Explorer, or does the engine run it automatically when a discovery task names subtopics? Check how the Lead pattern runs Novous step nodes and passes them task text.
2. **What plan-search reads.** All suggested URLs plus how many top results per call? There is a page budget and a size cap per page, and discovery's input has to fit its 32k context.
3. **Where the evidence lives.** `TOOL_EVIDENCE` is in memory only. Plan-search's results need to be stored, for example as an artifact, so `check_sources`, the checkers and a later read can use them.
4. **Does discovery keep any search tool?** Perhaps one optional search for open alternatives (job 7), or none.
5. **What happens to the current checkers:**
   - `research-tool-check` and `research-search-check`;
   - `tool-call-tester`;
   - the `research-query-rephraser` search retry;
   - `_plan_calls_check`, which moves to code because code runs the calls.
6. **The extraction hand-on.** Does extraction take the built SOURCE LIST, replacing today's merged discovery input?
7. **The search tool's fallback.** Should a `site:` call whose main search finds nothing return "no results" instead of unrelated Wikipedia pages?
8. **Order of work.** The redesign first, then lesson 30's plan rules, or both together?

## 9. What a working result looks like (for the plan's verification)

- **Unit tests:**
  - plan-search runs every picked call and records each outcome;
  - `check_sources` rejects a URL, title or quote that is not in the evidence;
  - `build-source-list` output parses and shows coverage and gaps;
  - squads without a topic plan behave as before.
- **A live Manager run with plan `tr_222d…`:**
  - all 24 calls are run by code;
  - discovery's `SRC` lines are accepted by `check_sources`;
  - extraction receives a SOURCE LIST;
  - the squad gets past discovery to analysis and verification.
  - Subtopics with weak sources show up as gaps, not as a blocked run.

## 10. Conversation record (2026-12-10 to 2026-12-11)

1. **"Modify our research squad to work with the output of topic explorer"** (run `tr_222d…`, first subagent takes the data).
   - The user's decisions: the Lead decides the split; the input comes by run id, the Manager chain, the UI picker and the Orchestrator Manager; the Manager graph is replaced.
   - Planned, approved and built as phase 2, with tests passing.
2. **"Update app_documentation and test results and lessons learned."** Done, including lesson 31: "A plan handed over in full still needs a member that can carry it out".
3. **"Did the research agent update work or not?"**
   - Partly. The plan reaches the agents and the Lead splits it.
   - Discovery runs 1–2 of 6–8 calls, the checkers reject most replies, and nothing reaches extraction.
4. **"Does discovery need a redesign?"** Yes, narrowly: keep the agent, and move the job it keeps failing (running the calls) into a code step.
5. **"The ideal output of the discovery agent? Does Topic Explorer do that job better?"**
   - The ideal output is a checked SOURCE LIST grouped by subtopic (section 4).
   - Topic Explorer should not take the job, but discovery should copy its method (section 5).
6. **"How many jobs does the discovery agent have?"** Nine, of which only job 6 (and part of 7) needs judgment (section 3).
7. **"Of all the errors of the agent, what job is it failing?"**
   - Job 1. In 22 of 24 tasks it wrote BLOCKED before any search.
   - Jobs 3, 4 and 9 fail as a result.
   - Job 6, judgment, is not the problem (sections 2–3).
8. **Next:** the user asked to save this conversation as preparation for the plan. The redesign plan itself still needs to be written and approved.
