# Parts (Novus7)

A **part** is one agent built from a single frame: code prepares a closed set of options, a model picks
from them with a fixed line, code checks the line, and code assembles the deliverable. The design is in
[Novus7/](../Novus7/) (v1 rules, v2 anatomy, v3 agent package + matrix). This pillar is the runtime that
makes a part testable alone, reusable across squads, and free of per-squad prepare/assemble code — the
three costs the Novus7 docs name.

## One rule

**Code decides anything with one right answer; the model only chooses from options code prepared, and
replies with a fixed line code checks and assembles.** The model never writes a quote, URL, title or
number itself.

## The pieces

| File | What it holds |
| --- | --- |
| `schemas_parts.py` | `PartDefinition` (the fields `agent.yaml` declares), `Contract`, `Limits`, `ReliabilityBar` |
| `blocks.py` | the three shared blocks: `options`, `check_choices`, `assemble_from_picks` |
| `logic_parts.py` | `load_part`, `run_part`, `PartTask`, `PartContext`, `PartResult`, `contracts`, `is_part` |
| `interface_parts.py` | the public API (import from here) |

## The agent package

One part is one folder, `library/agents/<id>/`:

```
agent.yaml   objective, model, limits, tools, skills, input/output contracts, options, output_line, exit, reliability_bar
prepare.py   prepare(task, context) -> PreparedOptions          # build the numbered/lettered options
assemble.py  assemble(options, accepted, context) -> deliverable # build the result from accepted picks
check.py     check(accepted, context, options) -> list[str]      # optional extra checks (check_choices always runs)
cases/       diagnostic cases with recorded tool results: normal, missing-input, tool-error, misleading-evidence
README.md    one job, what it needs, what it returns, known limits
```

`agent.yaml` is **not** a part unless it declares both `options` and `exit`. `prepare`/`assemble`/`check`
are `"<module>:<func>"` references into the folder.

## run_part

```python
from parts import load_part, run_part, PartTask, PartContext

part = load_part("page-reader")
task = PartTask(question="What is the incubation period?", input={"url": "https://who.int/..."})
context = PartContext(ask=my_model_turn, run_tool=my_tool_dispatch)
result = run_part(part, task, context)   # PartResult(status, deliverable, accepted, problems, ...)
```

- `ask(system, user) -> str` runs the model turn and returns its raw fixed lines.
- `run_tool(name, args) -> str` dispatches a tool call — to the live tool in a run, or to recorded
  evidence in Agent Diagnostics. Because the same `prepare` runs both ways, a diagnostic and a live run
  give the same options (this closes lesson 36).

`run_part` ends with a status in a closed set: `success`, `nothing_found` (the part's named exit — a gap,
not a crash), or `error` (a check never passed, or prepare/assemble/the model turn raised). A correctable
check failure costs one cheap retry (`limits.retries`), never a long correction loop.

## Fixed lines

The model replies only with:

```
PICK <group id> <letter>     a passage that answers the question
SKIP <group id> <why>        a group that does not
NONE <why>                   nothing fits (the named exit)
```

`check_choices` accepts these against the prepared options or names each problem; `assemble_from_picks`
then pulls every quote/URL/title/page from the options, so the model's own words never reach the result.

## Contracts

Each part declares an `input_contract` and `output_contract` (a `kind` tag such as `url`, `passages`,
`note`). The Lead and the Manager refuse a handoff where a producer's output does not satisfy the next
consumer's input (`parts.contracts(id)`), instead of letting a model paper over the mismatch.
