"""Prompt Starter: the Squad Folders builder's helper for writing agent definitions.

It hands out the Lead templates and the saved choices for template variables, keeps reusable templates,
asks a model to fill one variable, checks an edited agent definition, and shows the tool sections a save
writes into a prompt. Its files live in squads/data/prompt_starter/: lead_prompt.md and
lead_subagent_prompt.md (orchestration/LEAD_ORCHESTRATION.md, section 12), prompt_starter_choices.yaml
and prompt_starter_templates.yaml.

The builder is its only user, so it moved here when Novous5 removed the Squad Development studio.
Other components are reached only through their interfaces (core_engine, modelProfiles).
"""

import os
import re
import tempfile
import threading
from pathlib import Path

import yaml

from core_engine.interface_core_engine import agent_library, tool_catalog

ROOT = Path(__file__).resolve().parent / "data" / "prompt_starter"

ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")


def clean_id(value: str) -> str:
    if not isinstance(value, str) or not ID_PATTERN.fullmatch(value):
        raise ValueError("IDs must contain lowercase letters, digits, hyphens or underscores.")
    return value


# --- Lead templates and the agent definition -------------------------------------------------------

# Lead squads (orchestration/LEAD_ORCHESTRATION.md, section 12): the Lead's full definition and
# the prompt body for a Lead squad's sub-agents.
LEAD_PROMPT_PATH = ROOT / "lead_prompt.md"
LEAD_SUBAGENT_PROMPT_PATH = ROOT / "lead_subagent_prompt.md"


def lead_templates() -> dict:
    """The Prompt Starter's Lead templates, keyed like its other defaults."""
    found = {}
    for key, path in (("lead", LEAD_PROMPT_PATH), ("lead_subagent", LEAD_SUBAGENT_PROMPT_PATH)):
        if path.is_symlink():
            raise ValueError("Prompt templates cannot be symbolic links.")
        found[key] = {"prompt": path.read_text(encoding="utf-8")}
    return found


def generate_text(model: str, prompt: str) -> str:
    """One-off completion for the Prompt Starter's AI variable-fill dialog."""
    from core_engine.interface_core_engine import serialized_ollama_chat
    from modelProfiles.interface_modelProfiles import model_profiles

    model = str(model or "").strip()
    if not model:
        raise ValueError("Choose a model for generation.")
    prompt = str(prompt or "")
    if not prompt.strip():
        raise ValueError("The generation prompt must not be empty.")
    if len(prompt) > 20_000:
        raise ValueError("The generation prompt must be at most 20,000 characters.")
    result = serialized_ollama_chat(
        model=model,
        messages=[{"role": "user", "content": prompt}],
        options={"num_ctx": model_profiles.effective(model)["num_ctx"]},
    )
    return str((result.get("message") or {}).get("content") or "")


def parse_prompt_starter_agent(content: str) -> dict:
    """Validate an edited agent definition and split its metadata from its prompt body."""
    if not content.strip() or len(content.encode("utf-8")) > 1_000_000:
        raise ValueError("The agent definition must contain text and be at most 1 MB.")
    lines = content.splitlines()
    if not lines or lines[0].strip() != "---":
        raise ValueError("The Novous Agent definition must start with YAML frontmatter.")
    end_index = next(
        (index for index in range(1, len(lines)) if lines[index].strip() == "---"),
        None,
    )
    if end_index is None:
        raise ValueError("The agent definition is missing the closing YAML frontmatter delimiter.")
    metadata = yaml.safe_load("\n".join(lines[1:end_index]))
    if not isinstance(metadata, dict):
        raise ValueError("Agent frontmatter must be a YAML mapping.")

    agent_id = clean_id(metadata.get("id"))
    name = metadata.get("name")
    if not isinstance(name, str) or not name.strip():
        raise ValueError("Agent frontmatter must include a name.")
    description = metadata.get("description", "")
    if description is None:
        description = ""
    if not isinstance(description, str):
        raise ValueError("Agent description must be text.")
    mode = metadata.get("mode", "agent")
    if mode not in ("chat", "agent"):
        raise ValueError("Agent mode must be 'chat' or 'agent'.")

    raw_tools = metadata.get("tools", [])
    if raw_tools is None:
        raw_tools = []
    if not isinstance(raw_tools, list):
        raise ValueError("Agent tools must be a YAML list.")
    tools = []
    for tool in raw_tools:
        if tool is None or tool == "":
            continue
        if not isinstance(tool, str) or not tool.strip():
            raise ValueError("Agent tool names must be non-empty text.")
        tools.append(tool.strip())
    if len(set(tools)) != len(tools):
        raise ValueError("Agent tools must not contain duplicates.")
    if mode == "chat" and tools:
        raise ValueError("Agent tools require mode 'agent'; set mode to 'agent' or clear the tool entries.")
    missing_tools = tool_catalog.unknown_tool_names(tools)
    if missing_tools:
        raise ValueError("Unregistered tools: " + ", ".join(missing_tools))

    remind_every_turn = bool(metadata.get("remind_every_turn", False))
    require_tool_call = bool(metadata.get("require_tool_call", False))
    tool_reminder = metadata.get("tool_reminder", "") or ""
    if not isinstance(tool_reminder, str):
        raise ValueError("tool_reminder must be text.")

    prompt = "\n".join(lines[end_index + 1:]).strip("\n")
    if not prompt.strip():
        raise ValueError("The agent prompt body must not be empty.")
    return {
        "id": agent_id,
        "name": name.strip(),
        "description": description.strip(),
        "mode": mode,
        "tools": tools,
        "remind_every_turn": remind_every_turn,
        "tool_reminder": tool_reminder.strip(),
        "require_tool_call": require_tool_call,
        "prompt": prompt,
    }


def tools_section(names: list[str]) -> str:
    """The '## Available Tools' section a save writes into an agent's prompt for these tools
    (agent_library.set_agent_tools), so an editor can show it before the save. Empty for no tools."""
    clean = [name for name in dict.fromkeys(str(name).strip() for name in names) if name and name != "call_subagent"]
    invalid = [name for name in clean if not agent_library.TOOL_NAME_PATTERN.match(name)]
    if invalid:
        raise ValueError(f"Invalid tool names: {', '.join(invalid)}")
    if not clean:
        return ""
    tool_catalog.load_tools()
    return "\n".join(agent_library._render_tools_section(clean))


def tool_instructions(tool: str) -> str:
    tool_catalog.load_tools()
    meta = tool_catalog.registry.get(tool)
    if not meta:
        raise ValueError(f"Tool not registered: {tool}")
    description = meta["description"]
    description = "\n".join(description) if isinstance(description, list) else str(description or "")
    parts = [f"## Tool: {tool}", description or "No tool documentation is available."]
    params = tool_catalog.tool_parameters(tool)
    if params:
        parts.append("")
        parts.append("Parameters:")
        for p in params:
            label = f"{p['name']} (required)" if p["required"] else p["name"]
            desc = p.get("description", "")
            if not p["required"] and "default" in p and desc and f"Default {p['default']}" not in desc:
                desc += f" Default {p['default']}."
            parts.append(f"- {label}: {desc}" if desc else f"- {label}")
    parts.append("")
    parts.append("Return format: See the tool documentation above. If it does not specify a format, "
                 "inspect the actual result; do not assume JSON.")
    return "\n".join(parts)


# --- Choices ------------------------------------------------------------------------------------------

_lock = threading.Lock()
_templates_lock = threading.Lock()
_VARIABLE = re.compile(r"^[A-Z][A-Z0-9 _-]{0,63}$")
_TEMPLATE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _-]{0,63}$")


def _path():
    path = ROOT / "prompt_starter_choices.yaml"
    if path.is_symlink():
        raise ValueError("Prompt Starter choices cannot be a symbolic link.")
    return path


def _validate(choices):
    if not isinstance(choices, dict) or len(choices) > 100:
        raise ValueError("Prompt Starter choices must contain at most 100 variables.")
    for key, values in choices.items():
        if not isinstance(key, str) or not _VARIABLE.fullmatch(key):
            raise ValueError("Variable names must use uppercase letters, digits, spaces, hyphens or underscores.")
        if not isinstance(values, list) or len(values) > 100:
            raise ValueError(f"{key} must have at most 100 choices.")
        if any(not isinstance(value, str) or not value.strip() or len(value) > 2000 for value in values):
            raise ValueError(f"Choices for {key} must be nonempty text of at most 2000 characters.")
        if len(set(values)) != len(values):
            raise ValueError(f"Duplicate choices for {key} are not allowed.")
    if len(yaml.safe_dump(choices, allow_unicode=True).encode("utf-8")) > 1_000_000:
        raise ValueError("Prompt Starter choices must be at most 1 MB.")
    return choices


def get_choices():
    path = _path()
    if not path.exists():
        return {}
    return _validate(yaml.safe_load(path.read_text(encoding="utf-8")))


def _write_choices(choices):
    _validate(choices)
    path = _path()
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="", dir=path.parent, delete=False) as handle:
            temporary = handle.name
            yaml.safe_dump(choices, handle, sort_keys=True, allow_unicode=True)
        os.replace(temporary, path)
    finally:
        if temporary and os.path.exists(temporary):
            os.unlink(temporary)


def add_choice(variable, value):
    if not isinstance(value, str):
        raise ValueError("Choice must be text.")
    value = value.strip()
    with _lock:
        choices = get_choices()
        values = choices.setdefault(variable, [])
        if value not in values:
            values.append(value)
        _write_choices(choices)
        return choices


def remove_choice(variable, value):
    if not isinstance(value, str):
        raise ValueError("Choice must be text.")
    value = value.strip()
    with _lock:
        choices = get_choices()
        values = choices.get(variable) or []
        if value not in values:
            raise FileNotFoundError(f"No saved choice to delete for {variable}.")
        values.remove(value)
        if not values:
            del choices[variable]
        _write_choices(choices)
        return choices


# --- Templates ----------------------------------------------------------------------------------------

def _templates_path():
    path = ROOT / "prompt_starter_templates.yaml"
    if path.is_symlink():
        raise ValueError("Prompt Starter templates cannot be a symbolic link.")
    return path


def _validate_templates(templates):
    if not isinstance(templates, list) or len(templates) > 50:
        raise ValueError("At most 50 templates are allowed.")
    names = set()
    for entry in templates:
        if not isinstance(entry, dict):
            raise ValueError("Each template must be a mapping.")
        name = entry.get("name", "")
        if not isinstance(name, str) or not _TEMPLATE_NAME.fullmatch(name):
            raise ValueError("Template names must start with a letter or digit and be at most 64 characters.")
        if name in names:
            raise ValueError(f"Duplicate template name: {name}")
        names.add(name)
        body = entry.get("body", "")
        if not isinstance(body, str) or not body.strip():
            raise ValueError(f"Template '{name}' must have nonempty body text.")
        if len(body.encode("utf-8")) > 500_000:
            raise ValueError(f"Template '{name}' must be at most 500 KB.")
    if len(yaml.safe_dump(templates, allow_unicode=True).encode("utf-8")) > 2_000_000:
        raise ValueError("Templates file must be at most 2 MB.")
    return templates


def _write_templates(templates):
    path = _templates_path()
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="", dir=path.parent, delete=False) as handle:
            temporary = handle.name
            yaml.safe_dump(templates, handle, sort_keys=False, allow_unicode=True)
        os.replace(temporary, path)
    finally:
        if temporary and os.path.exists(temporary):
            os.unlink(temporary)


def get_templates():
    path = _templates_path()
    if not path.exists():
        return []
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if data is None:
        return []
    return _validate_templates(data)


def save_template(name, body):
    if not isinstance(name, str) or not _TEMPLATE_NAME.fullmatch(name):
        raise ValueError("Template name must start with a letter or digit and be at most 64 characters.")
    if not isinstance(body, str) or not body.strip():
        raise ValueError("Template body must not be empty.")
    if len(body.encode("utf-8")) > 500_000:
        raise ValueError("Template body must be at most 500 KB.")
    with _templates_lock:
        templates = get_templates()
        existing = next((t for t in templates if t["name"] == name), None)
        if existing:
            existing["body"] = body
        else:
            templates.append({"name": name, "body": body})
        _validate_templates(templates)
        _write_templates(templates)
    return templates


def delete_template(name):
    with _templates_lock:
        templates = get_templates()
        before = len(templates)
        templates = [t for t in templates if t["name"] != name]
        if len(templates) == before:
            raise FileNotFoundError(f"Template '{name}' not found.")
        _write_templates(templates)
    return templates
