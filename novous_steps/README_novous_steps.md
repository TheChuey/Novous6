# Novous steps

This component checks what models produce, using plain Python. Other components import **`novous_steps.interface_novous_steps`** and nothing else. The component never imports Novous: Novous passes in whatever the component needs.

## Modules

| Module | What it holds |
| --- | --- |
| `schemas_novous_steps.py` | The data each side passes: `StepInput`, `StepOutput`, `ToolResult`, `ToolSpec`, `ToolCall`, `Verdict` and `BridgeRun`. It also holds the error policy `POLICY`. |
| `logic_novous_steps.py` | The functions, in three sections:<br>• **toolspec**: reads what a tool promises from its signature and docstring: allowed values (`source: wikipedia (…), wikidata (…)`) and the return shape (`Returns JSON: {query, results: [{title, url}], error?}`);<br>• **checks**: three deterministic checks, each returning a `Verdict`: `check_input` (the arguments match the docstring), `check_output` (the output matches the documented shape), `check_claims` (a model's quotes, links and numbers are in the real output);<br>• **bridge**: the micro agent ↔ Python exchange (`run_micro_tool`) and Python steps under the policy (`run_step`). |
| `interface_novous_steps.py` | The only entry point. |
| `steps/` | Built-in pipeline steps: Check citations, Build references, and their shared citation code (`citations.py`); Build topic plan (`build_topic_plan.py`), Topic Explorer's last step. |

## The bridge: a micro agent and Python

The micro agent sends only two JSON messages. Each is forced by a JSON schema:

```
{"tool": "<name>", "args": {...}}          run this tool
{"answer": "...", "quotes": ["..."]}       my answer, and the exact words of the result it rests on
```

Python replies with one message shape:

```
{"status": "pass" | "fail", "problems": [...], "result": "<tool output, capped>"}
```

`run_micro_tool(task, specs, ask, call_tool)` runs these steps in order:

1. Ask for a tool call.
2. Check its input.
3. Call the tool.
4. Check the output.
5. Ask for the answer.
6. Check the answer's claims.

When a check fails, its problems go back to the micro agent and it tries again. The result is a `BridgeRun`: a verdict, the answer, the tool call and a trace of every step.

Novous's side is `StepsHost` in `orchestration/logic_orchestration.py`. It provides:
- `ask`: an Ollama call with a JSON schema;
- `call_tool`: the tool catalog;
- `spec`: a tool's docstring and signature.

To try the bridge, send a request to `POST /api/orchestration/micro/tool-check` with a body like `{"task": "...", "tools": ["factual_lookup"], "model": "optional"}`.

## Error policy, in one place for now

`schemas_novous_steps.POLICY = {"attempts": 2, "on_exhausted": "error"}`

- **`fail`**: a check found problems that another attempt may fix.
- **`error`**: every attempt failed, or something broke, such as bad JSON or a tool or step that raised.
- **A Python step** that raises is retried. A step that returns `ok=False` is not retried: the work failed, and the squad's own loop sends it back.

Later, the micro agents component will pass its own policy for each micro agent or script.

## Other users of the checks

- **Micro agents:** a checker's quotes go through `check_claims`, and an editor's text through `new_facts`, which
  refuses links and numbers that the original and its evidence lack.
- **The Research Squad's check tools** (`tools/research_checks.py`) compare titles and quotes with
  `normalise` and refuse numbers in a note that its source lacks with `new_facts`.
- **The Research Squad's report:** its Report Writer is the editor named by the pipeline's `report_micro`, so
  `new_facts` keeps it from adding a link or number that the subtopic's notes lack.

## The rule: standalone

Modules here import only the Python standard library and each other, never Novous code. `Novous5-misc/tests/test_novous_steps.py` checks the whole package. This means the package, the squad folders and a small host can later be copied out as a standalone system.

## Adding a pipeline step

1. Add a module in `steps/` that defines:
   - `STEP_ID` and `NAME`;
   - `ROLE`, the line the Lead reads;
   - `SUMMARY`, the line the builder shows;
   - `KIND`, either `"check"` or `"rewrite"`;
   - `run(step: StepInput) -> StepOutput`.

   It imports the contract with `from ..schemas_novous_steps import …`.
2. Optionally, add `brief(tool_results)` and `BRIEF_TITLE`, and `PROBLEMS_TITLE`.
3. Register the step in `STEPS` in `interface_novous_steps.py`.
4. Add the step to `NOVOUS_STEPS` in `frontend/static/js/squads/pipeline_model.js`, so it can be added from the builder.

The builder's **View Python code** button shows the step's module and every package module it imports.

## Tests

- `Novous5-misc/tests/test_novous_steps.py`: the citation steps and the standalone rule.
- `Novous5-misc/tests/test_novous_steps_bridge.py`: the docstring reader, the checks, the bridge, the policy and the route.
- `tests/test_research_pipeline.py`: the Research Squad's check tools, including quotes and numbers.
- `tests/test_topic_explorer.py`: Build topic plan (the plan from accepted results only, the exact calls, the suggested
  URLs, the rework message, the brief and the head's size), with Topic Explorer's tools, checker and graph.
