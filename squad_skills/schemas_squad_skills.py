"""The data the squad skills component passes around.

A skill is one Markdown file plus a folder of fixed Python scripts, all in library/skills/:

    library/skills/<name>.md                              title, description, section, roles, "## How to run"
    library/skills/scripts-skills/<section>/<name>/       scripts/, assets/, tests/, input/, output/

The section groups the scripts by what they are for (web-build, python-env, checks...); TOC.md lists them all.
An agent never writes or copies the scripts' code: it calls a command by the skill's name with the run_skill
tool, and only a skill Novous injected into its prompt. By default a call runs in the skill's own working
folders: input/ gets a copy of the run's assets, output/ a copy of the run's work, and what the command writes
in output/ is copied back to the run's output folder. A skill whose .md says works_in: output-folder runs in
the run's output folder itself, with nothing copied: for work that cannot be copied, such as a virtual
environment (it holds absolute paths). Every command prints its verdict on the first line of its output:

    RESULT: PASS <command>: <summary>
    RESULT: BLOCKED <command>: <summary>

Python reads the status from that line (read_result); the agent's own words never decide it.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

PASS, BLOCKED, ERROR = "PASS", "BLOCKED", "ERROR"
DEFAULT_TIMEOUT_S = 60
MAX_TIMEOUT_S = 480          # CodeBuilder's own limit
OUTPUT_CHARS = 3000          # the start of a command's output the agent gets back (the host keeps all of it)
ERROR_CHARS = 1500           # the end of its error output
# Who may use a skill (its .md lists them under roles:): Markdown agents, squad sub-agents (YAML), micro agents.
ROLES = ("agent", "subagent", "micro")
SCRIPTS_FOLDER = "scripts-skills"   # library/skills/scripts-skills/<section>/<name>/
# Where a skill's commands run: "copy" (the skill's input/ and output/ working folders, filled from the run's
# and copied back) or "output-folder" (the run's output folder itself, nothing copied).
WORKS_IN = ("copy", "output-folder")
WORK_FOLDERS = ("input", "output")   # a skill's working folders (their contents are run data, never committed)
# A RESULT line anywhere in a text: the status, then the command name when the line gives one.
RESULT_RE = re.compile(r"RESULT:\s*(PASS|BLOCKED)\b[ \t]*([A-Za-z_][A-Za-z0-9_]*)?[^\r\n]*")


@dataclass(frozen=True)
class Param:
    name: str
    required: bool = True
    default: str | None = None   # the default as written in the script, e.g. '""' or 'False'


@dataclass(frozen=True)
class Command:
    """One public function of a skill script: what an agent may call."""

    name: str
    script: str                  # the script, relative to the skill folder (scripts/checks.py)
    params: tuple[Param, ...] = ()
    summary: str = ""            # the docstring's first line
    doc: str = ""


@dataclass
class Skill:
    """One skill: library/skills/<id>.md plus its folder scripts-skills/<section>/<id>/ (scripts/, assets/,
    tests/, and the input/ and output/ working folders)."""

    id: str                      # the skill's name (its .md file name): what agents list and run_skill takes
    name: str                    # its title
    section: str                 # the folder under scripts-skills/ that groups it (web-build, checks...)
    folder: str                  # the skill folder (absolute)
    md_path: str = ""            # library/skills/<id>.md (absolute)
    root: str = ""               # library/skills (absolute)
    roles: list[str] = field(default_factory=list)      # ROLES that may use it
    description: str = ""
    scripts: list[str] = field(default_factory=list)   # relative to the folder
    timeout_s: int = DEFAULT_TIMEOUT_S
    works_in: str = "copy"       # WORKS_IN: where its commands run
    how: str = ""                # "## How it works": for people
    for_agent: str = ""          # "## How to run": injected into the agent's prompt
    commands: list[Command] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)  # a skill with problems cannot run
    markdown: str = ""           # the whole .md
    resource_folder: str = ""    # optional separate root containing assets/

    @property
    def ok(self) -> bool:
        return not self.problems

    @property
    def in_place(self) -> bool:
        """Its commands run in the run's output folder itself (works_in: output-folder)."""
        return self.works_in == "output-folder"

    def script_path(self, script: str) -> str:
        """Where a script is, for people: <section>/<id>/<script> under scripts-skills/."""
        return f"{self.section}/{self.id}/{script}"

    def command(self, script: str, name: str) -> Command | None:
        return next((cmd for cmd in self.commands if cmd.script == script and cmd.name == name), None)

    def command_named(self, name: str) -> Command | None:
        return next((cmd for cmd in self.commands if cmd.name == name), None)


@dataclass
class Section:
    """One folder under scripts-skills/ (SECTION.md: a title line and a paragraph) with its skills."""

    id: str
    name: str
    description: str = ""
    skills: list[Skill] = field(default_factory=list)


@dataclass(frozen=True)
class Folders:
    """A set of folders a command works with: output (written), assets (read) and the skill's own folder.
    For a run they are the output folder the user picked and the assets path the user typed; for a call
    they are the skill's output/ and input/ working folders, filled from the run's. The agent never types
    a folder."""

    output: str
    assets: str = ""
    skill: str = ""


@dataclass(frozen=True)
class SkillCall:
    """A checked call, ready to run."""

    skill: Skill
    command: Command
    args: dict[str, Any]

    @property
    def script_file(self) -> str:
        from pathlib import Path

        return str(Path(self.skill.folder, self.command.script))


@dataclass
class SkillResult:
    """What one command did, as Python read it."""

    status: str                  # PASS | BLOCKED | ERROR
    line: str = ""               # the RESULT line, "" when the command printed none
    output: str = ""             # all of its standard output
    errors: str = ""             # all of its error output
    exit_code: int | None = None
    timed_out: bool = False
    seconds: float | None = None
    problem: str = ""            # why the status is ERROR
    skill: str = ""
    command: str = ""
    script: str = ""             # as the prompt shows it
    saved: list[str] = field(default_factory=list)  # files copied back to the run's output folder
    warnings: list[str] = field(default_factory=list)

    def for_agent(self) -> str:
        """The tool result the agent sees: JSON with the status first."""
        data = {
            "status": self.status,
            "result": self.line,
            "problem": self.problem,
            "skill": self.skill,
            "command": self.command,
            "script": self.script,
            "output": _start(self.output, OUTPUT_CHARS),
            "saved": self.saved[:30] + ([f"… and {len(self.saved) - 30} more"] if len(self.saved) > 30 else []),
            "warnings": self.warnings,
            "errors": _end(self.errors, ERROR_CHARS),
            "exit_code": self.exit_code,
            "seconds": self.seconds,
        }
        return json.dumps({key: value for key, value in data.items() if value not in ("", None, [])}, ensure_ascii=False)


def _start(text: str, limit: int) -> str:
    text = str(text or "")
    return text if len(text) <= limit else f"{text[:limit]}\n… ({len(text)} characters in all)"


def _end(text: str, limit: int) -> str:
    text = str(text or "").strip()
    return text if len(text) <= limit else f"… {text[-limit:]}"
