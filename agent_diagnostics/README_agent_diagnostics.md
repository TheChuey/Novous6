# Agent diagnostics

This component runs one subagent or micro-agent on a simulated assignment. The page is
`/agent-diagnostics`; Squad Developer can open it with a selected agent or an unsaved subagent snapshot.

Cases and completed runs are stored locally under `agent_diagnostics/data/` (gitignored). They may contain
private prompts, evidence and tool outputs. The API is `/api/agent-diagnostics`; saved cases and runs can be
reopened from the page.

The page shows the selected definition's job, prompt, available tools and model. **Suggest test cases** asks
the selected local model to infer input and output contracts, then suggest normal, missing-input, tool-error
and misleading-evidence examples plus a tentative one-job review. Inferences and suggestions are unverified
and do not execute the selected agent or its tools. If a contract is wrong, open **Review or correct inferred
contracts**, edit it and regenerate the examples. The quality of suggestions depends on the selected model;
review the data, expected behavior and proposed fixtures rather than treating them as validated test cases.
Choose and review one before copying it into the form; expected-output guidance is sent to the agent and is
not an automatic assertion. Squad objective and other advanced context are optional and visible when loaded
from an existing case; Squad Developer no longer silently adds its objective to a new diagnostic.

**Check model and tools** uses the core agent runtime and a harmless in-memory tool with a unique result.
It reports whether the model called the tool and read the result, and whether the native or text-fallback
path was used. This does not test the selected agent, its skill commands or micro-agent JSON handling.

Simulated mode runs no real subagent tools, external micro-agent tools, or skill commands. A fixture is a
JSON object with `tool`, exact `args`, and string `result`. Unmatched calls are errors. Built-in micro checks
operate on the supplied diagnostic evidence. Live mode requires confirmation and can access the network,
modify files, or run skill commands; it is not an OS sandbox.

The model and agent runtimes are real. The member's objective, Lead task, previous result and context are
simulated: squad-specific preparation, post-processing, and attached micro agents are not run. Each micro
agent is tested separately. Results separate actual diagnostic input, output, tool events, runtime failures
and model requests; fixture check results do not prove that the real checker validated anything.
Repeats use the same case;
without an expected status or output text the result is unassessed.

Runs can be cancelled between model or tool calls. A live tool or skill already executing may continue until
it returns. The timeout applies to model calls and is checked between tool calls; it cannot interrupt a
running live tool. Only one diagnostic run, suggestion request, or model check is accepted at a time.
