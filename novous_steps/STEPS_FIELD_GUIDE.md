# Steps field guide — the Novous steps, in plain words

A companion to the parts guide ([library/agents/PARTS_FIELD_GUIDE.md](../library/agents/PARTS_FIELD_GUIDE.md)).
Where a **part** is a worker that uses the LLM to make one choice, a **step** is a fixed machine the app
already ships. Steps are the plumbing a squad's Lead can line up around its thinking agents.

## What a step is

A **Novous step** is a built-in pipeline stage written in **plain Python**. It is not an agent you create
by dropping a folder — it is code that lives in the app (`novous_steps/steps/` and a couple in
`orchestration/`). It does one set job: gather input, fetch context, rewrite the result, check the result,
or save it.

## How a step works

Every step is one function, `run(step_input) -> step_output`:

- **What it receives** (`StepInput`): the Lead's task text, the user's request, the **latest result so
  far** (`work_text` — what the previous agent or step produced), and **every tool result** recorded in
  the run.
- **What it returns** (`StepOutput`): `ok` (pass/fail — `False` sends the task back), a `message` the Lead
  reads, and optionally `text` — a **new version of the work** that later steps act on and `save-file`
  saves.

The standalone steps come in two formal kinds:
- **check** — judges the work and reports problems; it does **not** replace the work (later steps look
  past it to the real result).
- **rewrite** — produces a **new version** of the work that later steps build on.

## How steps interact with the LLM  — they don't

This is the key difference from a part: **a step never calls the model.** The `novous_steps` package is
pure Python and is forbidden from importing the model or the rest of the app. A step's only relationship
to the LLM is *timing*:

- **Before the agents** — a step prepares what the LLM will work on
  (e.g. `questionnaire` collects the user's answers; `rag-retriever` fetches passages from the knowledge
  base).
- **After the agents** — a step processes or inspects what the LLM produced
  (e.g. `check-citations` inspects the result; `build-references` rewrites it; `build-topic-plan`
  assembles the plan; `save-file` saves it).

So in a squad: **parts and sub-agents do the thinking (they use the model); steps are the deterministic
glue before and after them.**

## Before or after the agent?

Both — it depends on the step's role and where the Lead places it in the pipeline. The mechanism: a step
receives `work_text` = the latest result so far; a **before** step runs when there is none yet and
produces the material, a **after** step runs on the agent's output.

- **Input steps run BEFORE the agent** (they build what the LLM reads): `questionnaire`, `rag-retriever`.
- **Check / rewrite / output steps run AFTER the agent** (they act on what it produced):
  `check-citations`, `build-references`, `build-topic-plan`, `save-file`.

### A worked pipeline

Say the Lead lines up `questionnaire → rag-retriever → [writer agent] → check-citations → build-references → save-file`:

1. **questionnaire** *(step, before)* — pops up questions to the **user**, returns their answers. No LLM.
2. **rag-retriever** *(step, before)* — searches the knowledge base with the task text, returns the
   matching passages. No LLM. Now real source material is waiting.
3. **writer agent** *(the LLM's turn)* — the part/sub-agent reads what steps 1–2 produced and does its one
   job. **This is the only LLM step.**
4. **check-citations** *(step, after)* — does every citation trace to a DOI/URL a tool really returned?
   If not it returns `ok = False`, and **the Lead sends the agent back to fix it**. No LLM.
5. **build-references** *(step, after)* — rewrites the REFERENCES list in exact APA 7 from the tools'
   real sources, replacing the agent's version. No LLM.
6. **save-file** *(step, after)* — saves the final result as a dated `.txt`. No LLM.

The LLM performs its task at step 3; steps 1–2 set it up and steps 4–6 verify and finish.

## How steps help agents

1. **Feed the agent clean, real input** — `questionnaire`, `rag-retriever`. The model works from facts the
   app fetched, not from guesses.
2. **Do the deterministic one-right-answer work** — `build-references` (exact formatting),
   `build-topic-plan` (assembling the plan). That stays in code, out of the model's hands.
3. **Catch the model's mistakes and force a redo** — `check-citations` fails the task when a citation is
   fabricated, so the Lead sends the agent back. This is how a step *guards* an agent.
4. **Finish the job reliably** — `save-file` always saves the same way.
5. **Keep the agent's job small** — because steps handle input, formatting, checking and saving, the LLM
   is left with just the judgment call. A smaller job is a more reliable agent.

In one line: **steps surround the agent — setting it up beforehand, and verifying/finishing its work
afterward — so the LLM only has to do the one thing it's good at.**

## The inventory of steps

| Step | Role | What it does (all in code) | Uses the LLM? |
| --- | --- | --- | --- |
| **questionnaire** | input | Pops up the questions you write (one per line) to the **user** and returns their answers. | No — it asks the user, not the model. |
| **rag-retriever** | input | Searches the knowledge base using your task text as the query and returns the matching passages. | No — a mechanical search. |
| **build-topic-plan** | rewrite | Builds the TOPIC PLAN from this run's accepted breakdown and source choices. Topic Explorer's last step (it plans; it never searches). | No. |
| **build-references** | rewrite | Rewrites the result's REFERENCES list in code (APA 7) from the sources the tools actually returned. | No. |
| **check-citations** | check | Checks that every reference in the result carries a DOI or URL a tool really returned, and flags the ones that don't. | No. |
| **save-file** | output | Saves the previous step's full result as a `.txt`, named from the user's request and today's date. | No. |

*(Formal `KIND`: `build-references` and `build-topic-plan` are `rewrite`; `check-citations` is `check`.
`questionnaire`, `rag-retriever` and `save-file` are built-in programmatic steps in `orchestration/`.)*

## Part vs step, at a glance

| | **Part** | **Step** |
| --- | --- | --- |
| What it is | a one-job agent | a fixed pipeline stage |
| Uses the LLM? | yes — for one choice | no — plain code |
| Where it lives | `library/agents/<id>/` (data you add) | `novous_steps/steps/` + a few in `orchestration/` (app code) |
| Add a new one by… | dropping a folder | writing a new step module and registering it |
| Role in a squad | does the thinking | the plumbing before/after the thinking |

## Adding a step (for reference)

Unlike a part, you can't add a step by dropping a folder — it's code. A new step module in
`novous_steps/steps/` defines `STEP_ID`, `NAME`, `ROLE`, `SUMMARY`, `KIND` (`check` or `rewrite`) and
`run(step) -> StepOutput`, is registered in `STEPS` in `interface_novous_steps.py`, and is listed in
`frontend/static/js/squads/pipeline_model.js` so the builder can offer it. See
[README_novous_steps.md](README_novous_steps.md).
