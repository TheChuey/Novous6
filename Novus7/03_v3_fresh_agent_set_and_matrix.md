# Novous6 v3: a fresh agent set built from parts

Dec 19, 2026 · @Jesus

This plan starts the agent library over from an empty folder. It keeps the lessons and the engine, and it doesn’t delete anything until you approve.

## Fixing the three costs

**All three costs come from one cause: the code around an agent lives in the squad, not in the agent. The fix is to move it into the agent’s own folder and give the engine one way to run it.**

| Cost | Fix | How we know it’s fixed |
| --- | --- | --- |
| 1. The agent can’t be tested alone | The agent folder holds its own `prepare.py` and `assemble.py`. One runner, `run_part(agent, task, context)`, calls prepare, model, check, assemble, and it is used by Agent Diagnostics, squads and the Manager alike. Diagnostics passes a recorded context instead of a live run, which also closes lesson 36. | A diagnostic and a squad run give the same result on the same recorded input |
| 2. The agent can’t be reused | The agent folder is self-contained: objective, code, checks, tests and fixtures. Squads reference agents by id and version; they never copy them. Each agent declares an input contract and an output contract. | An agent added to a second squad runs unchanged, and copies like today’s two `rag-retriever` files can’t exist |
| 3. Each squad repeats the same work | Three shared building blocks live in one library: `options` (number and letter things), `check_choices` (accept `PICK` and `NONE` lines), `assemble_from_picks` (turn picks into exact quotes and links). An agent’s `prepare.py` and `assemble.py` call these blocks rather than reimplementing them. | No squad engine contains agent-specific code, such as `open_pages` in `logic_topic_plan.py` today |

A squad then only holds a Lead, a graph and a list of agent ids. Adding or removing an agent is just editing that list. The engine refuses the change when an agent’s input contract doesn’t match the output contract of the agent before it.

## The agent package

**One agent is one folder, and the folder is the whole part.** This is a proposed layout, `library/agents/<id>/`:

```text
agent.yaml      objective, model, limits, tools, skills, input and output contracts, reliability bar
prepare.py      code that builds the numbered options from the task
assemble.py     code that builds the deliverable from accepted lines
check.py        optional extra checks; check_choices runs by default
cases/          diagnostic cases with recorded context: normal, missing input, tool error, misleading evidence
README.md       one job, what it needs, what it returns, known limits
```

An agent is ready for teams only when all of its cases meet the reliability bar through `run_part`. Its version goes up on any change, and a squad stays pinned to the version it was tested with.

## Brainstorm: three plug-in agents

**Each agent gets a narrow, specific task and only the tools that task needs. Scope is kept small by the size of the input, not by taking tools away.** “Search the web for this topic” is too big for one agent. “Read this one URL and return what it says about this question” is the right size, and it needs scraping tools to do it. A new source type means a new small agent, not a bigger one.

|  | Page Reader | PDF Reader | Note Writer |
| --- | --- | --- | --- |
| Single input | One URL and one question | One PDF URL and one question | One accepted passage and its question |
| Single output | `FOUND "<exact passage>"` lines, or `NONE <why>` | `FOUND p.<n> "<exact passage>"` lines, or `NONE <why>` | One `NOTE` line: a summary in its own words |
| Objective | Find what this page says about the question | Find what this PDF says about the question | Restate what the passage says about the question |
| Tools | `scrape_urls`, `find_in_page` (2, both for this one URL) | `open_pdf`, `find_in_pdf`, `read_pdf_pages` (3, all for this one PDF) | None: the passage is its whole input |
| Skills | None | None | None |
| Check | Every quote must appear in this task’s tool results (`verify_quotes`) | Every quote and page must appear in this task’s tool results | `diff_facts`: no number or name missing from the passage |
| Assemble | Quote, URL and title taken from the tool result | Quote, page, URL and title taken from the tool result | Note attached to its source |
| Limits | 4 rounds, 1 retry | 6 rounds, 1 retry | 1 round, 1 retry |

The tools are locked to the input: code rejects a call for any URL other than the one the agent was given. That keeps the scope specific while the agent still does real work with its tools. In a team, the Lead hands out one URL or one PDF per task, so a topic search becomes many small, checkable tasks. Finding the URLs is a separate agent’s job.

## Agent matrix

**The matrix crosses what an agent does with what it works on. Each filled cell is one small agent, with one input, one output and only the tools for that input.** Problems get solved by chaining cells, not by growing an agent. Empty cells are gaps we fill only when a problem needs them.

| Job ↓ / Works on → | Web | PDF | Knowledge base | Local files | Text only |
| --- | --- | --- | --- | --- | --- |
| **Find** (returns locations) | Web Searcher, Link Collector |  | Knowledge Searcher | File Finder |  |
| **Read** (returns exact passages) | Page Reader | PDF Reader | Knowledge Doc Reader | File Reader |  |
| **Judge** (returns a label from a list) | Source Rater |  |  |  | Relevance Judge, Claim Checker, Labeler |
| **Write** (returns new text) |  |  |  |  | Query Writer, Question Splitter, Note Writer, Section Writer |
| **Build** (changes something) |  |  | Knowledge Indexer | File Writer, Command Runner |  |
| **Check code** (returns issues) |  |  |  | Code Reviewer |  |

### Each agent’s single input and output

| Agent | Single input | Single output | Tools (locked to the input) |
| --- | --- | --- | --- |
| Web Searcher | One search query | Up to 8 URLs with titles | `internet_Search_URL_finder` |
| Link Collector | One URL and one question | Links on that page that fit the question | `page_links` |
| Knowledge Searcher | One query and one branch | Up to 8 document hits | `search_knowledge_branch` |
| File Finder | One folder and one question | Matching file paths | `map_files` |
| Page Reader | One URL and one question | `FOUND` passages or `NONE` | `scrape_urls`, `find_in_page` |
| PDF Reader | One PDF URL and one question | `FOUND p.n` passages or `NONE` | `open_pdf`, `find_in_pdf`, `read_pdf_pages` |
| Knowledge Doc Reader | One document id and one question | `FOUND` passages or `NONE` | `read_knowledge_branch_document` |
| File Reader | One file path and one question | `FOUND` lines or `NONE` | `read_file` |
| Source Rater | One URL with its title | A credibility label from a fixed list | None |
| Relevance Judge | One passage and one question | `KEEP` or `DROP <why>` | None |
| Claim Checker | One claim and its passages | `SUPPORTED`, `CONTRADICTED` or `UNCLEAR` | None (`verify_quotes` runs in code) |
| Labeler | One item and one label list | One label | None |
| Query Writer | One question | 3 search queries | None |
| Question Splitter | One question | 3 to 8 sub-questions | None |
| Note Writer | One passage and its question | One `NOTE` line | None |
| Section Writer | Notes for one sub-question | One section, each fact linked | None (`diff_facts` in code) |
| Knowledge Indexer | One document | Indexed into one branch | Indexing tool (to build) |
| File Writer | One spec and one file path | One written file | `write_file` |
| Command Runner | One task and one skill | One command run, with its `RESULT:` line | The skill’s 1 or 2 commands |
| Code Reviewer | One code block | Issue lines or `OK` | `check_python_syntax`, `check_imports` (in code) |

### Combinations for different problems

1. **Answer a research question:** Question Splitter → Query Writer → Web Searcher → Source Rater → Page Reader or PDF Reader → Relevance Judge → Note Writer → Section Writer.
2. **Answer from your own knowledge base:** Knowledge Searcher → Knowledge Doc Reader → Relevance Judge → Note Writer → Section Writer.
3. **Fact-check a document:** File Reader → Claim Checker, once per claim.
4. **Grow the knowledge base:** Web Searcher → Source Rater → PDF Reader → Knowledge Indexer.
5. **Change a code project:** File Finder → File Reader → File Writer → Code Reviewer → Command Runner (tests).

The Lead or the engine loops over the items. For example, ten URLs become ten Page Reader tasks, and each one passes or fails on its own.

## Clean-slate plan

1. Move the current agents to an archive folder that Novous doesn’t load, as `research-squad/_retired` does today, rather than deleting them. Their lessons and fixtures stay readable.
2. Build `run_part` and the three shared blocks, with tests.
3. Build the Passage Picker first with the `pdf_pages` adapter, test it in Diagnostics, then add `web_pages` and `rag_hits`.
4. Build the Selector and the Grounded Writer, then rebuild one squad from the three and run it live.

Open questions:

- Decided: the old agents are archived, not deleted.
- Decided: Topic Explorer is archived with the rest, and its lessons are kept for reference.
- Are three general agents with adapters better for you than one specific agent per source?
