# Skills

A **skill** is fixed Python that an agent runs as commands with the `run_skill` tool. The agent never writes,
copies or sees the code, and Python reads each command's verdict from the first line it prints. This is what
made the squads work: a local model cannot write the app, but it reliably runs one fixed command written into
its own prompt.

**[TOC.md](TOC.md)** lists every skill by section, with its commands, scripts and asset folders. Novous writes
it from the skill files, so it is always up to date; never edit it by hand.

## Layout

```
library/skills/
  TOC.md                        the table of contents (written by Novous)
  README.md                     this file
  <name>.md                     one file per skill: the list of skills
  scripts-skills/
    <section>/                  web-build, python-env, checks... (SECTION.md: "# Title" + one paragraph)
      <name>/
        scripts/                the commands: the public top-level functions of these .py files
        assets/                 files the scripts use: the library code the squads build from
        tests/cases.json        test cases, plus the folders they copy in
        input/  output/         working folders, filled on every call (run data, ignored by git)
```

**Sections** group the scripts by what they are for, so the code is easy to find and update. For example, the
CSS the squads build pages with is in `scripts-skills/web-build/css-design-library/assets/components/`.
**`checks/`** holds the anti-hallucination scripts: they verify what an agent or a squad claims against the
real files, and print PASS only when the work really is there.

## Write a skill

A skill that just runs Python needs one `.md` and one `.py`.

`library/skills/hello.md`:

```markdown
---
title: Hello
description: Writes hello.txt with a greeting into the run's output folder.
section: documents
scripts: [scripts/hello.py]
roles: [agent, subagent, micro]
---
## How to run
Run hello once with the name the task gives. If the result is BLOCKED, report its RESULT line and stop.
```

`library/skills/scripts-skills/documents/hello/scripts/hello.py`:

```python
import os
from pathlib import Path


def hello(name, overwrite="no"):
    """Write hello.txt with "Hello, <name>!" into the output folder."""
    if not str(name).strip():
        print("RESULT: BLOCKED hello: no name was given")
        return
    path = Path(os.environ.get("NOVOUS_OUTPUT_DIR") or Path.cwd()) / "hello.txt"
    path.write_text(f"Hello, {name}!\n", encoding="utf-8")
    print(f"RESULT: PASS hello: wrote {path.name}")
```

The rules:

- **The `.md` frontmatter:**
  - `title`, `description`, `section` (a folder under `scripts-skills/`), `scripts` and `roles` are required;
  - `works_in` and `timeout_s` are optional.
- **`roles`** says who may use the skill: `agent` (Markdown agents), `subagent` (squad sub-agents, YAML) and
  `micro` (micro agents).
- **`works_in`:**
  - `copy` (the default) runs the command in the skill's `output/`, on a copy of the run's work, and copies
    what it writes back;
  - `output-folder` runs it in the run's folder itself, for work that cannot be copied, such as a `.venv`.
- **`timeout_s`** is the command's time limit in seconds (default 60, at most 480).
- **`## How to run`** (optional) is put into the agent's prompt. `## How it works` (optional) is for people.
- **Every public function is a command.** Its parameters are the command's arguments, and the first line of its
  docstring is its summary. Command names must be unique within a skill. Helpers start with `_`.
- **The first printed line must be `RESULT: PASS <command>: ...` or `RESULT: BLOCKED <command>: ...`.** Anything
  else, a crash or a timeout is ERROR.
- **Novous sets three environment variables:**
  - `NOVOUS_OUTPUT_DIR` is where to write;
  - `NOVOUS_INPUT_DIR` is the run's assets, read-only, and empty when there are none;
  - `NOVOUS_SKILL_DIR` is the skill's folder, with its `assets/`.

  Never ask the agent for a folder.
- **`tests/cases.json`** is a list of `{"name", "command", "args"?, "input"?, "output"?, "expect": {"status",
  "output_contains"?, "files"?}}`. **Test** in the Inventory runs the cases in throwaway folders.

## Give an agent a skill

List the skill's name under `skills:`:

- in a sub-agent's `.yaml` (or tick it in **Squad Developer → Skills**);
- in a Markdown agent's frontmatter;
- in a micro agent's YAML, with its `commands:`.

```yaml
skills:
  - design-profiles
required_commands:
  - select_profile
```

When the agent is loaded, Novous injects one block per skill into its prompt:

```
# Skill: design-profiles
Records the page type the user chose ...
File: ...\library\skills\design-profiles.md
Tool: run_skill
Parameters:
- skill (required): design-profiles
- command (required): select_profile | apply_profile
- args: JSON object with the command's arguments (leave it out when it takes none)
Commands:
- select_profile(page_type, overwrite='no'): Record the page type the user chose ...
  run_skill {"skill": "design-profiles", "command": "select_profile", "args": {"page_type": "<page_type>"}}
How to run:
Run select_profile with the exact answer the user gave ...
```

## How Novous keeps agents honest with skills

- **Only injected skills run.** Novous records which skills and commands it injected into each agent's
  prompt. A `run_skill` call for any other skill or command is refused with ERROR before anything runs.
- **Python decides the status from the command's own first line**, never from the agent's words.
- **Invented results fail the task:**
  - a reply that quotes a RESULT line no command printed fails it;
  - so does a reply that names a skill command the agent was never given.
- **`required_commands` must really run.** A reply that came before them is retried once with the exact
  call, then discarded.
- **The Lead sees the evidence.** Under every result it sees which skills were injected and each command's
  real RESULT line.
- **Micro testers run commands from `checks/`.** Any command that is not PASS fails them.
