# Skills: table of contents

Written by Novous from the skill files (`squad_skills.write_toc`); do not edit it by hand.

20 skills in 7 sections. Each skill is one `.md` file in this folder (title, description, section, scripts, roles, "## How to run") and one folder `scripts-skills/<section>/<skill>/` with its `scripts/`, `assets/` (the library code the commands build from) and `tests/`. See [README.md](README.md) for how to write one.

An agent gets a skill by listing its name under `skills:`; Novous injects a `# Skill: <name>` block into its prompt and the agent runs `run_skill {"skill": "<name>", "command": "<command>", "args": {...}}`.

Sections: [Apps](#apps), [Documents](#documents), [Project](#project), [Python environment](#python-env), [Web build](#web-build), [Web design](#web-design), [Checks (anti-hallucination)](#checks).

<a id="apps"></a>

## Apps (`apps`)

Desktop apps built from tested examples.

| Skill | What it does | Who may use it | Commands | Scripts | Assets |
| --- | --- | --- | --- | --- | --- |
| [pywebview-webpage](pywebview-webpage.md) | Builds a desktop window that shows a web page with the given text, from a tested pywebview example, and checks the page really shows it. | agent, subagent, micro | `build_webpage`, `check_webpage` | [scripts/webpage.py](scripts-skills/apps/pywebview-webpage/scripts/webpage.py) | [assets/example/](scripts-skills/apps/pywebview-webpage/assets/example/) |

<a id="documents"></a>

## Documents (`documents`)

Reports and other documents built from the run's files.

| Skill | What it does | Who may use it | Commands | Scripts | Assets |
| --- | --- | --- | --- | --- | --- |
| [markdown-report](markdown-report.md) | Builds report.md from the run's Markdown assets and checks that its required sections are there. | agent, subagent, micro | `build_report`, `check_sections` | [scripts/report.py](scripts-skills/documents/markdown-report/scripts/report.py) | none |
| [research-query-rephrase](research-query-rephrase.md) | Records one distinct search query proposed for a research retry. | micro | `rephrase_query` | [scripts/rephrase.py](scripts-skills/documents/research-query-rephrase/scripts/rephrase.py) | none |

<a id="project"></a>

## Project (`project`)

Start a project: its folder, project.json and the files it begins with.

| Skill | What it does | Who may use it | Commands | Scripts | Assets |
| --- | --- | --- | --- | --- | --- |
| [filesystem-organization](filesystem-organization.md) | Creates a webpage project's folders and project.json in the confirmed project folder, never touching files already there. | agent, subagent, micro | `create_structure` | [scripts/structure.py](scripts-skills/project/filesystem-organization/scripts/structure.py) | [assets/](scripts-skills/project/filesystem-organization/assets/) |
| [project-assets](project-assets.md) | Lists the run's assets, copies assets or template files into the output folder, and checks required files. | subagent | `list_assets`, `copy_assets`, `check_required`, `copy_templates` | [scripts/assets.py](scripts-skills/project/project-assets/scripts/assets.py) | [assets/python-starter/](scripts-skills/project/project-assets/assets/python-starter/)<br>[assets/readme/](scripts-skills/project/project-assets/assets/readme/) |
| [project-setup](project-setup.md) | Starts a project in the run's project folder, with project.json for its name and requirements.txt for the Python packages it needs. | agent, subagent, micro | `start_project`, `check_project` | [scripts/project.py](scripts-skills/project/project-setup/scripts/project.py) | none |

<a id="python-env"></a>

## Python environment (`python-env`)

The project's own .venv and the packages it needs.

| Skill | What it does | Who may use it | Commands | Scripts | Assets |
| --- | --- | --- | --- | --- | --- |
| [python-venv](python-venv.md) | Creates the project's own Python virtual environment, .venv, inside the run's project folder. | agent, subagent, micro | `create_venv` | [scripts/venv.py](scripts-skills/python-env/python-venv/scripts/venv.py) | none |
| [pywebview-install](pywebview-install.md) | Install pywebview cleanly in a Python environment and verify that the platform webview backend imports properly. | agent, subagent, micro | `verify_pywebview` | [scripts/pywebview_check.py](scripts-skills/python-env/pywebview-install/scripts/pywebview_check.py) | none |
| [requirements](requirements.md) | Installs and verifies whatever the project's requirements.txt lists, in the project's .venv, and adds checked packages to that list. | agent, subagent, micro | `add_requirements`, `install_requirements`, `verify_requirements` | [scripts/requirements.py](scripts-skills/python-env/requirements/scripts/requirements.py) | none |

<a id="web-build"></a>

## Web build (`web-build`)

Build a page's HTML, CSS and JavaScript from tested libraries (their assets are the example code the squads build from).

| Skill | What it does | Who may use it | Commands | Scripts | Assets |
| --- | --- | --- | --- | --- | --- |
| [css-design-library](css-design-library.md) | Writes the page's stylesheets from the design spec with a tested CSS library - tokens for light and dark themes, a responsive layout per layout pattern and styles per component. | agent, subagent, micro | `build_base_css`, `build_component_css` | [scripts/css_build.py](scripts-skills/web-build/css-design-library/scripts/css_build.py) | [assets/components/](scripts-skills/web-build/css-design-library/assets/components/)<br>[assets/css-theme-examples/](scripts-skills/web-build/css-design-library/assets/css-theme-examples/)<br>[assets/responsive-layouts/](scripts-skills/web-build/css-design-library/assets/responsive-layouts/) |
| [html-components](html-components.md) | Builds the page's HTML from the design spec and the content, with a tested library of semantic page shells and components; every text is escaped. | agent, subagent, micro | `build_structure`, `build_components` | [scripts/html_build.py](scripts-skills/web-build/html-components/scripts/html_build.py) | [assets/components/](scripts-skills/web-build/html-components/assets/components/)<br>[assets/semantic-html/](scripts-skills/web-build/html-components/assets/semantic-html/) |
| [javascript-development](javascript-development.md) | Writes the page's scripts from the design spec with a tested library - DOM helpers that start each behaviour, and only the behaviours the page needs. | agent, subagent, micro | `build_core_js`, `build_behaviours` | [scripts/js_build.py](scripts-skills/web-build/javascript-development/scripts/js_build.py) | [assets/dom-manipulation/](scripts-skills/web-build/javascript-development/assets/dom-manipulation/)<br>[assets/event-handling/](scripts-skills/web-build/javascript-development/assets/event-handling/) |

<a id="web-design"></a>

## Web design (`web-design`)

Choose and plan the design of a page: page type, profile, layout and design spec.

| Skill | What it does | Who may use it | Commands | Scripts | Assets |
| --- | --- | --- | --- | --- | --- |
| [design-profiles](design-profiles.md) | Records the page type the user chose (dashboard, storybook, landing, admin, magazine or e-commerce) and expands its design profile into the project's full design. | agent, subagent, micro | `select_profile`, `apply_profile` | [scripts/profiles.py](scripts-skills/web-design/design-profiles/scripts/profiles.py) | [assets/profiles/](scripts-skills/web-design/design-profiles/assets/profiles/)<br>[assets/web-design-patterns/](scripts-skills/web-design/design-profiles/assets/web-design-patterns/) |
| [ui-ux-design-patterns](ui-ux-design-patterns.md) | Reads the page's content (HTML/CSS, Markdown, text, CSV, JSON, images) into one content model, then plans the page as a design specification. | agent, subagent, micro | `analyze_content`, `contrast`, `plan_layout` | [scripts/content.py](scripts-skills/web-design/ui-ux-design-patterns/scripts/content.py)<br>[scripts/layout.py](scripts-skills/web-design/ui-ux-design-patterns/scripts/layout.py) | [assets/css-architecture/](scripts-skills/web-design/ui-ux-design-patterns/assets/css-architecture/)<br>[assets/html-architecture/](scripts-skills/web-design/ui-ux-design-patterns/assets/html-architecture/)<br>[assets/starter-content/](scripts-skills/web-design/ui-ux-design-patterns/assets/starter-content/)<br>[assets/ui-ux-design-patterns/](scripts-skills/web-design/ui-ux-design-patterns/assets/ui-ux-design-patterns/) |

<a id="checks"></a>

## Checks (anti-hallucination) (`checks`)

Python that verifies what an agent or squad claims against the real files: each check prints PASS only when the work really is there.

| Skill | What it does | Who may use it | Commands | Scripts | Assets |
| --- | --- | --- | --- | --- | --- |
| [css-validation](css-validation.md) | Checks the page's stylesheets against the design spec, statically and in a headless browser at phone, tablet and desktop widths. | micro | `check_css` | [scripts/check.py](scripts-skills/checks/css-validation/scripts/check.py) | none |
| [design-classification](design-classification.md) | Checks that the project's design is the page type the user chose - the recorded answer, project.json and the full design profile all agree, and the profile has everything that type needs. | micro | `check_classification` | [scripts/check.py](scripts-skills/checks/design-classification/scripts/check.py) | [assets/](scripts-skills/checks/design-classification/assets/) |
| [design-specification](design-specification.md) | Checks the design spec before anything is built - every content block placed once in an allowed component and region, complete tokens with readable contrast, ordered breakpoints and every behaviour the components need - and notes when the content fits another page type better. | micro | `check_spec` | [scripts/check.py](scripts-skills/checks/design-specification/scripts/check.py) | [assets/](scripts-skills/checks/design-specification/assets/) |
| [html-validation](html-validation.md) | Checks the built page against web standards, accessibility rules, the design spec's file plan and the content - every text of the content must be on the page. | micro | `check_html` | [scripts/check.py](scripts-skills/checks/html-validation/scripts/check.py) | none |
| [javascript-validation](javascript-validation.md) | Checks the page's scripts - syntax with Node, then every behaviour the spec needs is worked by hand in a headless browser - and saves desktop and mobile previews. | micro | `check_js` | [scripts/check.py](scripts-skills/checks/javascript-validation/scripts/check.py) | [assets/criteria/](scripts-skills/checks/javascript-validation/assets/criteria/) |
| [python-project](python-project.md) | Compiles every Python file in the output folder and runs the project's unit tests. | subagent | `compile_all`, `run_tests` | [scripts/python_checks.py](scripts-skills/checks/python-project/scripts/python_checks.py) | none |

## Guards in Novous (not skills)

The Python in Novous itself that stops agents and squads from reporting work that did not happen:

- `squad_skills/logic_squad_skills.py`: check_call: a skill call is refused unless the skill and the command were injected into the agent's prompt; reply_problems: a RESULT line no command printed fails the reply.
- `squad_skills/logic_squad_skills.py`: read_result: PASS only when the first line is RESULT: PASS, the exit code is 0 and it did not time out; the agent's words never decide the status.
- `orchestration/logic_orchestration.py`: require_tool_call and required_commands: a reply that came before the agent's tools or required commands ran is retried, then discarded.
- `novous_steps/`: Each step is checked in Python: try twice, then an error (POLICY).
- `micro_agents/`: Testers run check commands from the checks section; any command that is not PASS fails them.
