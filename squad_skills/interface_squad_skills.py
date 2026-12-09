"""squad_skills doorway: the one module other Novous components import from this component:
``from squad_skills import interface_squad_skills as squad_skills``.

Library (library/skills/<name>.md + scripts-skills/<section>/<name>/):
    scan(root) -> [Section], all_skills(root) -> {name: Skill}, find(root, names, role) -> (skills, unknown, refused),
    load_skill(md_path, root), source_files(skill) -> [(label, path)], orphan_folders(root)
    toc_text(root) / write_toc(root) -> TOC.md, the table of contents (sections -> skills -> scripts -> assets)
Calls:
    check_call(skills, skill, command, args, shown) -> (SkillCall | None, problems)
                                            shown: {skill: [commands]} injected into the prompt; others are refused
    run_staged(call, run_folders, execute) -> SkillResult    input/ and output/ filled, command run, results copied back
                                            (a works_in: output-folder skill runs in the run's output folder itself)
    run_staged_in(call, run_folders, execute, work) -> SkillResult    the same, staged in the given working folders
    run_in_place(call, run_folders, execute) -> SkillResult     a works_in: output-folder skill, in the run's output folder
    Execute                                 the host's run function: (code, timeout) -> (stdout, stderr, code, timed out, s)
    MAX_STAGE_FILES, MAX_STAGE_BYTES        the most one run may stage into input/ (files, bytes)
    build_call(call, folders) -> code       the host runs it (Novous: CodeBuilder) in a separate process
    read_result(stdout, stderr, exit_code, timed_out, seconds, call) -> SkillResult
Agents:
    prompt_section(skills, commands=None) -> the "# Skill: <name>" blocks for an agent's prompt (only those commands)
    shown(skills, commands=None) -> {skill: [commands]}: exactly what prompt_section injects
    reply_problems(reply, printed outputs, shown) -> RESULT lines the reply quotes that no command printed
    command_problems(skills, names) -> names that are not one command of these skills (missing or ambiguous)
    find_command(skills, name) -> (Skill, Command) | None    "name" or "<skill>:name"
The windows the host shows when a run starts:
    PICK_FOLDER_SCRIPT, pick_folder_args(title, initial), read_picked(stdout) -> (folder | None, message)
    ASK_PATH_SCRIPT, ask_path_args(title, prompt, initial, none_label), read_path(stdout) -> (answered, path, message)
The windows a member opens in its own turn (built-in tools):
    check_destination(path, forbidden_roots) -> {ok, folder, exists, holds, lines, problem}   never creates it
    CHOOSE_DESTINATION_SCRIPT, choose_destination_args(title, prompt, initial, forbidden),
        read_destination(stdout) -> (folder | None, message)      check, then "Create here" / "Use this folder"
    ASK_CHOICE_SCRIPT, ask_choice_args(title, question, options, initial), read_choice(stdout) -> (answer | None,
        message); parse_options(text) -> [options]; match_option(answer, options) -> option | None

The host gives the component what it needs (where the skills are, how to run code, the folders); the
component never imports Novous.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable

from . import logic_destination, logic_squad_skills as logic
from .schemas_squad_skills import (BLOCKED, DEFAULT_TIMEOUT_S, ERROR, MAX_TIMEOUT_S, PASS, ROLES, SCRIPTS_FOLDER, WORK_FOLDERS,
                       WORKS_IN, Command, Folders, Param, Section, Skill, SkillCall, SkillResult)

PACKAGE_DIR = Path(__file__).resolve().parent
PICK_FOLDER_SCRIPT = PACKAGE_DIR / "scripts" / "pick_folder.py"
ASK_PATH_SCRIPT = PACKAGE_DIR / "scripts" / "ask_path.py"
CHOOSE_DESTINATION_SCRIPT = PACKAGE_DIR / "scripts" / "choose_destination.py"
ASK_CHOICE_SCRIPT = PACKAGE_DIR / "scripts" / "ask_choice.py"

__all__ = ["ASK_CHOICE_SCRIPT", "ASK_PATH_SCRIPT", "BLOCKED", "CHOOSE_DESTINATION_SCRIPT", "DEFAULT_TIMEOUT_S",
           "ERROR", "Execute", "MAX_STAGE_BYTES", "MAX_STAGE_FILES", "MAX_TIMEOUT_S", "PASS", "PICK_FOLDER_SCRIPT", "ROLES", "SCRIPTS_FOLDER", "WORK_FOLDERS",
           "WORKS_IN", "Command", "Folders", "Param", "Section", "Skill", "SkillCall", "SkillResult", "all_skills",
           "ask_choice_args", "ask_path_args", "build_call", "call_text", "check_call", "check_destination",
           "choose_destination_args", "command_problems", "find", "find_command", "load_skill", "match_option",
           "normalise_skill", "orphan_folders", "parse_options", "pick_folder_args", "prompt_section", "read_choice",
           "read_destination", "read_path", "read_picked", "read_result", "reply_problems", "result_lines",
           "run_in_place", "run_staged", "run_staged_in", "scan", "shown", "skill_ids", "source_files", "toc_text", "write_toc"]

check_destination = logic_destination.check_destination

scan = logic.scan
all_skills = logic.all_skills
load_skill = logic.load_skill
orphan_folders = logic.orphan_folders
toc_text = logic.toc_text
write_toc = logic.write_toc
TOC_FILE = logic.TOC_FILE
run_staged = logic.run_staged
run_staged_in = logic.run_staged_in
run_in_place = logic.run_in_place
Execute = logic.Execute
MAX_STAGE_FILES = logic.MAX_STAGE_FILES  # what one run may stage: files
MAX_STAGE_BYTES = logic.MAX_STAGE_BYTES  # ... and bytes
StageError = logic.StageError
check_call = logic.check_call
normalise_skill = logic.normalise_skill
normalise_script = logic.normalise_script
reply_problems = logic.reply_problems
result_lines = logic.result_lines
build_call = logic.build_call
read_result = logic.read_result
prompt_section = logic.prompt_section
shown = logic.shown                        # shown(skills, commands) -> {skill: [commands]} the section injects
call_text = logic.call_text                # call_text(skill, command) -> 'run_skill {"skill": ..., "command": ...}'


def skill_ids(value) -> list[str]:
    """The skill names an agent file lists under skills: (strings only, each once, in order)."""
    items = value if isinstance(value, list) else [value] if isinstance(value, str) else []
    ids = [" ".join(str(item).split()).strip("/") for item in items if isinstance(item, str) and str(item).strip()]
    return list(dict.fromkeys(ids))


def _name(item: str, known: dict[str, Skill]) -> str:
    """A listed skill's name: itself, or the last part of an old <kind>/<category>/<name> id."""
    if item in known:
        return item
    last = item.replace("\\", "/").rsplit("/", 1)[-1].removesuffix(".md")
    return last if last in known else item


def find(root: Path, ids: Iterable[str], role: str = "") -> tuple[list[Skill], list[str], list[str]]:
    """(the skills with these names that this role (agent, subagent, micro) may use, in order; the names no
    skill has; the names of skills this role may not use). No role: every skill is allowed."""
    known = logic.all_skills(root)
    wanted = list(dict.fromkeys(_name(item, known) for item in skill_ids(list(ids))))
    found = [known[item] for item in wanted if item in known]
    return ([skill for skill in found if not role or role in skill.roles], [item for item in wanted if item not in known],
            [skill.id for skill in found if role and role not in skill.roles])


def find_command(skills: Iterable[Skill], name: str) -> tuple[Skill, Command] | None:
    """The one command called ``name`` among these skills ("<skill>:<command>" picks the skill); None
    when no skill has it or more than one does."""
    text = str(name or "").strip().removesuffix("()")
    skill_id, _, command = text.rpartition(":")
    skill_id = skill_id.strip("/").rsplit("/", 1)[-1]
    found = [(skill, cmd) for skill in skills for cmd in skill.commands
             if cmd.name == command and (not skill_id or skill.id == skill_id)]
    return found[0] if len(found) == 1 else None


def command_problems(skills: Iterable[Skill], names: Iterable[str]) -> list[str]:
    """Why each name is not exactly one command of these skills (an agent's required_commands, a micro
    agent's commands); [] when all are."""
    skills = list(skills)
    problems = []
    for name in names:
        if find_command(skills, name) is not None:
            continue
        command = str(name or "").strip().rpartition(":")[2]
        owners = [skill.id for skill in skills if any(cmd.name == command for cmd in skill.commands)]
        if len(owners) > 1:
            problems.append(f"{name}: more than one skill has this command ({', '.join(owners)}); "
                            f"write it as <skill>:{command}.")
        else:
            mine = ", ".join(cmd.name for skill in skills for cmd in skill.commands) or "none"
            problems.append(f"{name}: not a command of these skills (their commands: {mine}).")
    return problems


def source_files(skill: Skill) -> list[tuple[str, Path]]:
    """The skill's .md first, then its test cases and each script, for "View skill"."""
    folder = Path(skill.folder) if skill.folder else None
    files = [(f"{skill.id}.md", Path(skill.md_path))]
    if folder is not None:
        base = f"{SCRIPTS_FOLDER}/{skill.section}/{skill.id}"
        files += [(f"{base}/tests/cases.json", folder / "tests" / "cases.json")]
        files += [(f"{base}/{script}", folder / script) for script in skill.scripts]
    return [(label, path) for label, path in files if path.is_file()]


def pick_folder_args(title: str, initial: str = "") -> list[str]:
    """The arguments for PICK_FOLDER_SCRIPT (the host chooses the interpreter)."""
    return [str(PICK_FOLDER_SCRIPT), "--title", str(title), "--initial", str(initial or "")]


def read_picked(stdout: str) -> tuple[str | None, str]:
    """(the chosen folder or None, a message) from the picker's JSON line."""
    line = next((item for item in reversed(str(stdout or "").splitlines()) if item.strip().startswith("{")), "")
    try:
        data = json.loads(line)
    except json.JSONDecodeError:
        return None, "The folder window gave no answer."
    if data.get("status") == "chosen" and str(data.get("folder") or "").strip():
        return str(data["folder"]), ""
    if data.get("status") == "cancelled":
        return None, "No output folder was chosen."
    return None, str(data.get("message") or "The folder window failed.")


def ask_path_args(title: str, prompt: str, initial: str = "", none_label: str = "") -> list[str]:
    """The arguments for ASK_PATH_SCRIPT, the window where the user types (or browses to) a folder path.
    none_label names the button for going without a folder ("No assets" when empty)."""
    args = [str(ASK_PATH_SCRIPT), "--title", str(title), "--prompt", str(prompt), "--initial", str(initial or "")]
    return args + (["--none-label", str(none_label)] if none_label else [])


def choose_destination_args(title: str, prompt: str, initial: str = "", forbidden: Iterable[str] = ()) -> list[str]:
    """The arguments for CHOOSE_DESTINATION_SCRIPT, the window that checks a project folder and confirms it."""
    args = [str(CHOOSE_DESTINATION_SCRIPT), "--title", str(title), "--prompt", str(prompt), "--initial", str(initial or "")]
    for root in forbidden:
        args += ["--forbidden", str(root)]
    return args


def read_destination(stdout: str) -> tuple[str | None, str]:
    """(the confirmed folder or None, a message) from the destination window's JSON line."""
    line = next((item for item in reversed(str(stdout or "").splitlines()) if item.strip().startswith("{")), "")
    try:
        data = json.loads(line)
    except json.JSONDecodeError:
        return None, "The project folder window gave no answer."
    if data.get("status") == "chosen" and str(data.get("folder") or "").strip():
        return str(data["folder"]), ""
    if data.get("status") == "cancelled":
        return None, "The project folder window was closed; no folder was chosen or made."
    return None, str(data.get("message") or "The project folder window failed.")


def parse_options(text) -> list[str]:
    """The options of a question, from one comma-separated text (or a list): trimmed, in order, no repeats."""
    items = text if isinstance(text, (list, tuple)) else str(text or "").split(",")
    options: list[str] = []
    for item in items:
        value = " ".join(str(item).split()).strip("\"'`")
        if value and value.lower() not in (option.lower() for option in options):
            options.append(value)
    return options


def match_option(answer, options: Iterable[str]) -> str | None:
    """The option an answer names (case and spaces ignored), or None."""
    wanted = " ".join(str(answer or "").split()).strip("\"'`").lower()
    return next((option for option in options if option.lower() == wanted), None)


def ask_choice_args(title: str, question: str, options: Iterable[str], initial: str = "") -> list[str]:
    """The arguments for ASK_CHOICE_SCRIPT, the window with one radio button per option."""
    args = [str(ASK_CHOICE_SCRIPT), "--title", str(title), "--question", str(question), "--initial", str(initial or "")]
    for option in options:
        args += ["--option", str(option)]
    return args


def read_choice(stdout: str) -> tuple[str | None, str]:
    """(the chosen option or None, a message) from the question window's JSON line."""
    line = next((item for item in reversed(str(stdout or "").splitlines()) if item.strip().startswith("{")), "")
    try:
        data = json.loads(line)
    except json.JSONDecodeError:
        return None, "The question window gave no answer."
    if data.get("status") == "chosen" and str(data.get("answer") or "").strip():
        return str(data["answer"]), ""
    if data.get("status") == "cancelled":
        return None, "The question window was closed without an answer."
    return None, str(data.get("message") or "The question window failed.")


def read_path(stdout: str) -> tuple[bool, str, str]:
    """(answered, the path or "" for none, a message) from the path window's JSON line. answered is False when
    the window was closed, cancelled or failed."""
    line = next((item for item in reversed(str(stdout or "").splitlines()) if item.strip().startswith("{")), "")
    try:
        data = json.loads(line)
    except json.JSONDecodeError:
        return False, "", "The path window gave no answer."
    if data.get("status") == "chosen" and str(data.get("path") or "").strip():
        return True, str(data["path"]), ""
    if data.get("status") == "none":
        return True, "", "No assets for this run."
    if data.get("status") == "cancelled":
        return False, "", "The assets window was closed without an answer."
    return False, "", str(data.get("message") or "The path window failed.")
