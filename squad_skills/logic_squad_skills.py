"""Squad skills logic: the functions behind ``interface_squad_skills``.

Sections (each was its own module before Novous5):

- library  find the skills: library/skills/<name>.md, each with its folder scripts-skills/<section>/<name>/.
           The commands are the public top-level functions of the scripts the .md lists; the scripts are read
           with ast and never imported here.
- toc      library/skills/TOC.md, the table of contents written from the skills themselves (never by hand).
- checks   is a call allowed, and does a reply quote only RESULT lines a command printed?
- runner   run a skill command: its working folders (input/ and output/ copies, or in place for
           works_in: output-folder), the code that calls it, and the status Python reads.
- prompt   the "# Skill: <name>" blocks Novous injects into an agent's prompt, and exactly which skills and
           commands each block showed.

Folder checks for a project destination live in ``logic_destination.py`` (standard library only, also loaded
by path from scripts/choose_destination.py). Nothing here imports Novous.
"""

from __future__ import annotations

import ast
import json
import os
import re
import shutil
import stat
import tempfile
import threading
import yaml
from pathlib import Path
from typing import Any, Callable, Iterable

from .schemas_squad_skills import BLOCKED, Command, DEFAULT_TIMEOUT_S, ERROR, Folders, MAX_TIMEOUT_S, PASS, Param, RESULT_RE, ROLES, SCRIPTS_FOLDER, Section, Skill, SkillCall, SkillResult, WORKS_IN, WORK_FOLDERS


# === library =========================================================================================

ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
FIELDS = ("title", "description", "section", "scripts", "roles", "works_in", "timeout_s")
REQUIRED = ("title", "description", "section", "scripts", "roles")
NOT_SKILLS = {"readme.md", "toc.md"}
SECTION_FILE = "SECTION.md"
CASES_FILE = ("tests", "cases.json")


def split_frontmatter(text: str) -> tuple[dict[str, Any], str, str]:
    """(frontmatter, body, problem): the YAML between the first two '---' lines, and the rest."""
    text = text.replace("\r\n", "\n").lstrip("﻿")
    if not text.startswith("---\n"):
        return {}, text, "The skill file must start with a '---' frontmatter block."
    end = text.find("\n---", 4)
    if end < 0:
        return {}, text, "The frontmatter has no closing '---' line."
    try:
        data = yaml.safe_load(text[4:end]) or {}
    except yaml.YAMLError as exc:
        return {}, text[end + 4:], f"The frontmatter is not valid YAML: {exc}"
    if not isinstance(data, dict):
        return {}, text[end + 4:], "The frontmatter must be a mapping of fields."
    return data, text[end + 4:].lstrip("\n"), ""


def sections(body: str) -> dict[str, str]:
    """The '## ' sections of a Markdown body, by lower-case heading."""
    found: dict[str, list[str]] = {}
    current = None
    for line in body.splitlines():
        if line.startswith("## "):
            current = line[3:].strip().lower()
            found[current] = []
        elif current is not None:
            found[current].append(line)
    return {name: "\n".join(lines).strip() for name, lines in found.items()}


def _default_text(node: ast.expr) -> str:
    try:
        return ast.unparse(node)
    except Exception:  # pragma: no cover - ast.unparse handles every expression node
        return "..."


def read_commands(path: Path, script: str) -> tuple[list[Command], list[str]]:
    """The public top-level functions of one script, without importing it."""
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    except SyntaxError as exc:
        return [], [f"{script} does not compile: line {exc.lineno}: {exc.msg}"]
    except (OSError, UnicodeDecodeError) as exc:
        return [], [f"{script} cannot be read: {exc}"]
    commands = []
    for node in tree.body:
        if not isinstance(node, ast.FunctionDef) or node.name.startswith("_"):
            continue
        args = node.args
        positional = args.posonlyargs + args.args
        defaults = [None] * (len(positional) - len(args.defaults)) + list(args.defaults)
        params = [Param(arg.arg, default is None, None if default is None else _default_text(default))
                  for arg, default in zip(positional, defaults)]
        params += [Param(arg.arg, default is None, None if default is None else _default_text(default))
                   for arg, default in zip(args.kwonlyargs, args.kw_defaults)]
        doc = ast.get_docstring(node) or ""
        commands.append(Command(node.name, script, tuple(params), doc.strip().splitlines()[0] if doc.strip() else "",
                                doc))
    return commands, []


def section_info(folder: Path) -> tuple[str, str]:
    """(name, description) from a section's SECTION.md: its '# ' title and the text below it."""
    name = folder.name.replace("-", " ").capitalize()
    path = folder / SECTION_FILE
    if not path.is_file():
        return name, ""
    lines = path.read_text(encoding="utf-8").replace("\r\n", "\n").strip().splitlines()
    if lines and lines[0].startswith("# "):
        name, lines = lines[0][2:].strip() or name, lines[1:]
    return name, " ".join(" ".join(lines).split())


def skill_files(root: Path) -> list[Path]:
    """The skill .md files in the root, in name order."""
    root = Path(root)
    if not root.is_dir():
        return []
    return sorted(path for path in root.glob("*.md") if path.is_file() and path.name.lower() not in NOT_SKILLS
                  and not path.name.startswith(("_", ".")))


def load_skill(md_path: Path, root: Path | None = None) -> Skill:
    """One skill, with every problem found; a skill with problems is listed but cannot run."""
    md_path = Path(md_path).resolve()
    root = Path(root).resolve() if root else md_path.parent
    ident = md_path.stem
    skill = Skill(id=ident, name=ident, section="", folder="", md_path=str(md_path), root=str(root))
    skill.markdown = md_path.read_text(encoding="utf-8")
    data, body, problem = split_frontmatter(skill.markdown)
    if problem:
        skill.problems.append(problem)
    unknown = sorted(set(data) - set(FIELDS))
    if unknown:
        skill.problems.append(f"Unknown frontmatter fields: {', '.join(unknown)} (allowed: {', '.join(FIELDS)}).")
    missing = [name for name in REQUIRED if data.get(name) in (None, "", [])] if not problem else []
    if missing:
        skill.problems.append(f"Missing frontmatter fields: {', '.join(missing)}.")
    if not ID_RE.match(ident):
        skill.problems.append(f"The file name {md_path.name!r} must be lower-case letters, digits and hyphens.")
    skill.name = " ".join(str(data.get("title") or ident).split())
    skill.description = " ".join(str(data.get("description") or "").split())
    section = str(data.get("section") or "").strip()
    if section and not ID_RE.match(section):
        skill.problems.append(f"section {section!r} must be lower-case letters, digits and hyphens.")
        section = ""
    skill.section = section
    roles = data.get("roles") or []
    roles = [roles] if isinstance(roles, str) else roles
    if not isinstance(roles, list) or not all(isinstance(role, str) for role in roles):
        roles = []
        skill.problems.append(f"roles must list who may use the skill: {', '.join(ROLES)}.")
    bad = [role for role in roles if role not in ROLES]
    if bad:
        skill.problems.append(f"roles: {', '.join(bad)} {'is' if len(bad) == 1 else 'are'} not a role "
                              f"({', '.join(ROLES)}).")
    skill.roles = [role for role in roles if role in ROLES]
    timeout = data.get("timeout_s", DEFAULT_TIMEOUT_S)
    if isinstance(timeout, bool) or not isinstance(timeout, int) or not 1 <= timeout <= MAX_TIMEOUT_S:
        skill.problems.append(f"timeout_s must be a whole number of seconds from 1 to {MAX_TIMEOUT_S}.")
    else:
        skill.timeout_s = timeout
    works_in = str(data.get("works_in") or "copy").strip()
    if works_in not in WORKS_IN:
        skill.problems.append(f"works_in must be one of {', '.join(WORKS_IN)}, not {works_in!r}.")
    else:
        skill.works_in = works_in
    parts = sections(body)
    skill.how, skill.for_agent = parts.get("how it works", ""), parts.get("how to run", "")
    if not section:
        return skill
    folder = root / SCRIPTS_FOLDER / section / ident
    skill.folder = str(folder)
    if not folder.is_dir():
        skill.problems.append(f"Its folder {SCRIPTS_FOLDER}/{section}/{ident}/ does not exist.")
        return skill
    scripts = data.get("scripts") or []
    scripts = [scripts] if isinstance(scripts, str) else scripts
    if not isinstance(scripts, list) or not all(isinstance(item, str) for item in scripts):
        skill.problems.append("scripts must list at least one script, for example [scripts/checks.py].")
        scripts = []
    for script in scripts:
        rel = script.replace("\\", "/").strip()
        rel = rel[2:] if rel.startswith("./") else rel
        target = (folder / rel).resolve()
        if not rel.endswith(".py") or not target.is_relative_to(folder.resolve()):
            skill.problems.append(f"{script!r} must be a .py file inside {SCRIPTS_FOLDER}/{section}/{ident}/.")
            continue
        if not target.is_file():
            skill.problems.append(f"{rel} is listed in scripts but does not exist.")
            continue
        skill.scripts.append(rel)
        commands, problems = read_commands(target, rel)
        skill.commands += commands
        skill.problems += problems
        if not commands and not problems:
            skill.problems.append(f"{rel} has no public function to call.")
    seen: dict[str, str] = {}
    for command in skill.commands:
        if command.name in seen:
            skill.problems.append(f"The command {command.name} is in both {seen[command.name]} and {command.script}; "
                                  "a skill's command names must be unique (run_skill calls a command by its name).")
        seen.setdefault(command.name, command.script)
    return skill


def all_skills(root: Path) -> dict[str, Skill]:
    root = Path(root)
    return {skill.id: skill for skill in (load_skill(path, root) for path in skill_files(root))}


def scan(root: Path) -> list[Section]:
    """The sections, each with its skills: every folder under scripts-skills/ (even an empty one), plus any
    section a skill names that has no folder yet. In name order."""
    root = Path(root)
    skills = list(all_skills(root).values())
    base = root / SCRIPTS_FOLDER
    ids = {path.name for path in base.iterdir() if path.is_dir() and not path.name.startswith(("_", "."))} \
        if base.is_dir() else set()
    ids |= {skill.section or "(no section)" for skill in skills}
    found = []
    for ident in sorted(ids):
        name, description = section_info(base / ident)
        found.append(Section(ident, name, description,
                             [skill for skill in skills if (skill.section or "(no section)") == ident]))
    return found


def orphan_folders(root: Path) -> list[str]:
    """Skill folders under scripts-skills/<section>/ that no .md names (their scripts are never found)."""
    root = Path(root)
    base = root / SCRIPTS_FOLDER
    if not base.is_dir():
        return []
    named = {(skill.section, skill.id) for skill in all_skills(root).values()}
    return sorted(f"{section.name}/{folder.name}" for section in base.iterdir() if section.is_dir()
                  for folder in section.iterdir() if folder.is_dir() and not folder.name.startswith(("_", "."))
                  and (section.name, folder.name) not in named)


# === toc =============================================================================================

TOC_FILE = "TOC.md"
CHECKS_SECTION = "checks"
# Novous's own Python that keeps agents honest: not skills (agents never run it), listed so it is easy to find.
GUARDS = (
    ("squad_skills/logic_squad_skills.py", "check_call: a skill call is refused unless the skill and the command were injected "
                               "into the agent's prompt; reply_problems: a RESULT line no command printed fails the reply."),
    ("squad_skills/logic_squad_skills.py", "read_result: PASS only when the first line is RESULT: PASS, the exit code is 0 and "
                               "it did not time out; the agent's words never decide the status."),
    ("orchestration/logic_orchestration.py", "require_tool_call and required_commands: a reply that came before the "
                                             "agent's tools or required commands ran is retried, then discarded."),
    ("novous_steps/", "Each step is checked in Python: try twice, then an error (POLICY)."),
    ("micro_agents/", "Testers run check commands from the checks section; any command that is not PASS fails them."),
)


def _cell(text: str) -> str:
    return " ".join(str(text or "").split()).replace("|", "\\|")


def _asset_folders(skill: Skill) -> list[str]:
    """The skill's asset folders one level down (assets/components/...), or assets/ when it has only files."""
    assets = Path(skill.folder, "assets") if skill.folder else None
    if assets is None or not assets.is_dir():
        return []
    folders = sorted(f"assets/{path.name}/" for path in assets.iterdir() if path.is_dir())
    files = [path for path in assets.iterdir() if path.is_file() and path.name != ".gitkeep"]
    return folders + (["assets/"] if files else [])


def _row(skill: Skill) -> str:
    base = f"{SCRIPTS_FOLDER}/{skill.section}/{skill.id}"
    commands = ", ".join(f"`{command.name}`" for command in skill.commands) or "none"
    scripts = "<br>".join(f"[{script}]({base}/{script})" for script in skill.scripts) or "none"
    assets = "<br>".join(f"[{folder}]({base}/{folder})" for folder in _asset_folders(skill)) or "none"
    status = "" if skill.ok else f" **(cannot run: {_cell('; '.join(skill.problems))})**"
    return (f"| [{skill.id}]({skill.id}.md) | {_cell(skill.description)}{status} | {', '.join(skill.roles) or 'none'} "
            f"| {commands} | {scripts} | {assets} |")


def _section(section: Section) -> list[str]:
    lines = [f'<a id="{section.id}"></a>', "", f"## {section.name} (`{section.id}`)", ""]
    if section.description:
        lines += [section.description, ""]
    if not section.skills:
        return lines + ["No skills yet.", ""]
    lines += ["| Skill | What it does | Who may use it | Commands | Scripts | Assets |",
              "| --- | --- | --- | --- | --- | --- |"]
    lines += [_row(skill) for skill in section.skills]
    return lines + [""]


def toc_text(root: Path) -> str:
    sections = scan(root)
    ordered = [section for section in sections if section.id != CHECKS_SECTION] + \
              [section for section in sections if section.id == CHECKS_SECTION]
    count = sum(len(section.skills) for section in sections)
    lines = [
        "# Skills: table of contents",
        "",
        "Written by Novous from the skill files (`squad_skills.write_toc`); do not edit it by hand.",
        "",
        f"{count} skills in {len(sections)} sections. Each skill is one `.md` file in this folder (title, "
        f"description, section, scripts, roles, \"## How to run\") and one folder `{SCRIPTS_FOLDER}/<section>/<skill>/` "
        "with its `scripts/`, `assets/` (the library code the commands build from) and `tests/`. See "
        "[README.md](README.md) for how to write one.",
        "",
        "An agent gets a skill by listing its name under `skills:`; Novous injects a `# Skill: <name>` block into its "
        "prompt and the agent runs `run_skill {\"skill\": \"<name>\", \"command\": \"<command>\", \"args\": {...}}`.",
        "",
        "Sections: " + ", ".join(f"[{section.name}](#{section.id})" for section in ordered) + ".",
        "",
    ]
    for section in ordered:
        lines += _section(section)
    orphans = orphan_folders(root)
    if orphans:
        lines += ["## Folders with no skill file", "",
                  *(f"- `{SCRIPTS_FOLDER}/{name}/`: no `{name.rsplit('/', 1)[1]}.md` names it, so it never runs."
                    for name in orphans), ""]
    lines += ["## Guards in Novous (not skills)", "",
              "The Python in Novous itself that stops agents and squads from reporting work that did not happen:", ""]
    lines += [f"- `{path}`: {text}" for path, text in GUARDS]
    return "\n".join(lines).rstrip() + "\n"


def write_toc(root: Path) -> bool:
    """Rewrite TOC.md when it differs from the skills; True when it changed."""
    path = Path(root) / TOC_FILE
    text = toc_text(root)
    try:
        if path.read_text(encoding="utf-8").replace("\r\n", "\n") == text:
            return False
    except OSError:
        pass
    path.write_text(text, encoding="utf-8", newline="\n")
    return True


# === checks ==========================================================================================

PLACEHOLDER_RE = re.compile(r"^\s*<[^<>]*>\s*$")
ANY_RESULT_RE = re.compile(r"RESULT:\s*(PASS|BLOCKED|ERROR)\b[ \t]*([A-Za-z_][A-Za-z0-9_]*)?[^\r\n]*")
# What a model sometimes puts before a skill's name: the library folders, or an old three-part id.
ROOT_PREFIXES = ("library/skills/", "skills/", "scripts-skills/")

# The skills and commands Novous injected into an agent's prompt: {skill id: [command names]}.
Shown = dict[str, list[str]]


def normalise_skill(value: str, skills: Iterable[Skill] = ()) -> str:
    """The skill name a call gives: trimmed, lower case, no .md. A path that holds one of these skills' names
    as a part (an old id such as squad/web-design/design-profiles, or a script path) gives that name."""
    text = str(value or "").strip().strip("\"'`").replace("\\", "/").strip("/")
    lower = text.lower().removesuffix(".md")
    for prefix in ROOT_PREFIXES:
        if lower.startswith(prefix):
            lower = lower[len(prefix):]
    if "/" not in lower:
        return lower
    parts = lower.split("/")
    names = {skill.id for skill in skills}
    return next((part for part in reversed(parts) if part in names), parts[-1])


normalise_script = normalise_skill   # the old name, for callers that still pass a script path


def parse_args(args: Any) -> tuple[dict[str, Any], list[str]]:
    """run_skill's args: an object, a JSON object text, or nothing."""
    if args in (None, "", {}):
        return {}, []
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except json.JSONDecodeError:
            return {}, ['"args" must be a JSON object such as {"files": "README.md"}, or left out.']
    if not isinstance(args, dict):
        return {}, ['"args" must be a JSON object such as {"files": "README.md"}, or left out.']
    bad = [key for key, value in args.items() if not isinstance(value, (str, int, float, bool))]
    if bad:
        return {}, [f"argument values must be text, numbers or true/false: {', '.join(map(str, bad))}."]
    return {str(key): value for key, value in args.items()}, []


def _calls_text(skills: Iterable[Skill], shown: Shown | None) -> str:
    return "; ".join(f"{skill.id}: {', '.join(cmd.name for cmd in skill.commands if shown is None or cmd.name in shown.get(skill.id, []))}"
                     for skill in skills if shown is None or skill.id in shown)


def check_call(skills: list[Skill], skill_name: str, command: str, args: Any = None,
               shown: Shown | None = None) -> tuple[SkillCall | None, list[str]]:
    """The call when the agent may make it: the skill is one of its own and has no problems, Novous injected
    it (and this command) into the agent's prompt when ``shown`` is given, the command is one of the skill's
    public functions, and the arguments are that function's (required ones given, no placeholders left)."""
    name = normalise_skill(skill_name, skills)
    skill = next((item for item in skills if item.id == name), None)
    if skill is None:
        mine = _calls_text(skills, shown)
        return None, [f'"{skill_name}" is not one of your skills.'
                      + (f" Your skills and their commands: {mine}." if mine else " You have no skills.")]
    if shown is not None and skill.id not in shown:
        mine = _calls_text(skills, shown)
        return None, [f'The skill {skill.id} was not given to you in your prompt, so you may not run it.'
                      + (f" Your skills and their commands: {mine}." if mine else "")]
    if skill.problems:
        return None, [f"The skill {skill.id} cannot run until its problems are fixed: {'; '.join(skill.problems)}"]
    command_name = str(command or "").strip().removesuffix("()")
    found = skill.command_named(command_name)
    if found is None:
        names = ", ".join(cmd.name for cmd in skill.commands)
        return None, [f'"{command_name}" is not a command of {skill.id}. Its commands: {names}.']
    if shown is not None and found.name not in shown.get(skill.id, []):
        return None, [f"The command {found.name} of {skill.id} was not given to you in your prompt, so you may "
                      f"not run it. Yours: {', '.join(shown.get(skill.id, [])) or 'none'}."]
    values, problems = parse_args(args)
    if problems:
        return None, problems
    known = {param.name for param in found.params}
    unknown = sorted(set(values) - known)
    if unknown:
        allowed = ", ".join(sorted(known)) or "none"
        return None, [f"{command_name} takes no argument {', '.join(unknown)}; its arguments: {allowed}."]
    missing = [param.name for param in found.params if param.required and param.name not in values]
    if missing:
        return None, [f"{command_name} needs the argument{'s' if len(missing) != 1 else ''} {', '.join(missing)}."]
    placeholders = [key for key, value in values.items() if isinstance(value, str) and PLACEHOLDER_RE.match(value)]
    if placeholders:
        return None, [f"{', '.join(placeholders)} still {'is a placeholder' if len(placeholders) == 1 else 'are placeholders'}"
                      " in angle brackets: give the real value."]
    return SkillCall(skill, found, values), []


def result_lines(text: str) -> list[tuple[str, str, str]]:
    """Every RESULT line in a text: (status, command or "", the whole line)."""
    return [(match.group(1), match.group(2) or "", match.group(0).strip())
            for match in ANY_RESULT_RE.finditer(str(text or ""))]


def reply_problems(reply: str, printed: Iterable[str], shown: Shown | None = None) -> list[str]:
    """RESULT lines the reply quotes that no command printed: the status and the command name of each
    quoted line must match a line a command really printed in this task. Only the head is compared,
    so an honest reply that shortens or rewords the summary is never failed. With ``shown`` (the skills
    injected into the agent's prompt), a quoted line naming a skill command that was never injected is
    reported as such."""
    real = [line for text in printed for line in result_lines(text)]
    commands_shown = {name for names in (shown or {}).values() for name in names}
    problems = []
    for status, command, line in result_lines(reply):
        if shown is not None and command and command not in commands_shown and not any(item[1] == command for item in real) \
                and _looks_like_command(command):
            problems.append(f'Your reply says "{line}", but {command} is not one of the skill commands you were given '
                            f"({', '.join(sorted(commands_shown)) or 'none'}).")
            continue
        same = [item for item in real if item[0] == status and (not command or item[1] == command)]
        if same:
            continue
        other = next((item for item in real if command and item[1] == command), None)
        if other:
            problems.append(f'Your reply says "{line}", but {command} printed "{other[2]}".')
        elif real:
            problems.append(f'Your reply says "{line}", but no command printed that; '
                            f"the commands printed: {'; '.join(item[2] for item in real)}.")
        else:
            problems.append(f'Your reply says "{line}", but no skill command ran in this task.')
    return problems


def _looks_like_command(word: str) -> bool:
    """A RESULT line's second word names a command when it is a snake_case name (check_css), not a word of
    a summary such as "RESULT: PASS all"."""
    return "_" in word


# === runner ==========================================================================================

# Runs one call in its own process. The JSON payload is embedded as a string literal, so a folder with
# backslashes, spaces, quotes or non-ASCII letters reaches the command exactly as the host chose it.
HARNESS = '''import json, os, runpy, sys
for _stream in (sys.stdout, sys.stderr):
    _stream.reconfigure(encoding="utf-8", errors="replace")
_call = json.loads({payload!r})
os.makedirs(_call["output"], exist_ok=True)
os.chdir(_call["output"])
os.environ["NOVOUS_OUTPUT_DIR"] = _call["output"]
os.environ["NOVOUS_INPUT_DIR"] = _call["input"]
os.environ["NOVOUS_SKILL_DIR"] = _call["skill"]
sys.path.insert(0, os.path.dirname(_call["script"]))
_names = runpy.run_path(_call["script"], run_name="novous_skill")
_names[_call["command"]](**_call["args"])
'''

# What is never copied into or out of the working folders.
SKIP_DIRS = {".git", "__pycache__", ".venv", "venv", "env", "node_modules", ".ruff_cache", ".pytest_cache",
             ".mypy_cache"}
KEEP_FILES = {".gitkeep"}
MAX_STAGE_FILES = 2000
MAX_STAGE_BYTES = 200 * 1024 * 1024

Execute = Callable[[str, float], tuple[str, str, int | None, bool, float | None]]


class StageError(ValueError):
    """The run's folders cannot be copied into the skill's working folders (too big, or unsafe)."""


def build_call(call: SkillCall, folders: Folders) -> str:
    """The Python code that runs one checked call in the given folders (normally the skill's working ones)."""
    payload = json.dumps({
        "script": call.script_file, "command": call.command.name, "args": call.args,
        "output": str(folders.output), "input": str(folders.assets or ""), "skill": str(folders.skill or call.skill.folder),
    }, ensure_ascii=False)
    return HARNESS.format(payload=payload)


def first_line(text: str) -> str:
    return next((line.strip().lstrip("﻿") for line in str(text or "").splitlines() if line.strip()), "")


def read_result(stdout: str, stderr: str = "", exit_code: int | None = 0, timed_out: bool = False,
                seconds: float | None = None, call: SkillCall | None = None) -> SkillResult:
    """The status, decided by Python:
    PASS     the first line is "RESULT: PASS ...", the exit code is 0 and it did not time out;
    BLOCKED  the first line is "RESULT: BLOCKED ...";
    ERROR    anything else (no RESULT line first, a crash after PASS, a timeout)."""
    line = first_line(stdout)
    match = RESULT_RE.match(line)
    result = SkillResult(ERROR, line if match else "", str(stdout or ""), str(stderr or ""), exit_code, timed_out,
                         seconds)
    if call is not None:
        result.skill, result.command = call.skill.id, call.command.name
        result.script = call.skill.script_path(call.command.script)
    if timed_out:
        result.problem = "The command did not finish in time" + (f" ({call.skill.timeout_s} s)." if call else ".")
    elif not match:
        crashed = first_line(_last_lines(stderr))
        result.problem = ("The command printed no RESULT line first"
                          + (f"; it stopped with: {crashed}" if crashed else "")
                          + ". A skill command must print RESULT: PASS or RESULT: BLOCKED as its first line.")
    elif match.group(1) == BLOCKED:
        result.status = BLOCKED
    elif exit_code not in (0, None):
        result.problem = f"The command printed RESULT: PASS but then exited with code {exit_code}."
    else:
        result.status = PASS
    return result


def _last_lines(text: str, count: int = 1) -> str:
    lines = [line for line in str(text or "").splitlines() if line.strip()]
    return "\n".join(lines[-count:])


# --- The working folders: input/ and output/ inside the skill ------------------------------------------

_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()


def skill_lock(skill: Skill) -> threading.Lock:
    """One call at a time per skill, since a call fills and empties its working folders."""
    with _locks_guard:
        return _locks.setdefault(str(Path(skill.folder).resolve()).lower(), threading.Lock())


def working_folders(skill: Skill) -> Folders:
    folder = Path(skill.folder)
    return Folders(output=str(folder / "output"), assets=str(folder / "input"),
                   skill=skill.resource_folder or str(folder))


def _walk_error(exc: OSError) -> None:
    raise exc


def _check_working_folders(skill: Skill) -> None:
    """Detect inaccessible existing working directories before clearing either one."""
    for name in WORK_FOLDERS:
        folder = Path(skill.folder) / name
        try:
            folder.lstat()
        except FileNotFoundError:
            continue
        for _root, _dirs, _names in os.walk(folder, onerror=_walk_error):
            pass


def _files(folder: Path) -> list[Path]:
    """Every file under a folder, without tool folders, links or .gitkeep."""
    found = []
    for root, dirs, names in os.walk(folder, onerror=_walk_error):
        dirs[:] = [name for name in dirs if name not in SKIP_DIRS and not (Path(root) / name).is_symlink()]
        for name in names:
            path = Path(root) / name
            if name not in KEEP_FILES and stat.S_ISREG(path.lstat().st_mode):
                found.append(path)
    return sorted(found)


def _clear(folder: Path) -> None:
    """Empty a working folder completely, so the command sees only run data (_keep puts .gitkeep back)."""
    folder.mkdir(parents=True, exist_ok=True)
    for path in folder.iterdir():
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path)
        else:
            path.unlink()


def _keep(skill: Skill) -> None:
    """Put back the .gitkeep that keeps an empty working folder in git (the last call's files stay, for
    people to look at, until the next call empties the folder)."""
    for name in WORK_FOLDERS:
        folder = Path(skill.folder) / name
        if folder.is_dir():
            for keep in KEEP_FILES:
                (folder / keep).touch(exist_ok=True)


def _check_source(source: Path, skill: Skill, label: str) -> list[Path]:
    """The files to copy from a run folder, refused when the folder holds the skill itself or is too big."""
    source, home = source.resolve(), Path(skill.folder).resolve()
    if source == home or home.is_relative_to(source) or source.is_relative_to(home):
        raise StageError(f"The {label} {source} contains this skill's own folder (or is inside it); choose a "
                         "folder of its own for the run.")
    files = _files(source)
    size = sum(path.stat().st_size for path in files)
    if len(files) > MAX_STAGE_FILES or size > MAX_STAGE_BYTES:
        raise StageError(f"The {label} {source} is too big to copy for a skill ({len(files)} files, {size // 1_000_000} MB; "
                         f"at most {MAX_STAGE_FILES} files and {MAX_STAGE_BYTES // 1_000_000} MB). Choose a project folder.")
    return files


def stage(skill: Skill, run: Folders, work: Folders | None = None) -> Folders:
    """Fill the skill's working folders from the run's: input/ <- assets, output/ <- the run's work so far.
    The folders the command gets; their assets is "" when the run has no assets, so a command can tell
    "no assets were given" from an empty assets folder."""
    work = work or working_folders(skill)
    copies = []
    for target, source, label in ((work.assets, run.assets, "assets folder"), (work.output, run.output, "output folder")):
        files = []
        if source:
            path = Path(source)
            try:
                mode = path.stat().st_mode
            except FileNotFoundError as exc:
                raise StageError(f"The {label} {source} no longer exists.") from exc
            if not stat.S_ISDIR(mode):
                raise StageError(f"The {label} {source} is not a directory.")
            files = _check_source(path, skill, label)
        copies.append((Path(target), Path(source) if source else None, files))
    for target, source, files in copies:
        _clear(target)
        for path in files:
            dest = target / path.relative_to(source)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, dest)
    return Folders(work.output, work.assets if run.assets else "", work.skill)


def collect(skill: Skill, run: Folders, work: Folders | None = None) -> list[str]:
    """Copy what the command added or changed in output/ back to the run's output folder; nothing is ever
    deleted there. Returns the paths copied, relative to the output folder."""
    work, target = Path((work or working_folders(skill)).output), Path(run.output)
    saved = []
    for path in _files(work):
        rel = path.relative_to(work)
        dest = target / rel
        if dest.is_file() and dest.stat().st_size == path.stat().st_size and dest.read_bytes() == path.read_bytes():
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, dest)
        saved.append(rel.as_posix())
    return saved


# --- Skills that work in the run's output folder itself (works_in: output-folder) -------------------------

def folder_lock(folder: Path) -> threading.Lock:
    """One in-place call at a time per run folder."""
    with _locks_guard:
        return _locks.setdefault(f"folder:{str(Path(folder).resolve()).lower()}", threading.Lock())


def _check_place(folder: Path, skill: Skill) -> None:
    """A run folder an in-place command may work in: a full path, never the skills library or inside it."""
    if not folder.is_absolute():
        raise StageError(f"The output folder {folder} is not a full path.")
    folder = folder.resolve()
    home = Path(skill.folder).resolve()
    library = Path(skill.root).resolve() if skill.root else home.parents[2]   # library/skills
    if folder == library or folder.is_relative_to(library) or library.is_relative_to(folder):
        raise StageError(f"The output folder {folder} holds the skills library (or is inside it); choose a folder "
                         "of its own for the run.")


def snapshot(folder: Path) -> tuple[dict[str, tuple[int, int]], set[str]]:
    """({file: (size, modified)}, {skipped folder}) under a folder: the tool folders (SKIP_DIRS, such as .venv)
    are not walked, only noted, so a big environment costs nothing."""
    files: dict[str, tuple[int, int]] = {}
    skipped: set[str] = set()
    for top, dirs, names in os.walk(folder):
        rel_top = Path(top).relative_to(folder)
        for name in list(dirs):
            if name in SKIP_DIRS or Path(top, name).is_symlink():
                dirs.remove(name)
                if name in SKIP_DIRS:
                    skipped.add((rel_top / name).as_posix())
        for name in names:
            path = Path(top, name)
            if name in KEEP_FILES or path.is_symlink():
                continue
            try:
                info = path.stat()
            except OSError:
                continue
            files[(rel_top / name).as_posix()] = (info.st_size, info.st_mtime_ns)
    return files, skipped


def changed(folder: Path, before: tuple[dict[str, tuple[int, int]], set[str]]) -> list[str]:
    """What a command added or changed in the folder: files, then each new tool folder as "<path>/"."""
    files, skipped = snapshot(folder)
    old_files, old_skipped = before
    found = [rel for rel, info in sorted(files.items()) if old_files.get(rel) != info]
    return found + [f"{rel}/" for rel in sorted(skipped - old_skipped)]


def run_in_place(call: SkillCall, run: Folders, execute: Execute) -> SkillResult:
    """One call of a works_in: output-folder skill: the command runs in the run's output folder itself
    (NOVOUS_OUTPUT_DIR is that folder, NOVOUS_INPUT_DIR the run's assets folder, read only); nothing is
    copied, and saved lists what it added or changed there."""
    folder = Path(run.output)
    try:
        _check_place(folder, call.skill)
        folder.mkdir(parents=True, exist_ok=True)
    except (StageError, OSError) as exc:
        result = read_result("", "", None, False, None, call)
        result.problem = f"{exc} The command did not run."
        return result
    with folder_lock(folder):
        before = snapshot(folder)
        work = Folders(str(folder.resolve()), str(run.assets or ""), call.skill.resource_folder or call.skill.folder)
        stdout, stderr, code, timed_out, seconds = execute(build_call(call, work), float(call.skill.timeout_s))
        result = read_result(stdout, stderr, code, timed_out, seconds, call)
        try:
            result.saved = changed(folder, before)
        except OSError:
            result.saved = []
        return result


def run_staged_in(call: SkillCall, run: Folders, execute: Execute, work: Folders | None = None) -> SkillResult:
    """Stage, run and collect one call in the given working folders (default: the skill's own)."""
    try:
        Path(run.output).mkdir(parents=True, exist_ok=True)
        work = stage(call.skill, run, work)
    except (StageError, OSError) as exc:
        result = read_result("", "", None, False, None, call)
        result.problem = f"{exc} The command did not run."
        return result
    stdout, stderr, code, timed_out, seconds = execute(build_call(call, work), float(call.skill.timeout_s))
    result = read_result(stdout, stderr, code, timed_out, seconds, call)
    try:
        result.saved = collect(call.skill, run, work)
    except OSError as exc:
        result.status = ERROR
        result.problem = f"The command ran, but its output could not be copied to {run.output}: {exc}"
    return result


def run_staged(call: SkillCall, run: Folders, execute: Execute) -> SkillResult:
    """Run a checked call in its usual workspace, or an isolated one if that workspace is inaccessible."""
    if call.skill.in_place:
        return run_in_place(call, run, execute)
    with skill_lock(call.skill):
        try:
            _check_working_folders(call.skill)
        except PermissionError as exc:
            warning = (f"The skill's working folders could not be accessed ({exc}); Novous attempted isolated "
                       "temporary staging and left the existing working folders unchanged.")
            result = None
            try:
                with tempfile.TemporaryDirectory(prefix="novous-skill-stage-") as directory:
                    workspace = Path(directory).resolve()
                    for source in (run.output, run.assets):
                        if source and workspace.is_relative_to(Path(source).resolve()):
                            raise StageError("The temporary workspace is inside a run folder; choose a different "
                                             "project or assets folder.")
                    work = Folders(str(Path(directory) / "output"), str(Path(directory) / "input"),
                                   call.skill.resource_folder or call.skill.folder)
                    result = run_staged_in(call, run, execute, work)
            except (StageError, OSError) as exc:
                if result is None:
                    result = read_result("", "", None, False, None, call)
                result.status = ERROR
                result.problem = f"The isolated skill workspace could not be used or cleaned up: {exc}"
            result.warnings.append(warning)
            return result
        except OSError as exc:
            result = read_result("", "", None, False, None, call)
            result.problem = f"The skill's working folders could not be checked: {exc} The command did not run."
            return result
        result = None
        try:
            result = run_staged_in(call, run, execute)
        finally:
            try:
                _keep(call.skill)
            except OSError as exc:
                if result is None:
                    raise
                result.warnings.append(f"Could not restore a working-folder .gitkeep: {exc}")
        return result


# === prompt ==========================================================================================

HEADING = "## Skills"
RULES = (
    "Run a skill command with the run_skill tool, exactly as shown below, using the skill's name. Never write "
    "or copy a skill's code yourself. Novous gives each command this run's assets and the work so far and saves "
    "what it writes in this run's output folder, so never pass a folder path unless a command has an argument "
    'that asks for one. The first line of every result is "RESULT: PASS ..." or "RESULT: BLOCKED ..."; report '
    "that line exactly as it was printed, and never write a RESULT line that no command printed. Only the skills "
    "below are yours: Novous refuses any other."
)


def call_text(skill: Skill, command: Command) -> str:
    """The exact tool call, as JSON arguments."""
    data: dict[str, object] = {"skill": skill.id, "command": command.name}
    args = {param.name: f"<{param.name}>" for param in command.params if param.required}
    if args:
        data["args"] = args
    return f"run_skill {json.dumps(data, ensure_ascii=False)}"


def _signature(command: Command) -> str:
    parts = [param.name if param.required else f"{param.name}={param.default}" for param in command.params]
    return f"{command.name}({', '.join(parts)})"


def _commands(skill: Skill, only: set[str] | None) -> list[Command]:
    return [command for command in skill.commands if only is None or command.name in only]


def skill_text(skill: Skill, only: set[str] | None = None) -> str:
    """One skill's block; ``only`` keeps just those command names (a micro agent runs only its own)."""
    commands = _commands(skill, only)
    location = str(Path(skill.md_path)) if skill.md_path else skill.id
    lines = [f"# Skill: {skill.id}", skill.description, f"File: {location}", "Tool: run_skill", "Parameters:",
             f"- skill (required): {skill.id}",
             f"- command (required): {' | '.join(command.name for command in commands)}",
             "- args: JSON object with the command's arguments (leave it out when it takes none)", "Commands:"]
    for command in commands:
        lines.append(f"- {_signature(command)}: {command.summary or 'no description'}")
        lines.append(f"  {call_text(skill, command)}")
        optional = [param for param in command.params if not param.required]
        if optional:
            lines.append("  Optional args: " + ", ".join(f"{param.name} (default {param.default})" for param in optional))
    # The skill's "How to run" text speaks about all its commands: an agent given only some of them (a micro
    # agent) is not shown it, so it is never told to run a command it may not run.
    if skill.for_agent and len(commands) == len(skill.commands):
        lines += ["How to run:", skill.for_agent]
    return "\n".join(lines)


def usable(skills: list[Skill], commands: list[str] | None = None) -> list[Skill]:
    """The skills a section shows: runnable, with commands, and (with ``commands``) one of those commands."""
    only = set(commands) if commands is not None else None
    return [skill for skill in skills if skill.ok and skill.commands
            and (only is None or any(cmd.name in only for cmd in skill.commands))]


def shown(skills: list[Skill], commands: list[str] | None = None) -> dict[str, list[str]]:
    """{skill id: [command names]}: exactly what prompt_section(skills, commands) injects."""
    only = set(commands) if commands is not None else None
    return {skill.id: [command.name for command in _commands(skill, only)] for skill in usable(skills, commands)}


def prompt_section(skills: list[Skill], commands: list[str] | None = None) -> str:
    """The whole section; "" when the agent has no runnable skill. ``commands`` keeps only those command
    names, and only the skills that have one of them."""
    only = set(commands) if commands is not None else None
    found = usable(skills, commands)
    if not found:
        return ""
    return "\n\n".join([HEADING, RULES, *(skill_text(skill, only) for skill in found)])
