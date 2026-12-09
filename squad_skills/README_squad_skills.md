# Skills (the `squad_skills` component)

A **skill** is fixed Python that an agent runs as commands with the `run_skill` tool. The agent never writes,
copies or sees the code. How to write one, and the layout of the library, are in
**`library/skills/README.md`**. Every skill is listed in **`library/skills/TOC.md`**, which `write_toc` writes.

Skills are built on what the Flask squad showed (`app_documentation/FLASK_SQUAD_LEARNINGS.md`):

- the local model could not write the app;
- it reliably ran one fixed command that was written into its own prompt;
- checking became possible once every command printed `RESULT: PASS` or `RESULT: BLOCKED` on its first line.

Other components import **`squad_skills.interface_squad_skills`** and nothing else. The component imports only the standard library and
PyYAML.

## The library

```
library/skills/<name>.md                          the skill: title, description, section, scripts, roles, "## How to run"
library/skills/scripts-skills/<section>/<name>/   scripts/, assets/, tests/cases.json, input/, output/
```

A skill's id is its name, for example `design-profiles`. `roles` says who may use it:

- `agent`: Markdown agents;
- `subagent`: squad sub-agents;
- `micro`: micro agents.

A Lead has no tools, so it never has skills.

## Modules

| Module | What it holds |
| --- | --- |
| `schemas_squad_skills.py` | The data (`Skill`, `Section`, `Command`, `Folders`, `SkillCall`, `SkillResult`), the statuses, the roles and the RESULT line pattern. |
| `logic_squad_skills.py` | The functions, in five sections:<br>• **library**: loads `<name>.md` (frontmatter checks; "How to run" / "How it works"; commands read from the scripts with `ast`, never imported; duplicate command names; `scan` by section and `orphan_folders`);<br>• **toc**: `toc_text` / `write_toc`: `TOC.md`, grouped by section, with the checks section and the guards in Novous last;<br>• **checks**: `check_call(skills, skill, command, args, shown)` (the agent's own skill, injected into its prompt, a real command, its arguments, no `<placeholder>` left) and `reply_problems(reply, printed, shown)` (RESULT lines no command printed, or that name a command never injected);<br>• **runner**: `run_staged` (through the skill's `input/` and `output/`) or `run_in_place` (`works_in: output-folder`), `build_call` (the code that runs it), `read_result` (the status rule), `run_staged_in` (staged in given working folders, used by `skill_verifier`);<br>• **prompt**: `prompt_section` (the `# Skill: <name>` blocks injected into an agent's prompt), `shown` (exactly what it injects), `call_text` (one exact call). |
| `interface_squad_skills.py` | The only entry point. `find` (by role; an old `<kind>/<category>/<name>` id still resolves to `<name>`), `find_command` and `command_problems` ("name" or "<skill>:name"). |
| `logic_destination.py`, `scripts/` | The windows a run or a member opens: output folder, assets path, project folder, a choice. `logic_destination.py` is standard library only: `scripts/choose_destination.py` loads it by path. |

## How a call runs

1. **The agent's prompt is built.**
   - `SkillsHost.apply_to_profile` keeps the skills listed under `skills:` that the agent's role may use, adds the
     pinned `run_skill` tool and appends the `## Skills` section.
   - It records exactly what it injected, `{skill: [commands]}`, on the profile (`injected_skills`) and in
     `SkillsHost.shown_for(agent)`.
   - Micro agents get only their own commands (`micro_skill_prompt`).
2. **The agent calls** `run_skill {"skill": "design-profiles", "command": "select_profile", "args": {...}}`.
3. **Python checks the call** with `check_call`, against the skills **injected into this agent's prompt**. A skill
   or command that was not injected, a wrong argument or a placeholder returns `status: ERROR` with the reason,
   and nothing runs.
4. **The command runs in CodeBuilder's own process**, with the skill's `timeout_s`:
   - in the skill's `output/`, filled with a copy of the run's work;
   - `input/` holds a copy of the run's assets;
   - with `NOVOUS_OUTPUT_DIR`, `NOVOUS_INPUT_DIR` and `NOVOUS_SKILL_DIR` set.

   A `works_in: output-folder` skill runs in the run's folder itself; Novous refuses its own folder and the
   skills library.
5. **Results are copied back.** What the command added or changed is copied to the run's output folder, and
   nothing there is deleted.
6. **Python reads the status:**
   - **PASS** only when the first line is `RESULT: PASS`, the exit code is 0 and it did not time out;
   - **BLOCKED** when the first line is `RESULT: BLOCKED`;
   - **ERROR** otherwise.

## In a Lead squad run

- **Two windows at the start** ask for the output folder and the assets path. Alternatively, a member opens
  the project-folder, assets-folder or choice window in its own turn (`choose_project_folder`,
  `choose_assets_folder`, `ask_user_choice`).
- **Skill results.** Under each result the Lead sees the skills injected into the member's prompt and each
  command's own RESULT line.
- **Invented results fail the task** (`MemberMisreportedSkill`): a reply that quotes a RESULT line no command
  printed in that task, or that names a skill command the member was never given.
- **`required_commands`** must run. A reply that came before them gets one retry with the exact call, then
  `RequiredCommandNotRun`.
- **Micro agents** run their commands through `SkillsHost.run_for_micro`, checked against their own injected
  commands and recorded as tool evidence by `micro:<id>`.

## Routes

- `GET /api/skills`: the sections with their skills, and `TOC.md`, brought up to date.
- `GET /api/skills/{name}`: one skill, with the `# Skill` block an agent gets.
- `GET /api/skills/{name}/code`: the `.md`, the test cases and the scripts (**View skill**).
- `POST /api/skills/{name}/test` (running a skill's `tests/cases.json`) moved to the `skill_verifier` component.
- `GET /api/skill-paths/{squad_id}`: the folders the squad's last run used.

## Tests

The tests live outside the app, in `Novous5-misc/tests`:
- `test_squad_skills.py`: the component alone, including `TOC.md` being up to date.
- `test_squad_skills_runtime.py`: every skill's cases through real CodeBuilder; `run_skill`, the injected
  check and the routes; scripted Lead runs.
- `test_project_folder_and_required_commands.py`, `test_run_windows.py`,
  `test_webpage_skills.py`, `test_pipeline_model.mjs`.
