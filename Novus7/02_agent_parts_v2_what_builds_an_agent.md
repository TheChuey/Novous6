# Novous6 agent parts v2: what builds an agent

Dec 19, 2026 · @Jesus

## Rules for code and model choices

**Code decides anything that has one right answer from the inputs it holds. The model decides only what depends on meaning, and only from options code puts in front of it.** Running a planned search, opening a page or PDF, building a URL, parsing, counting coverage, checking that a quote or link appears in a tool result, choosing the next task from a progress table, and assembling the final deliverable all go to Python or a skill script. A model is used for interpreting a request, judging relevance and credibility, picking among candidates, and writing prose from notes that a check has already accepted. Every model choice comes back as a short fixed line, such as `PICK 2 b` or `SKIP 3 off-topic`. A code check accepts it or names the exact problem, and code builds the result from the accepted lines. The model never copies a URL, a quote or a number by hand (lessons 2, 27, 32, 37).

**The balance comes from narrowing and an exit, not from more rules.** A part is too autonomous when the model carries several jobs or writes the evidence itself. That is where invented quotes and early BLOCKED answers come from (22 of 24 old discovery tasks). A part is too rigid when code tries to make the meaning call, for example keyword matching for relevance, and then breaks on input nobody predicted. So code narrows the choice to a closed set and checks it, and the model chooses within that set. Every part also has a named exit (`NONE <why>`), which code records as a gap, not a failure. A part keeps one job, one input and one output. A slip costs one cheap retry, never a long correction loop (lesson 38). When a part keeps failing a meaning call, give it better options or a smaller decision. Don’t write a longer prompt.

## Anatomy of one agent

**An agent is one objective plus six kinds of parts that serve it. Three of the six run in code only, and the model makes its choice in the other three.** Every kind already exists as a field in Novous6’s agent and micro-agent YAML: `prompt` holds the objective, `tools` and `skills`/`commands` hold the abilities, `required_tools`, `always_run`, `fail_when` and attached micro agents hold the checks, and `model`, `max_tool_rounds` and `policy` hold the limits. The missing piece is a named part for the input preparer and the assembler. Today those live inside squad code such as `logic_topic_plan.open_pages` and `build_topic_plan`, not in the agent’s definition.

*Diagram: One agent is seven kinds of parts around one objective (anatomy of one agent · 7 part categories)*

The two-way arrows to Tools and Skills are the model’s calls and their results. The loop under the model is the single retry a check allows before the task counts as failed.

## Balancing tools, skills and objective

**Each kind of part can drift two ways. It becomes too autonomous when the model gets more freedom than its one choice needs, and too rigid when code takes over a meaning call it can’t predict.** The limits in the last column are proposed starting values, based on what failed and passed in the runs recorded in the lessons.

| Part | Too autonomous looks like | Too rigid looks like | Balanced limit |
| --- | --- | --- | --- |
| Objective | Several verbs in one job. The old discovery agent had 9 jobs and wrote BLOCKED before searching in 22 of 24 tasks. | A job with no meaning call left. Code could do it, so it shouldn’t be an agent. | One verb, one meaning call, one exit line |
| Input preparer | The model gathers its own input, so it searches and reads by itself | Code pre-filters by keyword and drops the right option | Code gathers broadly, numbers the options, caps them (about 10 options, 12,000 characters) |
| Tools | Many tools with open arguments. `rag-retriever` has 6 tools and writes the scratchpad itself. | No lookup at all when the input is unpredictable | 0 to 3 read-only tools, arguments taken from the input, plus 1 required check tool |
| Skills | The model writes the command or the code | A script that handles one input shape and crashes on others | 1 or 2 fixed commands; the script returns BLOCKED with a reason the model can act on |
| Checks | A model judges a model. `research-search-check` raised unrelated complaints in 5 tasks. | Layout enforced as strictly as evidence. A correct quote was refused over “AI- enabled”. | Strict on evidence, loose on layout, decided in Python (`pass_when`, `fail_when`) |
| Output | Free prose that carries facts | A format the model can’t hit, such as a 9-field source record | Short fixed lines that code normalises (`_norm_choice_line`) |
| Model and limits | 18 tool rounds and repeated correction loops | No retry, so one slip fails the task | At most 4 rounds, 1 retry, a timeout |

**Read the failure to know which way to move.** An invented quote, a reply with no tool call, or a claim about work that never ran means the agent is too autonomous. Move that step into code or shrink the options. A correct but unusual input that ends BLOCKED, or a check refusing right evidence, means the agent is too rigid. Widen the options, loosen the layout rule, or hand that judgment back to the model as one more option.

## Parts by category

**Novous6 already has most of the parts. It doesn’t yet have reusable input preparers or assemblers, so each squad writes its own.** The table lists what exists today in `tools/`, `micro_agents/micro_tools/`, `library/skills/scripts-skills/` and `novous_steps/steps/`.

**Why the missing preparers and assemblers matter.** Today the code that gathers an agent’s input and builds its output lives inside the squad’s engine, not inside the agent. The Resource Finder’s pages are opened by `logic_topic_plan.open_pages`, the PDF queue is built in the research flow, and the report is assembled by research-only code. That has three costs:

1. **The agent can’t be tested alone.** Agent Diagnostics runs the agent without the squad, so it never runs `open_pages`. The agent sees no options, and its check fails every time (lessons 36 and 37).
2. **The agent can’t be reused.** Moving the Resource Finder into another squad means copying research-flow code with it. In practice, the agent gets copied without that code, which is how `rag-retriever` ended up in two independent copies.
3. **Each squad repeats the same work.** Topic Explorer, Research and Webpage Developer each have their own version of “number the options, check the picks, build the result”.

A reusable preparer is a named function with a fixed signature, such as `prepare_pdf_passages(task) -> options`. A reusable assembler, such as `assemble_from_picks(options, accepted_lines) -> deliverable`, works the same way. The agent’s YAML names both. Diagnostics, a squad and the Manager then all run the same code around the agent, and a part passes or fails as a whole unit.

| Category | Parts that exist | Parts to build |
| --- | --- | --- |
| Objective | Prompt text in each agent YAML; the micro-agent `focus` line; the `_template.yaml` rules | An objective template with fixed slots: verb, input, options, output line, exit, boundary |
| Input preparer | Squad code only: `open_pages`, the research task brief, the PDF queue | `prepare_pages`, `prepare_pdf_passages`, `prepare_rag_passages`: code that fetches, then numbers and letters the options |
| Tools: web | `internet_Search_URL_finder`, `factual_lookup`, `scrape_urls`, `find_in_page`, `page_links` | None |
| Tools: documents | `open_pdf`, `find_in_pdf`, `read_pdf_pages` | DOCX and table reading; OCR for scans |
| Tools: knowledge | `get_knowledge_catalog`, `search_knowledge_branch`, `list_knowledge_branch_documents`, `read_knowledge_branch_document` | None |
| Tools: files and memory | `read_file`, `write_file`, `create_folder`, `map_files`, scratchpad read and write | None |
| Skills | 7 sections, 20 skills: `web-build`, `web-design`, `checks`, `documents`, `project`, `python-env`, `apps` | A skill per new assembler, so the output step is testable on its own |
| Checks: check tools | `check_web_results`, `check_pdf_results`, `check_evidence_notes`, `check_topic_readings`, `check_topic_breakdown`, `choose_topic_sources` | A generic `check_choices` that accepts `PICK` and `NONE` lines against any numbered option list |
| Checks: micro tools | `verify_quotes`, `verify_numbers`, `check_links`, `search_evidence`, `audit_tool_calls`, `check_claimed_tools`, `check_citations`, `diff_facts`, `check_python_syntax`, and 9 more | None |
| Checks: micro agents | `fact-checker`, `citation-checker`, `code-reviewer`, `editor`, `tool-call-tester`, and 16 squad micro agents | None; prefer `pass_when` and `fail_when` over new model checkers |
| Output assembler | `build_topic_plan`, `build_references`, `check_citations` steps; the research report assembly | `assemble_from_picks`: turns accepted `PICK` lines into quotes, URLs and titles for any agent |
| Model and limits | `model`, `max_tool_rounds`, `policy`, `require_tool_call`, `MAX_CHECK_CORRECTIONS` | A per-agent `reliability_bar` that Agent Diagnostics reads |

The three generic parts to build are `prepare_*`, `check_choices` and `assemble_from_picks`. Together they turn the Resource Finder’s lesson 37 pattern into something any agent can reuse.

## Three agents built from parts

**The same seven slots build very different agents. Only the objective and the options change, and the frame around them stays the same.** The Resource Finder already works this way, with about 2 model calls where it used to take about 15. The PDF Reader and the RAG Retriever are shown as proposed rebuilds.

| Part | Resource Finder | PDF Reader | RAG Retriever |
| --- | --- | --- | --- |
| Objective | Choose which opened pages and passages answer one subtopic | Choose which PDF passages answer one subtopic | Choose which knowledge passages answer one query |
| Input preparer | Runs the planned searches and `open_pages`, then numbers pages and letters passages | Runs `open_pdf` and `find_in_pdf` on the subtopic’s PDFs, then letters the matching passages | Runs `get_knowledge_catalog` and `search_knowledge_branch`, then numbers the hits |
| Tools the model calls | `find_in_page`, `page_links` (optional, to look deeper) | `read_pdf_pages` (optional, to read around a passage) | `read_knowledge_branch_document` (optional) |
| Skills | None | None | None |
| Check | `check_web_results` | `check_pdf_results`, to become `check_choices` | `check_choices` |
| Output line | `PICK 2 b` / `SKIP 3 <why>` | `PICK D1 c` / `NONE D1 <why>` | `PICK 3 a` / `NONE <why>` |
| Output assembler | Builds WEB RESULTS with url, title and quote | Builds DOC lines with url, page and quote | Builds the passage list with document and branch, then writes the scratchpad |
| Model and limits | `gemma3:12b`, 1 retry | `qwen2.5-coder:14b`, 1 retry, 4 rounds (today 18) | `hermes3:8b`, 1 retry, 2 rounds |
| Status | Built and validated in-process on Dec 19 | Reshape: the model opens PDFs itself today | Reshape: the model has 6 tools and writes the scratchpad today |

An agent that writes, such as the Section Writer, uses the same frame. Its options are the accepted notes, its output is prose, and its check is `diff_facts`, which refuses any URL or number the notes don’t hold. An agent that builds, such as a webpage builder, swaps tools for skills. The model picks the command and its choice, and the script’s `RESULT:` line is the check.

## Open questions

- Should input preparers and assemblers become fields in the agent YAML, such as `prepare: prepare_pdf_passages` and `assemble: assemble_from_picks`, so that a part carries its own code instead of the squad doing it?
- Should tools the model calls stay optional, or should a pure chooser have no tools at all and only `check_choices`?
- Are the proposed limits (at most 4 rounds, 1 retry, about 10 options) the right starting values?
- Which agent should be rebuilt first: the PDF Reader, which is next in the research path, or the RAG Retriever, which is the most autonomous today?
