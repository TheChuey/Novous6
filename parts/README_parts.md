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
| `schemas_parts.py` | `PartDefinition` (the fields `agent.yaml` declares), `Contract`, `Limits`, `Tolerance`, `ReliabilityBar` |
| `blocks.py` | the shared blocks: `options`, `check_choices`, `assemble_from_picks` |
| `modes.py` | per-mode checks and assemblers (`pick`, `label`, `list`, `write`, `command`) |
| `logic_parts.py` | `load_part`, `run_part`, `PartTask`, `PartContext`, `PartResult`, `contracts`, `is_part` |
| `interface_parts.py` | the public API (import from here) |

## The agent package

One part is one folder, `library/agents/<id>/`:

```
agent.yaml       objective, mode, input/output contracts, options, output_line, exit, labels/min_items/
                 max_items/anchor (by mode), tools, skills, limits, tolerance, reliability_bar
prepare.py       prepare(task, context) -> PreparedOptions           # build the numbered/lettered options
assemble.py      assemble(options, accepted, context) -> deliverable # optional; the mode default is used when absent
check.py         check(accepted, context, options) -> list[str]      # optional extra checks (the mode check always runs)
cases/           recorded diagnostic cases: normal, missing-input, tool-error / misleading-evidence, invalid-reply
README_<id>.md   one job, what it needs, what it returns, the model's one choice, the cases
```

`agent.yaml` is **not** a part unless it declares both `options` and `exit`. `prepare`/`assemble`/`check`
are `"<module>:<func>"` references into the folder; `assemble` is optional (the mode default builds the
deliverable when there is no `assemble.py`). The readme is named `README_<id>.md`, e.g. `README_page-reader.md`.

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
not a crash), or `error` (a check never passed, a limit was hit, or prepare/assemble/the model turn
raised). The **small limits** are enforced here: `limits.max_tool_rounds` caps the tool calls a part may
make (through `PartContext.tool`), `limits.timeout_s` is a per-task deadline checked between steps, and a
correctable check failure costs one cheap retry (`limits.retries`), never a long correction loop.

## Modes

`run_part` dispatches on `agent.yaml`'s `mode`. Every mode has the named exit `NONE <why>` and returns the
same result shape, so one runner drives every kind of agent:

| Mode | Fixed line | Code check | Jobs |
| --- | --- | --- | --- |
| `pick` | `PICK <group> <letter>` / `SKIP` / `NONE` | the pick is a real prepared option | Find, Read |
| `label` | `LABEL <name>` / `NONE` | the name is one of the allowed `labels` | Judge |
| `list` | one item per line / `NONE` | count in `[min_items, max_items]`; each keeps the `anchor` if set | Query/Question writers |
| `write` | prose / `NONE` | `new_facts` empty — no invented link or number | Note/Section writers |
| `command` | `RUN <command> <choice>` / `NONE` | a listed command ran and returned `RESULT: PASS` | Build |

## Checks: strict evidence, tunable layout

Each mode check has two layers. The **evidence layer** is strict and always on — it stops the model
inventing a quote, URL, number, label or fact, and has no loosening knob. The **layout layer** is tunable
per agent through `agent.yaml`'s `tolerance` (case, whitespace, line prefixes, `label_aliases`, a bounded
`fuzzy_quote`), so a correct answer in unusual wording is accepted rather than falsely rejected. The knobs
are capped in code, so widening layout can never switch off the evidence layer. When a case is a *false
reject*, widen a `tolerance` knob or give better options — never lengthen the prompt.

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
