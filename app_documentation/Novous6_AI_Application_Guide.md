# Novous7 AI application guide

## Purpose

Novous7 is a local-first workspace for building and running AI agent squads. A FastAPI server provides
the application API and serves a browser interface. Ollama supplies local model inference; squads,
skills, tools, knowledge retrieval, and scratchpad memory support agent work.

The codebase was developed as Novous5-v1 and retains some legacy folder names and historical references.
The current product name is Novous7.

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
to create Leads, squads, and their prompts. Its toolbar adds members to a squad: **+ Sub-agent**, a
**+ Part** menu (the one-job Novous7 agents in `library/agents/`), a **+ Novous step** menu (the
deterministic stages Novous runs itself), and a **+ Micro agent** menu. **Diagnose & test** opens Agent
Diagnostics for the selected member (see below).

On the canvas each member is drawn as a symbol of its kind, so the pipeline reads at a glance: a **part**
is a hexagon, a **Novous step** a parallelogram, a sub-agent a rounded box and the Lead a pill (START and
FINISH are the rounded end caps), each part and step carrying a small line icon for the part's job or the
step's role. Handoff **arrows are labelled with the data (contract) that flows** along them and turn red
when a producer's output does not satisfy the next part's input; rework/retry edges stay dashed. A
**legend** under the canvas names the shapes and edge types. Selecting a part shows its input→output
contract and a **View Python code** button in the inspector (its `agent.yaml`, `prepare.py`, `assemble.py`
and `check.py`, read-only); Novous steps keep their own **View Python code** button.

The **Support** menu opens Runs, Tools, Inventory,
Knowledge, File Manager, and MCP Servers. The **Inventory** tab lists everything a squad can be built
from — tools, agents, sub-agents, **parts**, micro agents, **Novous steps** and skills — each searchable,
with **Diagnose & test** and **View Python code** buttons on parts, and a **View Python code** button on
steps and micro tools. Run Inspector
(`/run-inspector`) shows a run's timeline, context, scratchpad, artifacts, routing, and final answer.
Squad Python runs use the isolated code execution component.

## Agent Diagnostics & Stability Control

Open `/agent-diagnostics` on the running Novous server. The page has two sub-tabs:

- **Parts** — the Novous7 one-job agents in `library/agents/`. This is the default view.
- **Simulated testing** — the tool for one subagent or micro agent on a user-supplied assignment.

From Squad Developer, **Diagnose & test** opens this page for the selected member and routes by kind: a
**part** opens the Parts tab with that part selected; a **sub-agent** opens the Simulated testing form
ready to test it; a **micro agent**'s own **Diagnose** opens Simulated testing. With nothing selected the
button still opens the page on the Parts list. Testing never saves the squad.

### Parts tab

The Parts tab lists every part, grouped by its job (find & read, judge, write queries, write prose, build),
and shows each part's input→output contract, model, reliability bar and recorded cases. Pick a part, then:

- **Replay recorded** runs its saved cases using each case's known-good model reply — deterministic, one
  run per case, so it shows how the part behaves when the model answers as expected (code prepares the
  options, the model makes one constrained choice, code checks and assembles the result).
- **Run against model** calls the live local model `reliability_bar.repeats` times per case, to measure how
  reliably this model produces the one fixed line the part needs.
- **Try it** runs the part once on your own input.

Each case expands to show what was sent to the model (system and user text), the recorded example reply,
what the model actually replied, the assembled deliverable, and any problems — so a failure is easy to read.
See [`library/agents/PARTS_FIELD_GUIDE.md`](../library/agents/PARTS_FIELD_GUIDE.md) for the part table and
[NOVOUS7_AGENT_PARTS_AND_MATRIX.md](NOVOUS7_AGENT_PARTS_AND_MATRIX.md) for the full reference.

### Simulated testing (subagents and micro agents)

The Simulated testing tab identifies a saved definition or an unsaved subagent snapshot. The design guide is
one job per agent, with an explicit input, output and boundary. Several tool calls can support that one job;
unrelated jobs belong in another agent or in code. The tentative one-job review is model-generated guidance,
not automatic enforcement.

#### Prepare and run a test

1. Select the agent. Its stated job, available tools and default model appear at the top; expand **Agent prompt**
   to see the prompt. Available tools are not necessarily tools it will actually use.
2. Optionally select **Suggest test cases**. The local model infers input/output contracts and proposes normal,
   missing-input, tool-error and misleading-evidence examples. These are fictional, unverified suggestions;
   they can be wrong or not applicable. Open **Review or correct inferred contracts** to edit the contracts and
   regenerate the examples. Choose **Use this suggestion** only after reviewing it.
3. Enter or edit **Task for the agent**, **Input / work to examine**, and optional **Expected output guidance**.
   The guidance is sent to the agent; it is not an automatic assertion. Squad objective and other context are
   optional advanced inputs and are not automatically inserted when opening a new diagnostic. Existing saved
   cases retain their context, and advanced settings open when that context is present.
4. Optionally use **Check model and tools**. It calls a harmless in-memory tool and checks whether the model
   reads its unique result, reporting native tool calls or text fallback. It does not validate the selected
   agent's work, skill commands or micro-agent JSON handling.
5. In **Advanced settings and simulated tools**, configure fixtures, micro-agent evidence, model, timeout,
   repeats and optional expectations. Then choose **Run diagnostic**. Save cases for reuse; completed runs
   are available in **Saved runs**.

#### Simulated tools and results

Simulated mode is the default: external subagent tools, external micro-agent tools and skill commands are
replaced by exact fixtures. A fixture is a JSON object with a `tool` name, an `args` object, and a string
`result`; both the tool name and all arguments must match the call. For example, the following is an
illustrative fixture for a hypothetical `search` tool; adapt it to the selected agent's actual tool and call:

```json
[
  {"tool": "search", "args": {"query": "example"}, "result": "A simulated search result."}
]
```

An unmatched call is an error rather than a real tool call. Built-in micro checks operate on supplied
diagnostic evidence. For example, enter the following in **Micro-agent evidence** for a checker examining a
fictional `find_in_page` call. Here `args` is a string containing JSON:

```json
[
  {"tool": "find_in_page", "content": "page text", "args": "{\"url\":\"https://example.com\"}"}
]
```

This is supplied test evidence, not a real page retrieval. A simulated check response is not proof that the
real checker validated a claim.

Each attempt shows the input actually sent, output, tool calls and their arguments/results, runtime problems,
model request count, check corrections and elapsed time. The full trace is expandable. Execution status and
expectation status are separate: optionally check an expected execution status and/or whether output contains
specified text. With neither, the result is **unassessed**. A matching status or substring is not a full
quality or evidence check.

#### Safety and limitations

Live mode requires confirmation and may access the network, modify files or execute skills. Neither mode is an
OS sandbox. The selected model still runs in simulated mode. Cancellation and timeouts are cooperative: a live
tool or skill already executing cannot be forcibly interrupted. Only one diagnostic run, suggestion request or
model check is accepted at a time.

Cases and completed runs are local JSON under gitignored `agent_diagnostics/data/` and can contain private
prompts, evidence and results. The test reuses agent runtimes but does not run the Lead, squad-specific
preparation or post-processing, or attached micro agents. Test those independently, then validate real handoffs
and squad behavior in a squad run. See the [component README](../agent_diagnostics/README_agent_diagnostics.md)
and [diagnostics plan](AGENT_DIAGNOSTICS_STABILITY_CONTROL_PLAN.md).

## Research Squad

The Research Squad (`library/squads/research-squad/`) researches a topic and writes a report that gives every
fact's URL. It was rebuilt on 2026-12-12 ([RESEARCH_SQUAD_REDESIGN_PLAN.md](RESEARCH_SQUAD_REDESIGN_PLAN.md)):
code does the mechanical steps, and each member has one job per task, for one subtopic.

| Member (id) | Its one job | Its tools | Its output |
| --- | --- | --- | --- |
| Research Squad Lead (`research-squad-lead`) | Reads the plan review and the progress table, and sends the next task copied from the table. At the end it writes only an abstract of what failed. | none | tasks; the ABSTRACT |
| Web Researcher (`discovery-agent`, on `gemma3:12b`, which writes its tool calls as JSON text) | Works through the search results Novous already ran for the subtopic and its suggested URLs. Searches within start and search pages, follows links to articles and PDFs, and searches its own way when the planned searches found nothing. | `find_in_page`, `page_links`, `scrape_urls`, `internet_Search_URL_finder`, `factual_lookup`, `check_web_results` | WEB RESULTS lines |
| PDF Reader (`document-processing-agent`) | Opens the subtopic's waiting PDFs, searches inside each one for the phrase and reads the matching pages. Reports scans, password-protected files and files that are too large. | `open_pdf`, `find_in_pdf`, `read_pdf_pages`, `check_pdf_results` | PDF RESULTS lines |
| Evidence Summarizer (`analysis-agent`) | Reads only the accepted results, keeps the relevant and credible ones, and summarizes each in its own words with one exact quote, or names a gap. | `check_evidence_notes` | NOTES lines |
| Report Writer (`research-report-writer`, a micro agent of role `editor`) | At the finish, turns one subtopic's accepted notes into a report section, each fact followed by its URL. | none | report sections |

**How a run goes** (the research flow in `orchestration/logic_topic_plan.py`, called from `LeadPattern`):
1. **The plan.** The run uses Topic Explorer's TOPIC PLAN (see "From plan to research" below). A plain request
   becomes a one-subtopic plan, `S0`: a general search, a factual search and a scholarly lookup of the request's
   first 12 words.
2. **Novous runs the plan's searches.** Before each member's turn, Novous records a task brief for the subtopic.
   On the Web Researcher's first task for a subtopic, Novous runs all of that subtopic's planned calls itself,
   4 at a time, as the member's own tool calls. When every call comes back empty, it adds one general search.
   Never-use links are dropped, Wikipedia fallback results of a `site:` search are dropped (the fallback ignores
   `site:`), and PDF links go to the PDF queue.
3. **Each member gets a section built in code:**
   - the Web Researcher: what each call found, and the suggested URLs;
   - the PDF Reader: the PDF queue, 3 to 5 per subtopic (`max_pdfs_per_subtopic`: 3 in `squad.json`, default
     4); PDFs over the cap are listed as not read;
   - the Summarizer: each accepted source with its quotes and up to 1,500 characters of what was read (12,000 in
     all).
4. **Checked lines.** A member calls its check tool with its lines until it returns `ok: true`, then replies with
   those lines. A check tool accepts a URL, title, page number or quote only when it is in a tool result of this
   task. A task counts only when its check accepted the lines for its subtopic; otherwise it fails with the
   check's problems.
   - Each member's `required_tools` is its check tool. A turn that never calls it gets one correction. A reply
     while the check's last answer was `ok: false` is sent back up to 3 times a turn, each time with the check's
     problems (`Agent.MAX_CHECK_CORRECTIONS`).
   - The checks forgive layout when the evidence is right: a PAGE or DOC line without its id, a header written
     over two lines or without its id, a literal `\n` in a quote, PDF line-break hyphens ("AI- enabled") and
     unreadable characters.
   - The Web Researcher's lines need at least one PAGE line, or a line for one of the links the searches found:
     NOTHING lines for the start pages alone are not enough.
5. **The Lead** sees "Research plan and progress": a plan review (sizes, start and search pages, weak spots) and
   one row per subtopic with its next task. The order is: web, then PDFs while any wait, then the summary once a
   source is accepted. A subtopic that found nothing gets one web retry ("search it your own way"), then becomes
   a gap. Each step gets at most 2 tasks per subtopic.
   - Novous refuses a task that is not a row's next task and names the one to send, and refuses a finish while a
     row has a task a member can still take. When all the Lead's decisions are refused, Novous sends the first
     open task itself.
   - **A failed member is skipped** for that subtopic (the user's rule): its row moves on to the next member's
     work. The graph has routes from START to every member and to FINISH, so a failure never leaves the Lead
     without a member to send.
   - **A member that fails 2 tasks in a row is stopped** for the rest of the run (the user's rule,
     `STOP_AFTER_FAILURES`). The rows move on without it, so a run with a failing member ends early.
6. **The report.** When every subtopic has notes or is a gap, the Lead finishes and writes only the ABSTRACT.
   Novous runs the Report Writer once per subtopic that has notes. A section that drops a note's URL, or adds a
   link or number the notes lack, is not used, and the notes are shown instead. Code assembles the RESEARCH
   REPORT: ABSTRACT, FINDINGS by reading, SOURCES and COVERAGE. The report is the run's final answer, an
   artifact, and the work that the Manager hands on and that Save to file writes.
   - Under each subtopic the report has a slot line for each member that gave nothing: `[skipped] <member>: <why>`
     (its task failed, in one line), `[empty] ...` (it ran and found nothing) or `[not reached] ...`.
7. **Limits.** The squad's run stops at 2700 s (`run_timeout_s`, inside the Manager's 3600 s cap for the node)
   or 40 cycles. It then still writes the report, and the run ends `incomplete`. In a Manager run that report is
   kept as the deliverable, and the Manager does not send the Research Squad again, because a rerun would stop at
   the same limit (the user's rule, `SquadStoppedAtLimit`). The Manager's run then ends `incomplete`.

**Saved PDFs.** Each PDF that `open_pdf` reads during a run is saved in the file manager's folder, under
`research_pdfs/<topic>_<date>/<subtopic>_<title>.pdf`. A file is never overwritten, and SOURCES gives each saved
path next to its URL. Scans are not saved, because they have no text to read.

**Settings** in `squad.json`: node `research_role` (`web`, `pdf` or `notes`), `max_pdfs_per_subtopic` on the
`pdf` node, and the pipeline's `report_micro`. The builder keeps them but has no fields for them (see
`squads/README_squads.md`).

**Retired.** The old Discovery did nine jobs in one turn, and in 22 of 24 live tasks it answered BLOCKED before
calling any tool (lesson 32). Extraction, Verification and the micro agents `research-tool-check`,
`research-search-check`, `research-evidence-check` and `research-query-rephraser` are kept in
`library/squads/research-squad/_retired/`, which Novous never loads.

**Status.** Offline tests pass (`tests/test_research_flow.py`, `tests/test_research_pipeline.py`), including a
whole run from plan to report against a fake site. The new squad has **not yet run live**. Not available:
browser navigation and JavaScript-rendered pages, OCR for scanned PDFs, and DOCX or table extraction. The check
tools prove that each quote and link came from a tool result, not that a source is right: relevance and
credibility are the Summarizer's judgement, and a small model can get them wrong.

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
does not open them; the Research Squad's Web Researcher opens them and searches within them.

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

The Research Squad researches a TOPIC PLAN. The plan is read back from its text with `build_topic_plan.parse`, the
inverse of `build` (`orchestration/logic_topic_plan.py`). Topic Explorer's tool results live only in memory, so
the archived text is the record. The run uses the first plan it finds, in this order:

1. the Manager's handoff, when Topic Explorer ran before the Research Squad;
2. `parameters.topic_plan_run`, which the **Topic plan** picker on the Orchestrator Manager page sends;
3. a Topic Explorer run id (`tr_…`) in the request;
4. a `TOPIC PLAN:` text pasted in the request.

A run id that is not a successful Topic Explorer run with a built plan is reported to the Lead and the
scratchpad. The Research Squad's Lead is then told to finish "blocked", because researching the run id as if it
were a topic would be useless; other squads go on without a plan. With no plan named at all, the Research Squad
researches the request as subtopic `S0`.

**Which member gets it.** A squad opts in with `topic_plan_calls` on one pipeline node. In the Research Squad
that is the Web Researcher (`research_role: web`, `topic_plan_calls: 8`). The Lead works one subtopic per task,
by its id: "Research S1.1 on the web.", "Read the PDFs for S1.1.", "Summarize the evidence for S1.1.". A task
that names several ids covers only the first; one that names none covers the first subtopic waiting for that
member.

**What the Web Researcher gets.** The subtopic's phrase, reading, exclusions and never-use domains; what each of
its planned calls found, since Novous ran them before the turn; and the suggested URLs with their labels. Most
suggested URLs are start or search pages, so the Web Researcher searches within them with `find_in_page` and
`page_links` rather than reading only their first screen.

**The earlier flow** stays for a squad that has `topic_plan_calls` but no `research_role`. Its member receives
the subtopics' exact calls in a "Topic plan for this task" section and runs them itself, and the Lead's state
shows which calls ran.

**Search links.** `internet_Search_URL_finder` drops relative redirect links, such as `/go/v1/…`, which some
engines behind ddgs's "auto" backend return. It then tries the next backend. Such links had made every result
of the first live run unreadable.

**Status.** Two live Manager runs on 2026-12-10 confirmed the hand-off:
- the plan loaded from the picker's run and from the Manager's handoff;
- the Lead split it by subtopic id.

Both runs ended blocked at the old Discovery (lesson 31), which led to the rebuild above. The new flow has
offline tests only (`tests/test_topic_plan_input.py`, `tests/test_research_flow.py`).

**The Manager.** Its graph is START → topic-explorer → research-squad → FINISH, plus START → research-squad.
When the request or the picker names a plan run:
- the Manager passes `topic_plan_run` to every squad run;
- the Manager's state says Topic Explorer is not needed, so it sends the Research Squad first.

The plans for the picker come from `GET /api/orchestration/topic-plans`.

## Agents are parts

Novous7 builds its agents as **parts**: one folder per agent under `library/agents/<id>/`, each doing one
job with one input and one output, driven by a single runner (`parts.run_part`). Code prepares a closed set
of options and checks the model's fixed-line reply; the model never writes a quote, URL or number by hand.
Agents chain into squads by matching contracts. The full reference — the runner, the five modes, the
two-layer checks (strict evidence, tunable layout), the agent-package format and the agent matrix — is in
[NOVOUS7_AGENT_PARTS_AND_MATRIX.md](NOVOUS7_AGENT_PARTS_AND_MATRIX.md).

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

Tests live in two places: `tests/` in the repository (Topic Explorer, the Research Squad and its tools) and,
in this checkout, `E:\Novous5-misc\tests` outside it, with some documentation-generation scripts. Run tests
from the application root:

```powershell
python -m pytest tests
python -m pytest E:\Novous5-misc\tests
node --test "E:\Novous5-misc\tests\test_*.mjs"
```

The adjacent [Novous7 test results and lessons](Novous6_Test_Results_and_Lessons.md) records verified
test runs and durable findings. Generate the local, source-only code snapshot with
`python app_documentation/generate_code_snapshot.py`. Its output is excluded from Git; review it before
sharing. Once generated, it is available at
[Novous7 complete code snapshot](docs/NOVOUS6_COMPLETE_CODE_SNAPSHOT.md).
