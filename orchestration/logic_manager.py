"""The Manager: one agent above the squads' Leads (spec: orchestration/MANAGER_ORCHESTRATION.md).

The Orchestrator Manager page draws a graph of squads, START -> squad -> ... -> FINISH. The Manager works
inside it the way a Lead works inside its squad's pipeline: each cycle it returns Delegate or Finish as
schema-enforced JSON, Novous checks the move against the graph and runs that squad's whole run, and the
squad's final answer is the task's result. Everything except running a squad, and handing its deliverable to
the next squad in a folder (the handoff), is LeadPattern's.

Files: ``library/manager/manager.json`` (the graph) and ``library/manager/orchestrator-manager.md`` (the
Manager agent, in the same format as a Lead, without tools).
"""

from __future__ import annotations

import json
import os
import re
import time
import uuid
from pathlib import Path
from threading import Event, Lock, Timer
from typing import Any

import yaml

from orchestration.logic_orchestration import (
    LEAD_CAPS,
    LEAD_DEFAULT_MODEL,
    LEAD_START,
    AgentTurnStopped,
    LeadDecisionsExhausted,
    LeadPattern,
    SquadStoppedAtLimit,
    _LeadState,
    _lead_cap,
    _one_line,
    _PatternRun,
    _write_json_atomic,
    agent_library,
    codebuilder_run_state,
    model_profiles,
    run_service,
    squad_registry,
    squad_scratchpad,
    store_artifact,
    subagent_runner,
    telemetry_bus,
)
from orchestration import logic_topic_plan as topic_plans
from orchestration.schemas_orchestration import ManagerSave, OrchestrationRequest, OrchestrationResponse
from parts import interface_parts as part_api

MANAGER_ID = "orchestrator-manager"  # the Manager agent's id; also the label of its runs
MANAGER_FOLDER = "manager"           # library/manager/
MANAGER_FILE = "manager.json"
MANAGER_VERSION = 1
MANAGER_DEFAULT_LIMITS = {"max_cycles": 8, "max_invalid_retries": 2, "lead_timeout_s": 120, "run_timeout_s": 7200}
MANAGER_NODE_DEFAULTS = {"max_calls": 2, "timeout_s": 1800}
TEMPLATE_PATH = Path(__file__).resolve().parent / "templates" / "manager_prompt.md"
# Handoffs: each squad's deliverable, written where the next squad's members can read it as content
# (<root>/<Manager run>/<T#>-<squad>/<squad>.md). orchestration/data/ is not in git.
HANDOFF_ROOT = Path(__file__).resolve().parent / "data" / "manager_handoffs"
# Markdown frontmatter is read by a line parser that strips quotes but does not unescape (as for squads).
_UNSAFE_LABEL = re.compile(r'["\\\r\n]')
_MODEL_PATTERN = re.compile(r"^[A-Za-z0-9._:/-]{1,100}$")
# validate_pipeline speaks of agents; in the Manager's graph the nodes are squads.
_PIPELINE_WORDS = (("Every pipeline node needs an agent id.", "Every node in the graph needs a squad id."),
                   ("An agent can appear only once in the pipeline", "A squad can appear only once in the graph"),
                   (f"The lead '{MANAGER_ID}' cannot be a pipeline node.", "The Manager cannot be a node in its graph."))

MANAGER_DECISION_PROTOCOL = """## Decision protocol (added by Novous)
Each turn Novous gives you the current state of your squads. Reply with one JSON object only.
1. In "assessment", review the latest squad result in two or three sentences: is it usable, and what is still missing?
2. Choose "action":
   - "delegate": give one allowed squad its next objective. Set "agent" to the id of a squad listed under
     Allowed next, write the objective for that squad's Lead in "task", describe the result you need back in
     "expected_output", and set "outcome" to "none".
   - "finish": stop. Set "agent" to "none". Set "outcome" to "complete" only when Finish is allowed and the
     results meet the objective. Set it to "blocked" when the objective cannot be met with the available
     squads or limits.
3. Use "note" for anything you want to remember next turn; otherwise leave it empty.
Never claim work was done that no squad result shows."""
MANAGER_CONSOLIDATION = """## Consolidation (added by Novous)
Your squads have finished (outcome: {outcome}). Write the final answer for the user from the squad results
below, in clear Markdown. Base every statement on those results. If the outcome is not "complete", say plainly
what is missing and why. Do not output JSON."""


def normalize_pipeline(raw: dict[str, Any] | None) -> dict[str, Any]:
    # Imported when used: squads imports orchestration, so a module-level import would be circular.
    from squads.interface_squads import normalize_pipeline as normalize

    return normalize(raw)


def validate_pipeline(pipeline: dict[str, Any], lead: str, members: list[str]) -> list[str]:
    from squads.interface_squads import validate_pipeline as validate

    return validate(pipeline, lead, members)


class ManagerInvalid(ValueError):
    """The Manager cannot be saved or run; ``problems`` lists every reason."""

    def __init__(self, problems: list[str]):
        super().__init__(" ".join(problems))
        self.problems = problems


class ManagerDefinition:
    """``library/manager/``: the graph in manager.json and the Manager agent beside it."""

    @staticmethod
    def folder() -> Path:
        return agent_library.LIBRARY_ROOT / MANAGER_FOLDER

    def definition_path(self) -> Path:
        return self.folder() / MANAGER_FILE

    def agent_path(self) -> Path:
        return self.folder() / f"{MANAGER_ID}.md"

    # --- Reading ------------------------------------------------------------------------

    def read(self) -> dict[str, Any] | None:
        """manager.json, or None before the Manager is first saved."""
        path = self.definition_path()
        if not path.is_file():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError(f"{MANAGER_FILE} cannot be read: {exc}") from exc
        if not isinstance(data, dict):
            raise ValueError(f"{MANAGER_FILE} must be a JSON object.")
        return data

    def read_agent(self) -> dict[str, str]:
        """The Manager agent's name, description, model and prompt (empty values before it is saved)."""
        agent = {"name": "Manager", "description": "", "model": "", "prompt": ""}
        path = self.agent_path()
        if not path.is_file():
            return agent
        lines = path.read_text(encoding="utf-8-sig").splitlines()
        end = next((index for index, line in enumerate(lines[1:], 1) if line.strip() == "---"), 0) \
            if lines and lines[0].strip() == "---" else 0
        meta = yaml.safe_load("\n".join(lines[1:end])) if end else {}
        meta = meta if isinstance(meta, dict) else {}
        agent.update({key: str(meta.get(key) or agent[key]) for key in ("name", "description", "model")})
        agent["prompt"] = "\n".join(lines[end + 1:] if end else lines).strip("\n")
        return agent

    @staticmethod
    def shaped(data: dict[str, Any]) -> dict[str, Any]:
        pipeline = normalize_pipeline(data.get("pipeline") if isinstance(data.get("pipeline"), dict) else None)
        return {
            "version": MANAGER_VERSION,
            "name": str(data.get("name") or "Manager"),
            "description": str(data.get("description") or ""),
            "objective": str(data.get("objective") or ""),
            "manager": MANAGER_ID,
            "squads": [node.get("agent") for node in pipeline["nodes"] if isinstance(node, dict)],
            "pipeline": pipeline,
        }

    @staticmethod
    def squads() -> list[dict[str, Any]]:
        """Every registered squad as the Orchestrator Manager lists it, with whether the Manager can run it."""
        found = []
        for squad in squad_registry.list_squads():
            lead = str(squad.get("primary_agent") or "")
            problem = "" if lead else "It has no Lead; give it one in Squad Developer."
            if not problem:
                try:
                    run_service.check_runnable(squad)
                except ValueError as exc:
                    problem = str(exc)
            lead_name = lead
            if lead:
                try:
                    meta, _ = subagent_runner.load_agent(lead)
                    lead_name = str(meta.get("name") or lead)
                except (FileNotFoundError, OSError, ValueError):
                    pass
            members = [str(member) for member in squad.get("subagents") or []]
            in_kind, out_kind = ManagerDefinition.squad_contracts(members)
            found.append({
                "id": squad["squad_id"],
                "name": str(squad.get("name") or squad["squad_id"]),
                "description": str(squad.get("description") or ""),
                "objective": str(squad.get("objective") or ""),
                "lead": lead,
                "lead_name": lead_name,
                "members": members,
                "pattern": str(squad.get("default_pattern") or ""),
                "health": str((squad.get("metrics") or {}).get("last_status") or ""),
                "runnable": not problem,
                "problem": problem,
                # Novus7: the squad's input/output contract, from its first and last part members ("" when none).
                "input_contract": in_kind,
                "output_contract": out_kind,
            })
        return sorted(found, key=lambda squad: squad["name"].lower())

    @staticmethod
    def squad_contracts(members: list[str]) -> tuple[str, str]:
        """A squad's input and output contract kinds, taken from its first and last part members
        (empty strings when the squad has no part members)."""
        in_kind = out_kind = ""
        for member in members:
            if part_api.is_part(member):
                in_kind = part_api.read_definition(member).input_contract.kind
                break
        for member in reversed(members):
            if part_api.is_part(member):
                out_kind = part_api.read_definition(member).output_contract.kind
                break
        return in_kind, out_kind

    def describe(self) -> dict[str, Any]:
        """What the Orchestrator Manager page shows: the graph, the agent, every squad and what is wrong."""
        problems: list[str] = []
        try:
            data = self.read()
        except ValueError as exc:
            data, problems = None, [str(exc)]
        definition = self.shaped(data or {})
        agent = self.read_agent()
        squads = self.squads()
        known = {squad["id"]: squad for squad in squads}
        problems += self.problems(definition["name"], definition["description"], agent["model"], agent["prompt"],
                                  definition["pipeline"], known)
        return {
            "exists": data is not None,
            "manager_id": MANAGER_ID,
            "definition": definition,
            "agent": agent,
            "squads": squads,
            "missing": [squad_id for squad_id in definition["squads"] if squad_id not in known],
            "problems": list(dict.fromkeys(problems)),
            "defaults": {"node": MANAGER_NODE_DEFAULTS, "limits": MANAGER_DEFAULT_LIMITS, "model": LEAD_DEFAULT_MODEL},
        }

    # --- Checking -------------------------------------------------------------------------

    @staticmethod
    def problems(name: str, description: str, model: str, prompt: str, pipeline: dict[str, Any],
                 squads: dict[str, dict[str, Any]]) -> list[str]:
        """Every reason the Manager cannot be saved or run, as messages for the page (empty when it can)."""
        errors: list[str] = []
        if not name.strip():
            errors.append("The Manager needs a name.")
        for label, value in (("name", name), ("description", description)):
            if _UNSAFE_LABEL.search(value):
                errors.append(f"The Manager's {label} cannot contain double quotes, backslashes or line breaks.")
        if model and not _MODEL_PATTERN.match(model):
            errors.append(f"'{model}' is not a valid model name.")
        if not prompt.strip():
            errors.append("The Manager needs a prompt: use Load template, then edit it.")
        nodes = [node for node in pipeline.get("nodes") or [] if isinstance(node, dict)]
        ids = [node.get("agent") for node in nodes if isinstance(node.get("agent"), str) and node.get("agent")]
        if not nodes:
            errors.append("Add at least one squad to the Manager's graph.")
            return errors
        for squad_id in dict.fromkeys(ids):
            squad = squads.get(squad_id)
            if squad is None:
                errors.append(f"The squad '{squad_id}' no longer exists; remove it from the graph.")
            elif not squad["runnable"]:
                errors.append(f"The squad '{squad_id}' cannot run: {squad['problem']}")
        for message in validate_pipeline(pipeline, MANAGER_ID, list(dict.fromkeys(ids))):
            for old, new in _PIPELINE_WORDS:
                message = message.replace(old, new)
            errors.append(message)
        # Novus7: a squad's output contract must satisfy the next squad's input contract on each edge. Only
        # checked when both squads have part-derived contracts; squads without parts are not constrained.
        for source, target in (tuple(edge) for edge in pipeline.get("edges") or [] if len(edge) == 2):
            producer, consumer = squads.get(source), squads.get(target)
            if not producer or not consumer:
                continue
            out_kind = str(producer.get("output_contract") or "")
            in_kind = str(consumer.get("input_contract") or "")
            if out_kind and in_kind and out_kind != in_kind and in_kind not in ("any",):
                errors.append(
                    f"Contract mismatch on {source} -> {target}: {source} produces '{out_kind}', but {target} "
                    f"needs '{in_kind}'. Reorder the graph or insert a squad that converts between them.")
        return list(dict.fromkeys(errors))

    # --- Saving ---------------------------------------------------------------------------

    @staticmethod
    def render_agent(name: str, description: str, model: str, prompt: str) -> str:
        return "\n".join([
            "---", f"id: {MANAGER_ID}", f"name: {json.dumps(name, ensure_ascii=False)}",
            f"description: {json.dumps(description, ensure_ascii=False)}", "mode: agent",
            f"model: {json.dumps(model)}", "environment: workspace", "version: 1", "tools: []", "---",
            "", prompt.strip("\n"), "",
        ])

    def save(self, request: ManagerSave) -> dict[str, Any]:
        """Check everything, then write the agent and manager.json last; on failure both are restored."""
        name, description = " ".join(request.name.split()), " ".join(request.description.split())
        model = request.model.strip()
        pipeline = normalize_pipeline(request.pipeline)
        squads = {squad["id"]: squad for squad in self.squads()}
        errors = self.problems(name, description, model, request.prompt, pipeline, squads)
        if errors:
            raise ManagerInvalid(errors)
        data = {**self.shaped({"name": name, "description": description, "objective": request.objective.strip(),
                               "pipeline": pipeline})}
        paths = (self.agent_path(), self.definition_path())
        before = {path: path.read_bytes() if path.is_file() else None for path in paths}
        try:
            self.folder().mkdir(parents=True, exist_ok=True)
            temp = self.agent_path().with_suffix(".md.tmp")
            temp.write_text(self.render_agent(name, description, model or LEAD_DEFAULT_MODEL, request.prompt),
                            encoding="utf-8", newline="\n")
            os.replace(temp, self.agent_path())
            _write_json_atomic(self.definition_path(), data)
        except Exception:
            for path, content in before.items():
                if content is None:
                    path.unlink(missing_ok=True)
                else:
                    path.write_bytes(content)
            raise
        return self.describe()

    @staticmethod
    def template() -> str:
        return TEMPLATE_PATH.read_text(encoding="utf-8")


manager_definition = ManagerDefinition()


# --- Runs -----------------------------------------------------------------------------------

class _ManagerState(_LeadState):
    """A Lead run's state with squads for members. ``_LeadState.__init__`` is not called: it loads agent files."""

    def __init__(self, run: _PatternRun, definition: dict[str, Any], squads: dict[str, dict[str, Any]]):
        pipeline = normalize_pipeline(definition.get("pipeline"))
        self.run = run
        self.objective = run.request.user_query
        self.lead = MANAGER_ID
        self.members = [node["agent"] for node in pipeline["nodes"]]
        self.edges = [tuple(edge) for edge in pipeline["edges"]]
        self.nodes = {node["agent"]: node for node in pipeline["nodes"]}
        self.limits = {**MANAGER_DEFAULT_LIMITS, **(pipeline.get("limits") or {})}
        self.micro = {}
        self.squad_id = ""
        self.position = LEAD_START
        self.tasks = []
        self.results = {}
        self.outputs = {}
        self.work_texts = {}
        # Artifact ids (orchestration_engine artifacts), as in _LeadState.
        self.result_artifacts, self.output_artifacts, self.input_artifact = {}, {}, None
        self.notes = []
        self.cycle = 0
        self.outcome = ""
        self.started = time.monotonic()
        self.deadline = self.started + float(self.limits["run_timeout_s"])
        self.final_failed = False
        self.previous_sections = {}
        self.knowledge_branch = ""
        self.squad_objective = str(definition.get("objective") or "")
        self.knowledge_text = None
        meta, body = subagent_runner.load_agent(MANAGER_ID)
        profile = subagent_runner._build_profile(MANAGER_ID, meta, body)
        self.lead_prompt = profile.system_prompt
        self.lead_model = profile.model or LEAD_DEFAULT_MODEL
        self.lead_num_ctx = model_profiles.effective(self.lead_model)["num_ctx"]
        self.squads = {squad_id: squads[squad_id] for squad_id in self.members}
        self.roles = {squad_id: _one_line(squad["objective"] or squad["description"] or squad["name"], 160)
                      for squad_id, squad in self.squads.items()}
        self.tools = {squad_id: [] for squad_id in self.members}
        self.member_prompts, self.member_models, self.reminders, self.skills = {}, {}, {}, {}
        self.output_folder = self.assets_folder = ""
        self.folder_choosers = []
        # For the handoff: each successful squad task's deliverable (the squad's last agent result, or its
        # answer) and the folder the squad saved its files in, if it chose one.
        self.deliverables: dict[str, str] = {}
        self.output_folders: dict[str, str] = {}
        # The deliverable's artifact in the squad's own run, and the handoff artifact made from it here.
        self.deliverable_artifacts: dict[str, str] = {}
        self.handoff_artifacts: dict[str, str] = {}

    def max_calls(self, agent: str) -> int:
        return int(self.nodes.get(agent, {}).get("max_calls") or MANAGER_NODE_DEFAULTS["max_calls"])


class ManagerRuns:
    """Starts Manager runs and knows which squad run each one is waiting on, so a cancel reaches it."""

    def __init__(self) -> None:
        self._children: dict[str, str] = {}
        self._lock = Lock()

    def start(self, user_query: str, parameters: dict[str, Any]) -> dict[str, str]:
        problems = manager_definition.describe()["problems"]
        if problems:
            raise ManagerInvalid(problems)
        request = OrchestrationRequest(user_query=user_query, parameters=dict(parameters or {}),
                                       primary_agent=MANAGER_ID)
        trace_id = run_service.start_job(request, ManagerPattern().execute)
        return {"trace_id": trace_id, "squad_id": MANAGER_ID}

    def attach(self, parent: str, child: str) -> None:
        with self._lock:
            self._children[parent] = child
        if codebuilder_run_state.is_cancelled(parent):
            codebuilder_run_state.cancel(child)

    def detach(self, parent: str) -> None:
        with self._lock:
            self._children.pop(parent, None)

    def child_of(self, parent: str) -> str:
        with self._lock:
            return self._children.get(parent, "")

    def cancel_child(self, parent: str) -> bool:
        """Cancel the squad run a Manager run is waiting on (called with the Manager run's own cancel)."""
        child = self.child_of(parent)
        return bool(child) and codebuilder_run_state.cancel(child)


manager_runs = ManagerRuns()


class ManagerPattern(LeadPattern):
    """The Lead pattern one level up: the Manager chooses squads in its graph; each task is one squad run."""

    name = "manager"
    decision_protocol = MANAGER_DECISION_PROTOCOL
    consolidation = MANAGER_CONSOLIDATION

    def execute(self, request: OrchestrationRequest) -> OrchestrationResponse:
        request.trace_id = request.trace_id or f"tr_{uuid.uuid4().hex}"
        request.primary_agent = MANAGER_ID
        run = _PatternRun(request, None)  # no squad id: the Manager's runs add nothing to squad metrics
        squad_scratchpad.begin(run.trace_id, MANAGER_ID, request.user_query)
        telemetry_bus.log_event(run.trace_id, "RUN_STARTED", "orchestrator", MANAGER_ID,
                                {"squad_id": MANAGER_ID, "pattern": self.name})
        state: _ManagerState | None = None
        try:
            definition = manager_definition.read()
            if definition is None:
                raise ValueError("The Manager has not been saved yet; set it up in the Orchestrator Manager.")
            definition = manager_definition.shaped(definition)
            agent = manager_definition.read_agent()
            squads = {squad["id"]: squad for squad in manager_definition.squads()}
            problems = manager_definition.problems(definition["name"], definition["description"], agent["model"],
                                                   agent["prompt"], definition["pipeline"], squads)
            if problems:
                raise ManagerInvalid(problems)
            state = _ManagerState(run, definition, squads)
            self._given_topic_plan(state)
            status, final_answer = self._run_cycles(state)
        except LeadDecisionsExhausted as exc:
            status, final_answer = "error", f"Workflow stopped (manager_invalid_decisions): {exc}"
            self._record_failure(run, final_answer)
        except Exception as exc:
            status, final_answer = "error", f"Workflow failed: {exc}"
            self._record_failure(run, final_answer)
        payload = {
            "ledger": [dict(task) for task in state.tasks] if state else [],
            "position": state.position if state else LEAD_START,
            "outcome": state.outcome if state else "",
            "cycles": state.cycle if state else 0,
        }
        return self._finish(run, status, final_answer, payload, {})

    @staticmethod
    def _given_topic_plan(state: _LeadState) -> None:
        """A Topic Explorer run the request names (the picker's ``topic_plan_run``, or a run id in the request):
        every squad run gets it as ``parameters["topic_plan_run"]``, so a squad that takes a topic plan starts
        from it, and the Manager is told so. A run whose plan cannot be read is reported, not handed on."""
        request = state.run.request
        parameters = dict(request.parameters or {})
        run_id = str(parameters.pop(topic_plans.PARAMETER, "") or "").strip() or topic_plans.find_run_id(request.user_query)
        state.topic_plan_note = ""
        if not run_id:
            return
        plan, problem = topic_plans.load_from_run(run_id)
        if plan is None:
            request.parameters = parameters
            state.topic_plan_note = f"The request names Topic Explorer run {run_id}, but its plan cannot be used: {problem}"
            squad_scratchpad.post(state.run.trace_id, MANAGER_ID, "note", "Topic plan not used", state.topic_plan_note)
            return
        request.parameters = {**parameters, topic_plans.PARAMETER: run_id}
        takers = [squad_id for squad_id in state.members
                  if any(isinstance(node, dict) and node.get(topic_plans.NODE_KEY)
                         for node in (((squad_registry.get_squad(squad_id) or {}).get("pipeline") or {}).get("nodes") or []))]
        state.topic_plan_note = (
            f"Topic plan given: Topic Explorer run {run_id}, topic \"{plan['topic']}\", {len(plan['subtopics'])} "
            f"subtopics, {topic_plans.calls_total(plan)} exact calls. Every squad run receives it"
            + (f"; {', '.join(takers)} start{'s' if len(takers) == 1 else ''} from it, so Topic Explorer is not "
               "needed for this request." if takers else "."))
        squad_scratchpad.post(state.run.trace_id, MANAGER_ID, "note", "Topic plan", state.topic_plan_note)

    def _cycle_sections(self, state: _LeadState) -> list[tuple[str, str]]:
        """The Lead's sections, with a table of squads in place of the squad's agents."""
        table = ["| squad | what it does | lead | calls | last status |"]
        squads = getattr(state, "squads", {})
        for squad_id in state.members:
            mine = [task for task in state.tasks if task["agent"] == squad_id]
            lead = (squads.get(squad_id) or {}).get("lead_name") or "-"
            table.append(f"| {squad_id} | {state.roles.get(squad_id) or '-'} | {lead} "
                         f"| {len(mine)}/{state.max_calls(squad_id)} | {mine[-1]['status'] if mine else '-'} |")
        renamed = {"Squad agents": ("Squads", "\n".join(table)), "Lead notes": ("Manager notes", None)}
        sections = []
        for name, text in super()._cycle_sections(state):
            new_name, new_text = renamed.get(name, (name, None))
            sections.append((new_name, text if new_text is None else new_text))
            if name == "Objective" and getattr(state, "topic_plan_note", ""):
                sections.append(("Topic plan", state.topic_plan_note))
        return sections

    def _consolidate(self, state: _LeadState) -> str:
        """A run in which a squad stopped at its run limit (SquadStoppedAtLimit) is incomplete, even when the Manager
        finished with "complete": its final answer then says what is missing, and the run's status is incomplete."""
        if state.outcome == "complete" and any(task["status"] == "incomplete" for task in state.tasks):
            state.outcome = "incomplete"
        return super()._consolidate(state)

    @staticmethod
    def _prepare_task(state: _LeadState, task: dict[str, Any]) -> None:
        # The squad run's trace id is known before it starts, so its task entry can link to it.
        task["child_trace_id"] = f"tr_{uuid.uuid4().hex}"

    @staticmethod
    def _handoff(state: _LeadState, previous: dict[str, Any]) -> tuple[str, int] | None:
        """Write the previous squad's deliverable as the only file of a folder of its own, so the next squad's
        content window can offer it: (folder, characters), or None when there is nothing to hand over or it could
        not be written (the next squad then has the result as text only, in "From the Manager")."""
        deliverables = getattr(state, "deliverables", {})
        text = str(deliverables.get(previous["id"]) or state.outputs.get(previous["id"]) or "").strip()
        if not text:
            return None
        parent = state.run.trace_id
        # The same deliverable as an artifact of this Manager run, derived from the squad run's own work.
        handed = store_artifact(text, run_id=parent, kind="manager_handoff", agent=MANAGER_ID, task_id=previous["id"],
                                title=f"{previous['id']} {previous['agent']} deliverable",
                                parent_id=getattr(state, "deliverable_artifacts", {}).get(previous["id"], ""))
        if handed and hasattr(state, "handoff_artifacts"):
            state.handoff_artifacts[previous["id"]] = handed["artifact_id"]
        folder = HANDOFF_ROOT / parent / f"{previous['id']}-{previous['agent']}"
        try:
            folder.mkdir(parents=True, exist_ok=True)
            # Only the deliverable: a content reader would take any header or metadata file for content.
            (folder / f"{previous['agent']}.md").write_text(text + "\n", encoding="utf-8")
        except OSError as exc:
            squad_scratchpad.post(parent, MANAGER_ID, "note", "Handoff folder",
                                  f"Not written ({exc}); the next squad gets {previous['id']}'s result as text only.")
            return None
        squad_scratchpad.post(parent, MANAGER_ID, "note", "Handoff folder",
                              f"{folder.as_posix()}\n{previous['id']} ({previous['agent']})'s result, {len(text)} "
                              "characters: offered when the next squad asks for a content folder.")
        return str(folder), len(text)

    def _run_task(self, state: _LeadState, task: dict[str, Any],
                  previous: dict[str, Any] | None) -> tuple[str | None, Exception | None]:
        """Run the chosen squad's whole run on this thread (never through run_service.start: its one worker
        is this run's). Its final answer is the result; its status decides the task's."""
        squad_id, child, parent = task["agent"], task["child_trace_id"], state.run.trace_id
        brief: dict[str, Any] = {"task_id": task["id"], "expected_output": task["expected_output"]}
        if previous:
            brief["input"] = _lead_cap(state.outputs.get(previous["id"]) or state.results.get(previous["id"]),
                                       LEAD_CAPS["latest"])
            brief["input_from"] = f"{previous['id']}, {previous['agent']}"
            produced = str((state.squads.get(previous["agent"]) or {}).get("output_contract") or "")
            if produced:
                brief["produced_contract"] = produced
        parameters: dict[str, Any] = {**(state.run.request.parameters or {}), "manager": brief}
        if previous:
            handoff = self._handoff(state, previous)
            if handoff:
                brief["handoff_folder"], brief["handoff_chars"] = handoff
                parameters["suggested_assets_folder"] = handoff[0]
            if state.handoff_artifacts.get(previous["id"]):
                # The whole deliverable, for squad members that can read artifacts (brief["input"] is cut).
                brief["input_artifact_id"] = state.handoff_artifacts[previous["id"]]
            if state.output_folders.get(previous["id"]):
                brief["previous_output_folder"] = state.output_folders[previous["id"]]
        request = OrchestrationRequest(squad_id=squad_id, user_query=task["task"], trace_id=child,
                                       parameters=parameters)
        codebuilder_run_state.begin(child, "", user_query=task["task"])
        telemetry_bus.initialize_trace(child)
        node_timeout = float(state.nodes.get(squad_id, {}).get("timeout_s") or MANAGER_NODE_DEFAULTS["timeout_s"])
        timeout = max(1.0, min(node_timeout, state.deadline - time.monotonic()))
        timed_out = Event()

        def stop() -> None:
            timed_out.set()
            codebuilder_run_state.cancel(child)

        timer = Timer(timeout, stop)
        timer.daemon = True
        manager_runs.attach(parent, child)
        timer.start()
        try:
            response = run_service.run_guarded(request)
        finally:
            timer.cancel()
            manager_runs.detach(parent)
        if response is None:
            return None, RuntimeError(f"The {squad_id} squad's run crashed; see its run {child}.")
        answer = str(response.final_answer or "").strip()
        if response.status == "success":
            if not answer:
                return None, RuntimeError(f"The {squad_id} squad returned an empty answer.")
            payload = response.result_payload if isinstance(response.result_payload, dict) else {}
            work = payload.get("last_work") if isinstance(payload.get("last_work"), dict) else {}
            state.deliverables[task["id"]] = str(work.get("text") or "").strip() or answer
            if payload.get("last_work_artifact_id"):
                state.deliverable_artifacts[task["id"]] = str(payload["last_work_artifact_id"])
            if str(payload.get("output_folder") or "").strip():
                state.output_folders[task["id"]] = str(payload["output_folder"]).strip()
            return answer, None
        if response.status == "cancelled":
            if timed_out.is_set() and not codebuilder_run_state.is_cancelled(parent):
                return None, AgentTurnStopped("timed_out", f"The {squad_id} squad did not finish within "
                                                           f"{timeout:.0f} s (timeout_s).", answer)
            return None, AgentTurnStopped("cancelled", f"The {squad_id} squad's run was cancelled.", answer)
        if response.status == "incomplete":
            payload = response.result_payload if isinstance(response.result_payload, dict) else {}
            work = payload.get("last_work") if isinstance(payload.get("last_work"), dict) else {}
            report = str(work.get("text") or "").strip() if work.get("task_id") == "report" else ""
            if payload.get("outcome") == "limit_reached" and report:
                # The Research Squad stopped at its run limit with its report built (blank slots for what it did not
                # reach): the report is kept as the deliverable and the squad is not sent again (SquadStoppedAtLimit).
                state.deliverables[task["id"]] = report
                if payload.get("last_work_artifact_id"):
                    state.deliverable_artifacts[task["id"]] = str(payload["last_work_artifact_id"])
                return None, SquadStoppedAtLimit(
                    f"The {squad_id} squad stopped at its run limit (time or cycles) before it finished. Its report is "
                    "kept as the deliverable, and the squad is not sent again: a rerun would stop at the same limit. "
                    f"Its answer:\n{_lead_cap(answer, LEAD_CAPS['latest'])}")
            return None, RuntimeError(f"The {squad_id} squad finished without completing its objective. Its answer:\n"
                                      f"{_lead_cap(answer, LEAD_CAPS['latest'])}")
        return None, RuntimeError(f"The {squad_id} squad's run ended with an error: {_lead_cap(answer, 1000)}")
