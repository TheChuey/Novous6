# Agent Diagnostics & Stability Control

## Page 1 - Purpose and design

### Goal

Give Novous a component for understanding and controlling what each subagent and micro agent receives,
does and returns. A diagnostic replaces the Lead's assignment and squad context with user-supplied
inputs, then runs the selected agent independently. Repeated cases help reveal inconsistent outcomes
before an agent is combined with other agents.

The long-term direction is a library of small, dependable agents that can be assembled like building
blocks into squads, and eventually teams of squads. A passing diagnostic is useful evidence, not proof
that an agent is reliable in every situation or that a whole squad will succeed.

### One-job guide rule

For now, design every new agent around one clearly described job. Give it a defined input, an expected
output and a boundary explaining what it must not do. If a goal contains unrelated jobs, split them
between agents or move deterministic work into code. An agent may make multiple tool calls when they
support its single job. This is a design guide, not an automatic enforcement mechanism.

Subagents perform assigned work. Micro agents are small, focused helpers: they can check, edit, find or
perform a worker task such as running a skill command. The diagnostic should support these roles rather
than assuming all micro agents are testers.

### Current component

The new `agent_diagnostics` component exposes a dedicated page at `/agent-diagnostics`. Squad Developer
can send the selected subagent or an attached micro agent to that page. An unsaved subagent is passed as
a snapshot, so testing it does not save or replace the squad. Saved library subagents can also be chosen
without selecting a squad.

The page provides a mock Lead task, objective, expected-output instructions, previous work, additional
context, model override, tool fixtures, micro-agent evidence, expectations, timeout and repeat count.
The user can save cases, inspect completed runs and reopen them later. These records are local files in
the gitignored `agent_diagnostics/data/` directory; they may contain private information.

## Page 2 - How diagnostics work

### Simplified workflow and research lessons

1. Select an agent in Squad Developer or on the diagnostics page. Show its stated job and available tools;
   distinguish those from tools actually used. Do not silently add the squad objective to a standalone test.
2. Ask the local model for editable, prompt-based suggestions: a normal case, missing input, a tool problem,
   and misleading evidence. Include a tentative one-job review. Suggestions are not observed results or
   trusted assertions; the user reviews and chooses one before it changes the form. If the inferred input or
   output contract is inaccurate, the user can edit it and regenerate the cases.
3. Enter or adjust one task and input. Keep fixtures, additional squad context, expectations, timeouts and
   repeats available under advanced settings. In simulated mode external tools and skills need exact fixtures.
4. Optionally smoke-test the selected model with a harmless in-memory tool: check that it calls the tool and
   reads its returned value. Report unsupported native tools and fallback separately from observed success.
5. Run the test and show input received, actual output, individual tool calls and results, failure details,
   model-call and check activity, and elapsed time. Clearly mark simulated results; a simulated check returning
   pass is not evidence that the actual check verified a claim.
6. Save useful cases and runs. Test the agent separately on failures, then test handoffs and the full squad.

The research runs showed premature answers without tools, unsupported quotes, incorrect tool arguments,
format-only check failures, long correction loops, and failures belonging to the tool or plan rather than
the member. Diagnostics should expose the evidence for each failure without claiming a speculative root
cause. Keep evidence checks strict and distinguish them from formatting; prefer code for deterministic work.
Set explicit time limits and permit cancellation rather than allowing repeated attempts to run indefinitely.

Fixtures consist of a tool name, exact argument object and string result. An unmatched call is reported
as an error instead of invoking the real tool. An attempt without explicit expectations is labeled
**unassessed**, even if execution completed. The results show individual attempts and status counts;
they do not yet calculate a formal reliability score.

### Isolation and safety

Simulated mode prevents real subagent tools, external micro-agent tools and skill commands from running.
It still runs the configured model and uses real built-in micro checks against the supplied evidence.
Fixtures and evidence are simulations, not proof that a real tool or squad produced those results.

Live mode requires explicit confirmation and may access the network, modify files or execute skill
commands. Neither mode is an operating-system sandbox. Cases and traces should be treated as potentially
sensitive, and the local data directory should be protected and cleaned according to the user's needs.

Cancellation and deadlines are checked between calls. An already-running live tool or skill cannot be
forcibly stopped by this component. Only one diagnostic run, suggestion request, or model check runs at a
time; each repeated attempt has its own timeout. Errors and missing fixtures are displayed rather than
presented as successful execution.

### Relationship to the real squad

Diagnostics uses the existing agent and micro-agent runtimes, but supplies simulated context. It does
not run the Lead, the squad's full preparation or post-processing, or attached micro agents along with
the subagent. Test the micro agents separately and run the actual squad to validate integration.

## Page 3 - Verification and future roadmap

### Current verification

Focused automated tests cover fixture isolation and missing fixtures, tool and required-call failures,
micro-agent evidence, worker skill fixtures, repeated runs, case persistence and API behavior. The GUI
has been exercised with saved cases and runs, a Squad Developer draft snapshot, and a micro-agent handoff.
Local-model smoke tests exercised both a micro agent and a simple standalone subagent. These checks do
not establish that every existing agent or squad is production-ready. A small-model trial generated some
examples that did not match the Evidence Summarizer's actual input contract; the user must review and, if
necessary, correct the inferred contracts and examples rather than treating the suggestions as verified.

### Known limitation: squad check tools need the run context (found 2026-12-19)

A live 3x diagnostic of the Research Squad's Web Researcher (discovery-agent, `gemma3:12b`) could never pass,
although the model read its pages, reached its checker 2-4 times a run and invented nothing. Cause: the squad's
check tools `check_web_results`, `check_pdf_results` and `check_evidence_notes` (`tools/research_checks.py`) read
the task's tool results from the orchestration telemetry bus (`_run_results()` ->
`telemetry_bus.current_context()`), which this standalone harness never sets. The checker then sees no evidence
and reports every page as "not read", so the member loops until its rounds are exhausted. These are plain
`@tool`s, so they bypass the `micro_host.context(turn, run)` path that makes micro-tool checks work here. Until
the harness exposes its collected tool results to such checkers - populate a run context for the diagnostic, or
route these checkers through the harness's evidence - a standalone diagnostic gives these three members a false
negative on the check loop; test them in a real squad run. See
[RESEARCH_SQUAD_LIVE_RUN_FINDINGS.md](RESEARCH_SQUAD_LIVE_RUN_FINDINGS.md) ("Testing discovery in isolation",
2026-12-19) and lesson 36 in [Novous6_Test_Results_and_Lessons.md](Novous6_Test_Results_and_Lessons.md).

### Next stages

1. **Richer contracts and assertions.** Define reusable input/output schemas, required and prohibited
   tool calls, structured output checks and task-specific acceptance rules. Keep unassessed cases
   visibly distinct from passing cases.
2. **Stability history.** Compare repeated attempts across models, prompts and versions; summarize
   pass/fail rates and variance against explicit thresholds. Preserve the underlying traces and show
   which expectations were actually evaluated.
3. **Agent library and composition.** Save versioned agent definitions and diagnostic suites together.
   Record the job, contract, dependencies and known limitations so a squad developer can select agents
   based on evidence rather than names alone.
4. **Squad integration tests.** Add separate tests for handoffs and contracts between agents, then for
   full squads and teams of squads. Individual diagnostic success must remain distinct from integration
   and end-to-end success.
5. **Operations and safety.** Consider retention and deletion controls, export and redaction, stronger
   isolation, concurrency management and automated evaluation only after their behavior and risks are
   specified. Live execution must remain explicit and visibly different from simulation.

### Definition of done for the current component

A user can launch an independent diagnostic for a saved or draft subagent or a saved micro agent, supply
a mock assignment and simulated tool data, inspect its requests and results, repeat it, and reopen local
cases and completed runs. The guide explains the one-job rule and the difference between diagnostic
results and a real squad run. Remaining roadmap items are future work, not capabilities promised today.
