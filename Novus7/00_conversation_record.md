# Novus7 planning conversation (2026-12-19)

This file records the conversation on Dec 19, 2026 that produced the three planning docs in this folder. It is the starting point for Novus7. The person's messages are copied word for word. Claude's replies are copied in full, or summarized where they only announced work in progress. The original docs are Claude Docs. These Markdown copies were exported on Dec 19, so later edits to the live docs won't show up here.

| File | What it is |
| --- | --- |
| `01_agent_parts_v1_rules_and_catalog.md` | Version 1: code-or-model rules and a catalog of 12 parts |
| `02_agent_parts_v2_what_builds_an_agent.md` | Version 2: the seven kinds of part that build one agent, and how to balance tools, skills and objective |
| `03_v3_fresh_agent_set_and_matrix.md` | Version 3: fixes for the three costs, the agent package, the agent matrix and the clean-slate plan |

Diagrams in the docs are replaced by one-line placeholders in these copies.

## Decisions so far

- Code decides anything with one right answer. The model makes only meaning choices, from options that code prepares.
- Every agent has one input and one output. Its scope is kept small by narrowing the input (one URL, one PDF), not by taking away the tools it needs.
- The old Novous6 agents and squads are archived, not deleted. Topic Explorer is archived too, so its lessons can still be learned from.
- Novus7 starts from a matrix of small agents (jobs × what they work on), which are combined into squads and teams.
- Still open: a plan for how this affects the Orchestrator Manager and the orchestrator.

---

## Conversation

**Jesus (project chat):** can you access my git hub repo novous6

**Claude:** Yes, I can read novous6. It's cloned here with all 10 commits, the latest being your Dec 19 lesson on Topic Explorer run tr_999. I only read it and changed nothing.

- **What it is:** a local-first FastAPI app with a browser UI for building and running squads of AI agents on Ollama models (mostly `qwen2.5-coder:14b`, plus gemma and mistral-nemo). A Lead agent sends tasks to member agents through a graph, and a Manager can chain several squads together.
- **Squads it runs:** Research Squad, Topic Explorer, Webpage Developer, Skill Software, Code Squad and RAG Squad. Small micro agents act as checkers.
- **How runs are recorded:** telemetry saves each run (`events.jsonl`, `meta.json`, `result.json`, `requests.jsonl`) under `orchestration_engine/telemetry/data/runs/`. The Run Inspector shows them, Agent Diagnostics tests one agent, and squad metrics count each run's status. Run data is gitignored. The hand-written lessons (38 of them) live in `app_documentation/Novous6_Test_Results_and_Lessons.md`.
- **What the runs keep teaching:** small models make up evidence, skip tool calls and copy the nearest text. The fixes that worked moved the work into code.
- **Improvement ideas:** turn the lessons into automatic run stats; restore 3 missing docs; close the open lessons (1, 4, 6, 16, 17, 19, 30).

**Jesus (project chat):** can you read the app_documentation folder from there we will base on dialog, planning, and development

**Claude:** I've read all 7 files in app_documentation. We can use them as the base from here on.

- **What each file covers:** the AI Application Guide (how the app works today), Test Results and Lessons (run log plus 38 lessons), the Research Squad redesign plan (phases 1 to 4 built, phase 5 stopped after 5 live runs), the discovery redesign prep (superseded; the old discovery agent answered BLOCKED before using any tool in 22 of 24 tasks), the diagnostics plan, and the Webpage Developer learnings.
- **The design rule all of it points to:** the model makes one small judgment, and code does the rest.
- **What this means for planning:** the next milestone is a full live Topic Explorer → Research Squad run. Lesson 30's whole-plan rules are waiting on a decision. Several lessons and the diagnostics roadmap are still open.
- **Gaps in the docs:** `RESEARCH_SQUAD_LIVE_RUN_FINDINGS.md` and two other learnings files are missing. Some status lines are out of date.

**Jesus (project chat):** Last night I was working on the diagnostic and test component for Novous6, but as I thought about it further, the idea still depends on variables I can't control, such as the agent becoming more complex. This complexity can make the agent too autonomous, leading to hallucinations, or too rigid, so the Python script performing the agent's task fails the test because the code can't handle an unpredictable task. Let's develop a way to find the right balance between these two extremes. Currently, I used Claude to write the prompts using the Novous6 app, which creates the agents. Then we test the squads. This has led me to diagnose and test individual agents. What I would like to accomplish.  Let's develop a group of sub-agents that will perform simple tasks. That we can develop into reliable parts. Those parts will come together in squads and teams. The micro-agents will use Python scripts or skills. Produce a one- or two-paragraph set of rules for deterministic and non-deterministic choices going forward. And a set of agent definitions that can be used as parts. Like a PDF reader agent, a RAG agent, a resource finder.

**Claude:** Wrote *Novous6 agent parts: rules and catalog* (file 01). It has two paragraphs of code-or-model rules and the fields every part declares. It also has a catalog of 12 parts built from existing agents, a diagram of how parts become squads and teams, and next steps.

**Jesus:** Let's keep this as version one and start version two. Keep the rules for code and model choices to two paragraphs. But let's work on the parts and catalog of parts. I am thinking parts are agents and what builds an agent.  for this version 2 let me see explore how different parts go into making one agent and the category of parts that balance one agent tool, and one agent's skills and its objective

**Claude:** Wrote *Novous6 agent parts v2: what builds an agent* (file 02). It shows the seven kinds of part that make one agent (objective, input preparer, model and limits, tools, skills, checks, output assembler). For each kind it shows what too autonomous and too rigid look like. It also lists the parts that exist in the repo, and shows three agents built from the same frame.

**Jesus (comment on v2, on "It doesn't yet have reusable input preparers or assemblers, so each squad writes its own."):** aleborate further

**Claude (added to v2):** Three costs come from keeping that code in the squad instead of the agent. First, the agent can't be tested alone. Second, it can't be reused. Third, each squad repeats the same work. The fix is reusable preparers and assemblers named in the agent's YAML.

**Jesus:** Using this Novous6 agents parts v2 as inspiration for an entirely new set of agents. The scenario would be to delete all agents. Then start planning an array of agents. But with lessons learned from these agents. First, we need to address the tree costs mentioned in the document. And then start brainstorming on those tree agents built from parts where i we can use these in the future, add them or remove them from teams of agents. They don't have to be these three agents.

**Claude:** Wrote *Novous6 v3: a fresh agent set built from parts* (file 03). It covers a fix for each of the three costs (one `run_part` runner, self-contained agent folders, shared building blocks), the agent package layout, a first brainstorm of three agents, and a clean-slate plan that archives the old agents instead of deleting them.

**Jesus:** Question one: I do agree. Question two: We need to push updates to main on my git hub. Question three: What are adapters? And the tree agents may be promising a lot because I can see those problems in passage picker. Keep in mind the single input/output rule. And our lessons learned from parts v2: balancing tools, skills, and objective.

**Claude:** An adapter was a small piece of prepare code that let one general agent read web pages, PDFs or RAG hits. That gave one agent three inputs, so I dropped the idea and narrowed the agents to one input and one output each. Nothing has changed in the code yet, so there was nothing to push. Changes go to a working branch, then a pull request into main.

**Jesus (comment on v3, on "All three have no tools and no skills"):** why would the agents have tools nor skills? We want more indivual agents completing task that are specific. For instance, a web serch on a topic is a large scope problem. But if its given one URL and scraping tools then it can return spefic information.

**Claude (changed v3):** Agreed. Scope is now kept small by the size of the input, not by taking tools away. The Page Reader takes one URL and gets `scrape_urls` and `find_in_page`. The PDF Reader takes one PDF and gets `open_pdf`, `find_in_pdf` and `read_pdf_pages`. Both are locked to that one input. The Note Writer stays tool-free, because the passage is its whole input.

**Jesus:** I agree the old agents are archived. The topic explorer had many failures but also had some good points. We should start fresh, so leave it out, but archive it so we can learn from it. The three general agents won't be fixed with only three, but the next step is to develop a matrix of agents that can be combined in different ways to solve different agentic problems.

**Claude:** Added an agent matrix to v3. It crosses 6 jobs (find, read, judge, write, build, check code) with 5 things an agent works on (web, PDF, knowledge base, local files, plain text). That gives 20 small agents, each with one input, one output and only the tools locked to that input. It also shows 5 ways to chain them. Topic Explorer is marked as archived.

**Jesus:** Very good. Our entire chat should help develop Novus7. Save everything we have chatted about. Create a new folder in my GitHub titled Novus7, and copy each doc and our chat into it. We still need to make a plan for how this can affect the orchestration manager and orchestrator later

**Claude:** Created this `Novus7/` folder with the three docs and this record, on a branch with a pull request into main. The orchestration plan is the next open item.

## Next

- Plan how the agent matrix changes the Orchestrator Manager and the orchestrator: Lead pattern, graphs, handoffs, `run_part`, per-item loops and contract checks between agents.
