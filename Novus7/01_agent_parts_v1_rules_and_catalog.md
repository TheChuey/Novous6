# Novous6 agent parts: rules and catalog

Dec 19, 2026 · @Jesus

## Rules for code and model choices

**Code decides anything that has one right answer from the inputs it holds. The model decides only what depends on meaning, and only from options code puts in front of it.** Running a planned search, opening a page or PDF, building a URL, parsing, counting coverage, checking that a quote or link appears in a tool result, choosing the next task from a progress table, and assembling the final deliverable all go to Python or a skill script. A model is used for interpreting a request, judging relevance and credibility, picking among candidates, and writing prose from notes that a check has already accepted. Every model choice comes back as a short fixed line, such as `PICK 2 b` or `SKIP 3 off-topic`. A code check accepts it or names the exact problem, and code builds the result from the accepted lines. The model never copies a URL, a quote or a number by hand (lessons 2, 27, 32, 37).

**The balance comes from narrowing and an exit, not from more rules.** A part is too autonomous when the model carries several jobs or writes the evidence itself. That is where invented quotes and early BLOCKED answers come from (22 of 24 old discovery tasks). A part is too rigid when code tries to make the meaning call, for example keyword matching for relevance, and then breaks on input nobody predicted. So code narrows the choice to a closed set and checks it, and the model chooses within that set. Every part also has a named exit (`NONE <why>`), which code records as a gap, not a failure. A part keeps one job, one input and one output. A slip costs one cheap retry, never a long correction loop (lesson 38). When a part keeps failing a meaning call, give it better options or a smaller decision. Don’t write a longer prompt.

## What every part declares

A part counts as reliable only when it fills in every field below and passes its diagnostic bar. These fields extend what `library/micro_agents/_template.yaml` and the subagent YAMLs already hold. The new fields are the options, the exit and the bar.

| Field | What it says | Example (PDF Reader part) |
| --- | --- | --- |
| Job | One sentence, one verb | Choose which passages of one PDF answer the subtopic |
| Prepared by code | What code runs before the model sees anything | `open_pdf` and `find_in_pdf` run in code; passages come numbered and lettered |
| Input | The one section the model reads | Subtopic phrase + up to 10 lettered passages |
| Options | The closed set the model picks from | Passage letters a to j |
| Output line | The fixed line format | `PICK D1 c` / `NONE D1 <why>` |
| Exit | What the model writes when nothing fits | `NONE` with a reason; code records a gap |
| Check | The code tool that accepts or names problems | `check_pdf_results` |
| Assembled by code | What code builds from accepted lines | DOC lines with url, title, page and exact quote |
| Model and limits | Model, tool rounds, retries | `qwen2.5-coder:14b`, 1 retry, 4 rounds |
| Never | The boundary | Never types a URL, title, page number or quote |
| Diagnostic cases | Fixtures for 4 cases: normal, missing input, tool error, misleading evidence | Saved in Agent Diagnostics |
| Reliability bar | Pass rate needed before squad use | 5 of 5 repeats on each case, every case with an expected status |

A part that has no Options or Exit field isn’t a part yet. A part whose job needs two verbs is two parts. A diagnostic with no expected status stays unassessed and doesn’t count toward the bar.

## Catalog of parts

The catalog has twelve parts. Each one is built from an agent, micro agent or tool already in the repo. Seven are already shaped this way, and five need mechanical work moved into code first. “Ready” means the part is already shaped this way. It doesn’t mean the part has passed the reliability bar.

| Part | Kind | The model’s one choice | Code does | Output line | Built from | Status |
| --- | --- | --- | --- | --- | --- | --- |
| Topic Interpreter | subagent | Which readings, anchor, terms and exclusions a topic has | One Wikipedia lookup, `check_topic_readings` | `READING`, `ANCHOR`, `TERMS`, `EXCLUDE` lines | `topic-interpreter-agent` | Ready |
| Subtopic Planner | subagent | Which subtopics and category each reading gets | `check_topic_breakdown`, numbering, candidate sources | `SUB 1.1: … \| category \| phrase` | `subtopic-planner-agent` | Ready (add lesson 30 whole-plan rules) |
| Source Picker | subagent | Which 1 to 3 listed sources suit a subtopic | Candidate list from `topic_sources.json`, `choose_topic_sources` | `S1.1: site:who.int, lookup:pmc` | `source-planner-agent` | Ready |
| Resource Finder | subagent | Which opened pages and passages answer the subtopic | Planned searches, `open_pages`, numbered pages with lettered passages, `check_web_results` | `PICK 2 b` / `SKIP 3 <why>` | `discovery-agent` after lesson 37 | Ready, needs a live run |
| PDF Reader | subagent | Which passages of each PDF answer the subtopic | Open, search and page-read every PDF in code, then letter the passages | `PICK D1 c` / `NONE D1 <why>` | `document-processing-agent` | Reshape: today the model calls `open_pdf` itself |
| RAG Retriever | subagent | Which retrieved passages answer the query | Catalog lookup, `search_knowledge_branch`, scratchpad write | `PICK 3 a` / `NONE <why>` | `rag-retriever` (hermes3:8b, 6 tools) | Reshape: today it picks branches, reads documents and writes the scratchpad itself |
| Query Rephraser | micro, editor | Two or three other phrasings of a search phrase | Check that each keeps the anchor and runs 3 to 7 words | `ALT <phrase>` | retired `research-query-rephraser` | Reshape: wire checks, then revive |
| Evidence Summarizer | subagent | Which sources are credible and relevant, and a one-line summary of each | Picks the quote by letter, `check_evidence_notes`, refuses new numbers or links | `NOTE S1.1 SRC2 c <summary>` | `analysis-agent` | Reshape: quote by letter, not by copying |
| Claim Checker | micro, checker | Whether one claim is supported, contradicted or unclear | `verify_quotes`, `verify_numbers`, `check_links` via `always_run` | `{"verdict", "reason", "quotes"}` | `fact-checker`, `citation-checker` | Ready as a micro; add `fail_when` rules |
| Section Writer | micro, editor | The wording of one report section from accepted notes | `diff_facts`; refuses a section that drops a URL or adds a fact | Report section | `research-report-writer` | Ready |
| Classifier | micro, checker | One label from a fixed list | List of labels, refuses any label not on it | `LABEL <name>` | `design-classifier`, `classification-checker` | Generalize to take any label list |
| Skill Runner | micro, worker | Which listed command to run, with which listed choice | Runs the skill script, reads its `RESULT:` line | `RUN <command> <choice>` | `dependency-installer`, webpage builders | Ready for skills with fixed commands |

The Resource Finder is the template for the rest of the reshape work. It went from about 15 model calls to about 2 once code opened the pages and the model only chose.

## How parts become squads and teams

**A squad is a set of tested parts with a Lead that picks the next task, and a code step that builds its deliverable. A team is squads joined by code handoffs.** The Lead’s job stays small, because code already refuses any task that isn’t the next row in the progress table. Squads never pass a summary between them. They pass a deliverable that code built, such as the TOPIC PLAN, which code parses back with `build_topic_plan.parse`.

*Diagram: Parts become squads, and squads become a team through code handoffs (composition · 2 squads, 9 parts, 2 code steps)*

The arrows show the usual order. In the Research Squad the Lead sends one subtopic at a time, so the Resource Finder, PDF Reader and Summarizer run once per subtopic.

Build in this order: (1) test each part alone in Agent Diagnostics until it meets its bar, (2) test each handoff between two parts with a real run context (lesson 36), (3) run the whole squad live, (4) run squads together under the Manager. A failure at one level goes back to the lowest level that shows it.

## Next steps

The first step is to add the part fields to the YAML schema, then reshape the PDF Reader the same way the Resource Finder was reshaped.

1. Add `options`, `exit`, `output_line` and `reliability_bar` to the agent and micro-agent schemas. Agent Diagnostics then counts a case as passing only against its declared bar.
2. Reshape the PDF Reader so code opens and searches each PDF and the model picks passages by letter.
3. Reshape the RAG Retriever the same way. It is the clearest example of a part that is too autonomous right now.
4. Fix the diagnostics run context (lesson 36), so that handoff tests see real tool results.
5. Run Topic Explorer and the Research Squad live together, the milestone that has been open since Dec 13.

Open decisions:

- Whether a part’s reliability bar is 5 of 5 repeats, or a lower rate with a retry allowed.
- Whether to approve lesson 30’s whole-plan rules for the Subtopic Planner.
- Whether parts live in one shared library folder, `library/parts/`, or stay inside each squad’s folder as copies, the way `rag-retriever` is copied today.
