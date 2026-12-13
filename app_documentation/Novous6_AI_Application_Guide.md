# Novous6 AI application guide

## Purpose

Novous6 is a local-first workspace for building and running AI agent squads. A FastAPI server provides
the application API and serves a browser interface. Ollama supplies local model inference; squads,
skills, tools, knowledge retrieval, and scratchpad memory support agent work.

The codebase was developed as Novous5-v1 and retains some legacy folder names and historical references.
The current product name is Novous6.

## Run and use the application

From the repository root:

```powershell
python -m pip install -r requirements.txt
python server.py
```

Open `http://127.0.0.1:8000`. `PROJECT_MANAGER_HOST` and `PROJECT_MANAGER_PORT` configure the bind host
and port. Start Ollama and make sure the selected models are installed before starting an agent run;
the browser UI and non-inference features work without running a squad.

Use the **Orchestrator Manager** page to define a graph that coordinates squads. Use **Squad Developer**
to create Leads, squads, and their prompts. The **Support** menu opens Runs, Tools, Inventory, Knowledge,
File Manager, and MCP Servers. Run Inspector (`/run-inspector`) shows a run's timeline, context,
scratchpad, artifacts, routing, and final answer. Squad Python runs use the isolated code execution
component.

## Research Squad status

Novous6 currently includes a partial Research Squad at `library/squads/research-squad/`. It contains a
Research Lead and five sub-agents: Discovery, Extraction, Document Processing, Analysis, and Verification.
The main route is:

```text
START -> Discovery -> Extraction -> Document Processing -> Analysis -> Verification -> FINISH
```

The Lead may skip Document Processing when it is not needed, send Discovery again right after itself, or
route Verification back to Discovery for further research. Failed tasks leave the pipeline at the preceding
successful node. The Lead decides whether to retry, within the per-agent call limit and the run limits (20
cycles, 60 minutes). Discovery allows eight calls of 10 minutes each.

When the run has a TOPIC PLAN from Topic Explorer, Discovery searches it: the Lead names subtopic ids in each
Discovery task (see "From plan to research" under Topic Explorer). After Discovery explicitly reports no usable
sources from a recorded completed search, Novous automatically
asks the query-rephrasing micro worker for up to three distinct retry queries (synonyms, use case, industry)
and gives each exact phrase to Discovery. It verifies the recorded search used that phrase. This requires
Discovery to return the specified blocked marker; model compliance is not guaranteed. Search errors,
exhausted budgets, checker failures, and other blocked reasons do not trigger this automatic retry.
Worker failure stops the retry and is reported. The worker uses temporary folders, without folder prompts.
With a topic plan, this retry waits until every planned call has run. A "no usable sources" reply that left
some of the task's planned calls untried fails, with those calls listed. Without a plan, the no-usable-sources
assessment is model-reported, not validated against page reads: a live
run claimed pages had been checked despite recording no `scrape_urls` calls. Blocked replies bypass the
post-turn micro checkers, and the final report can repeat that unsupported claim.
Discovery and Extraction must call tools. Squad-specific strict micro checkers check for search results,
retrieved page text, and unsupported links; Analysis and Verification also receive evidence checks. The
checks run after the agent turn, not after each individual tool call.

Its assignments reuse Novous's `internet_Search_URL_finder`, `factual_lookup` (Discovery, for a plan's
`lookup:` sources), `scrape_urls`, `run_python_code`, `read_artifact` (Analysis, and Extraction for a joined
Discovery input), and `write_squad_scratchpad` tools. The squad is registered and a live run can reach
each member, as recorded in Run Inspector.
Search results include `primary_search` diagnostics and `result_source` (`web`, `wikipedia`, or `none`):
an empty search, an error, and an incomplete search are not equivalent. Wikipedia fallback results still
need relevance, access, and evidence checks.
The rephraser proposes search terms for many topics but does not choose URLs, prove semantic equivalence,
or verify sources. Discovery selects and reads candidate URLs returned by the search tools.

The build is partial. The following are not available or were not proven in the test:

- the proposed reusable `research_planning`, `internet_search`, `source_evaluation`, `web_extraction`,
  `document_processing`, `evidence_analysis`, and `research_verification` skills;
- browser navigation and JavaScript-rendered interaction;
- dedicated PDF/DOCX download, extraction, OCR, table extraction, and page-preserving document tools;
- comprehensive citation verification and extraction-quality tools;
- general evidence-directed routing and parallel execution for research tasks.

The first live test produced artifacts and completed Discovery through Analysis, but Verification failed
and the run ended `incomplete`. It therefore demonstrates registration and handoffs, not a verified
evidence-based research report. Two later live runs stopped at Discovery; one retrieved pages but was
rejected by micro checkers. The search diagnostics and revised retry prompts have focused automated tests
but have not yet been validated in a full live run. A URL appearing in a tool result does not prove accessibility or
support for a claim; bounded evidence checks and model judgments do not guarantee that the Lead's final
report is factual. Treat unresolved claims as unverified and inspect the run's actual evidence.

## Topic Explorer

Topic Explorer (`library/squads/topic-explorer/`) prepares research before the Research Squad runs. It plans
and never searches: given a topic, it works out every reading the topic could have, breaks each reading into
subtopics with a category and a search phrase, and chooses where each subtopic should be searched. Its result
is a TOPIC PLAN built in code, with the exact search calls and suggested URLs for the Research Squad, which
receives it (see "From plan to research" below).

```text
START -> Topic Interpreter -> Subtopic Planner -> Source Planner -> Build topic plan -> FINISH
```

- **Topic Interpreter** makes one `factual_lookup` on Wikipedia to understand the core term, then writes the
  corrected topic, its core term (ANCHOR), every reading (at most 3), other names (TERMS) and meanings to leave
  out (EXCLUDE). `check_topic_readings` checks them in code.
- **Subtopic Planner** adds subtopics (at most 3 per reading, 8 in all), each with a category from the source
  list and a search phrase. `check_topic_breakdown` checks them: known categories, 3 to 7 words per phrase, the
  ANCHOR (or a TERMS entry) in every phrase, no repeats. It numbers the subtopics (S1.1, ...) and gives each
  one its category's first five sources as candidates.
- **Source Planner** chooses 1 to 3 sources per subtopic, such as `S1.1: site:who.int, lookup:pmc`.
  `choose_topic_sources` refuses any id that is not on the list.
- **Build topic plan** (`novous_steps/steps/build_topic_plan.py`) writes the plan from the accepted tool results
  only. It is the only step before FINISH. A subtopic with no sources fails the step, which names the task to
  send the Source Planner.

The `topic-plan-check` micro agent fails a turn unless that turn's topic tool accepted the agent's lines. It also
fails an Interpreter turn that made more than one lookup, or a lookup that was not on Wikipedia. It decides in
Python: its `pass_when` rule passes a turn the topic tool accepted without asking the model, which had wrongly
failed accepted turns. No member has a search or page-reading tool.

**The TOPIC PLAN.** The head stays under 2,800 characters, so it survives the Manager's 3,000-character handoff.
It holds the readings, key terms, exclusions, and each subtopic with its category, phrase and chosen sources
(marked PDF when they offer free PDFs). It also holds the first suggested URL of each subtopic.
`--- Full detail ---` holds:
- every exact call, for example `internet_Search_URL_finder(search_term="<phrase> site:who.int", ...)`, plus a
  `filetype:pdf` search for sites that offer PDFs (not yet confirmed live: the search engine timed out on
  every try);
- all suggested URLs;
- what each source is.

**Suggested URLs** are built in code from the list, so no model writes a URL:
- each chosen source's own search page, filled in with the subtopic's phrase;
- then its fixed start pages;
- the Wikipedia article the Interpreter's lookup returned.

Each subtopic gets at most 3, 20 in all, handed out in turns so every subtopic gets one first. Topic Explorer
does not open them; the Research Squad reads them with `scrape_urls`.

**The source list** is `tools/data/topic_sources.json`, and you can edit it. Each category (19 of them) lists
its sources in order of preference. The sources are:
- the web tools' own search modes and `factual_lookup` databases;
- 46 sites, each searched as `<phrase> site:<domain>`.

A source may carry a `search_url` (with `{q}` for the phrase) and `start_urls`; these become the suggested URLs.
Novous checks every entry when it loads the file and reports a broken one. An unreadable file falls back to
built-in categories. The `_how` key explains each field.

On 2026-12-10, every site's URLs were read with Novous's own `scrape_urls`, which honours robots.txt. Sites
none of whose pages could be read were left out; the `_checked` key names them. Most sites close their own
search pages to bots, so few entries have a `search_url`: MedlinePlus, PubMed, NASA NTRS, ERIC, Investopedia
and PBS.

**Status.** Offline tests pass (`tests/test_topic_explorer.py`, 63 tests). Live run
`tr_222d694da567463081e1e376b174123a` (2026-12-10) finished complete: a TOPIC PLAN with 2 readings, 6 subtopics,
sources for each and 9 suggested URLs, with no search beyond the one Wikipedia lookup. Of those URLs, 6 gave
readable pages. Open points (see the Test Results lessons 28 to 30):
- the Lead rebuilt the plan once after it had succeeded; its prompt is fixed but not yet confirmed live;
- the plan put all 6 subtopics in one category with the same three sources;
- `filetype:pdf` searches are unconfirmed.

An earlier design, which searched, was stopped: searching is the Research Squad's job.

### From plan to research

The Research Squad searches a TOPIC PLAN (`orchestration/logic_topic_plan.py`, all code, no model). The plan is
read back from its text with `build_topic_plan.parse`, the inverse of `build`. Topic Explorer's tool results live
only in memory, so the archived text is the record. The run uses the first plan it finds, in this order:

1. the Manager's handoff, when Topic Explorer ran before the Research Squad;
2. `parameters.topic_plan_run`, which the **Topic plan** picker on the Orchestrator Manager page sends;
3. a Topic Explorer run id (`tr_…`) in the request;
4. a `TOPIC PLAN:` text pasted in the request.

A run id that is not a successful Topic Explorer run with a built plan is reported to the Lead and the
scratchpad. The run then goes on without a plan.

**Which member gets it.** A squad opts in with `topic_plan_calls` on one pipeline node. The Research Squad's
discovery-agent has `topic_plan_calls: 8`, which is how many exact calls one discovery task can run. It also
has `max_tool_rounds: 12` and `factual_lookup`, for `lookup:` sources.

**The Lead decides the split.** The Lead's state has a "Topic plan" section with:
- the plan's size (subtopics, calls, URLs) and how many discovery tasks it needs;
- one coverage line per subtopic, saying which calls already ran and in which task.

A plan that fits goes to discovery in one task. For a bigger plan, the Lead names subtopic ids in each task, for
example "Search S1.1 and S1.2 from the topic plan.", and discovery can run again right after itself. A task that
names none gets the whole plan when it fits, otherwise the next subtopics not yet searched that fit.

**What discovery gets.** A "Topic plan for this task" section with its subtopics' exact calls verbatim, their
suggested URLs, the key terms, the exclusions and the never-use domains. Calls already run are marked.
Coverage counts only searches that completed, in tasks that succeeded or that found no usable sources after a
completed search. A timed-out call, or a task a checker failed, is searched again.

**Run every call before giving up.** When discovery reports `BLOCKED: NO_USABLE_SOURCES` but never tried
some of its subtopics' calls, Novous does not accept it. The task fails with the list of calls not run, and the
Lead sends those subtopics again; the calls already run are marked. While the plan still has calls to run, the
automatic rephrasing retry waits. When the Lead's coverage shows unsearched subtopics and discovery has tasks
left, it is told not to finish.

**What comes after.** When discovery ran several tasks in a row, extraction gets all of their results joined,
up to 8,000 characters. The rest is in an artifact, which extraction reads with `read_artifact`. Once the plan
is searched, the automatic search retry rephrases the plan's topic, not the request. When the plan came from
the Manager's handoff, no member also gets the Manager's summary of it.

**Search links.** `internet_Search_URL_finder` drops relative redirect links, such as `/go/v1/…`, which some
engines behind ddgs's "auto" backend return. It then tries the next backend. Such links had made every result
of the first live run unreadable.

**Status.** Offline tests pass (`tests/test_topic_plan_input.py`). Two live Manager runs on 2026-12-10
confirmed the hand-off:
- the plan loaded from the picker's run and from the Manager's handoff;
- the Lead split it by subtopic id;
- discovery received the exact calls.

Both runs still ended blocked at Discovery. The small model ran few of its calls, and the micro checkers
rejected most replies (Test Results, lesson 31).

**The Manager.** Its graph is START → topic-explorer → research-squad → FINISH, plus START → research-squad.
When the request or the picker names a plan run:
- the Manager passes `topic_plan_run` to every squad run;
- the Manager's state says Topic Explorer is not needed, so it sends the Research Squad first.

The plans for the picker come from `GET /api/orchestration/topic-plans`.

## Software structure

Each top-level backend package is a component. The component's `interface_<component>.py` is its public
doorway: it defines routes (when needed) and the API other components may import. Data contracts belong
in `schemas_<component>.py`. Implementation classes and their module-level service objects belong in
`logic_<component>.py`; optional `logic_<topic>.py` modules split out a bounded concern. There is no
separate object-creation module in the current convention.

Components should import another component only through that component's interface. The full component
map, dependency/load-order rules, orchestration engine pattern, and historical refactor notes are in
[Novous_Software_Architecture.md](../Novous_Software_Architecture.md).

| Folder | Responsibility |
| --- | --- |
| `core_engine/` | Agent runtime, model integration, tool catalog, and core APIs |
| `orchestration/` | Squad execution, Manager, pipelines, and run telemetry |
| `orchestration_engine/` | Artifact, execution, and telemetry capabilities; context, scratchpad, and router skeletons |
| `squads/` | Squad definitions, folder operations, and Prompt Starter |
| `library/` | Agent, sub-agent, skill, and tool definitions |
| `frontend/` | Browser pages, styles, and JavaScript |
| `codebuilder/`, `code_sandbox/` | Isolated code execution and the Tool Workbench |
| `editor/`, `file_manager/` | Workspace services and read-only file viewing |
| `ragMemory/`, `scratchpadMemory/` | Knowledge retrieval and agent/run memory |
| `mcpServers/`, `modelProfiles/`, `skill_verifier/` | MCP connections, model settings, and skill testing |

## Tests and project documentation

In this checkout, automated tests and some documentation-generation scripts live outside the repository
under `E:\Novous5-misc`. Run tests from the application root:

```powershell
python -m pytest E:\Novous5-misc\tests
node --test "E:\Novous5-misc\tests\test_*.mjs"
```

The adjacent [Novous6 test results and lessons](Novous6_Test_Results_and_Lessons.md) records verified
test runs and durable findings. Generate the local, source-only code snapshot with
`python app_documentation/generate_code_snapshot.py`. Its output is excluded from Git; review it before
sharing. Once generated, it is available at
[Novous6 complete code snapshot](docs/NOVOUS6_COMPLETE_CODE_SNAPSHOT.md).
