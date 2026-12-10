/**
 * Run Inspector data model (orchestration_engine/telemetry/README.md, "Run Inspector").
 *
 * Joins what each part of Novous recorded for one run into what the Inspector shows. Pure functions with no
 * imports and no DOM: the page fetches the data and passes it in (the Lead's model calls come from
 * /static/js/squad_context_model.js `buildCalls`, each given a `label` by `callLabel`), so node can test every join.
 *
 * Sources: telemetry events, results and exact requests (the run archive); squad scratchpad entries; artifacts.
 * Every derived item carries a provenance:
 *   recorded       stored as it happened (an entry, an event, an archived request, an artifact)
 *   reconstructed  put together here from recorded pieces (for example a tool call matched to a task by order)
 *   not recorded   Novous kept nothing for it in this run (older runs, or calls Phase 1 does not archive)
 */

export const RECORDED = 'recorded';
export const RECONSTRUCTED = 'reconstructed';
export const MISSING = 'not recorded';

const TOOL_START = 'TOOL_CALL_START';
const TOOL_END = 'TOOL_CALL_END';

export function parseJson(text) {
  try {
    const value = JSON.parse(text);
    return value && typeof value === 'object' ? value : null;
  } catch {
    return null;
  }
}

const seqOf = event => Number(event?.sequence) || 0;
const dataOf = event => event?.data || {};

/** "T3 handoff (done)", "T3 check ..." -> "T3" ('' when the title names no task). */
export function taskIdOf(title) {
  const match = /^(T\d+)\b/.exec(String(title || ''));
  return match ? match[1] : '';
}

/** `run-abc.A7` -> `A7`; ids already short stay as they are. */
export function shortArtifactId(artifactId) {
  const text = String(artifactId || '');
  const at = text.lastIndexOf('.A');
  return at >= 0 ? text.slice(at + 1) : text;
}

// --- runs ----------------------------------------------------------------------------------

/**
 * One list of runs from the telemetry archive and the squad scratchpad (which also holds runs from before
 * the archive existed), newest first. Each: {run_id, squad_id, status, query, pattern, started_at,
 * finished_at, inArchive, inScratchpad}.
 */
export function mergeRuns(archived, scratchpads) {
  const byId = new Map();
  for (const run of scratchpads || []) {
    if (!run?.run_id) continue;
    byId.set(run.run_id, {
      run_id: run.run_id, squad_id: run.squad_id || '', status: run.status || '', query: run.query || '',
      pattern: '', started_at: run.created_at || '', finished_at: '', inArchive: false, inScratchpad: true,
    });
  }
  for (const run of archived || []) {
    if (!run?.run_id) continue;
    const known = byId.get(run.run_id);
    // The scratchpad knows when a "running" run was cut off by a restart ("interrupted"); the archive does not.
    const status = run.status && run.status !== 'running' ? run.status : known?.status || run.status || '';
    byId.set(run.run_id, {
      run_id: run.run_id, squad_id: run.squad_id || known?.squad_id || '', status,
      query: run.query || known?.query || '', pattern: run.pattern || '',
      started_at: run.started_at || known?.started_at || run.updated_at || '', finished_at: run.finished_at || '',
      inArchive: true, inScratchpad: Boolean(known),
    });
  }
  return [...byId.values()].sort((a, b) => String(b.started_at).localeCompare(String(a.started_at)));
}

/** Known events plus newly received ones, one per sequence number, in order (live streams repeat history). */
export function mergeEvents(existing, incoming) {
  const bySeq = new Map();
  for (const event of [...(existing || []), ...(incoming || [])]) {
    if (seqOf(event) > 0) bySeq.set(seqOf(event), event);
  }
  return [...bySeq.values()].sort((a, b) => seqOf(a) - seqOf(b));
}

/** RUN_COMPLETE's duration and status, when the run finished while the archive was recording. */
export function runOutcome(events) {
  const done = [...(events || [])].reverse().find(event => event.event_type === 'RUN_COMPLETE');
  return done ? { status: dataOf(done).status || '', durationMs: dataOf(done).duration_ms ?? null, at: done.timestamp }
    : null;
}

// --- tool calls ------------------------------------------------------------------------------

/**
 * Tool calls from TOOL_CALL_START / TOOL_CALL_END events (sender: the calling agent; receiver: the tool),
 * each end paired with the oldest open start of the same agent and tool.
 * Each: {tool, agent, status, durationMs, errorKind, startSeq, endSeq, time}.
 */
export function toolCalls(events) {
  const calls = [];
  const open = new Map();
  for (const event of events || []) {
    if (event.event_type !== TOOL_START && event.event_type !== TOOL_END) continue;
    const tool = dataOf(event).tool_name || event.receiver || '';
    const key = `${event.sender}\u0000${tool}`;
    if (event.event_type === TOOL_START) {
      const call = { tool, agent: event.sender || '', status: 'running', durationMs: null, errorKind: '',
        startSeq: seqOf(event), endSeq: null, time: event.timestamp || '' };
      calls.push(call);
      open.set(key, [...(open.get(key) || []), call]);
    } else {
      const waiting = open.get(key) || [];
      const call = waiting.shift() || { tool, agent: event.sender || '', startSeq: null, time: event.timestamp || '' };
      if (!waiting.length) open.delete(key);
      if (!calls.includes(call)) calls.push(call);
      Object.assign(call, { status: dataOf(event).status || 'done', durationMs: dataOf(event).duration_ms ?? null,
        errorKind: dataOf(event).error_kind || '', endSeq: seqOf(event) });
    }
  }
  return calls;
}

/**
 * Each task's span of event sequence numbers, from its first TASK_STATUS (running) to the next one that is not
 * running: {start, end (null while running), cycle, childRun, status}. Tasks run one at a time, so a tool call
 * inside a span belongs to that task.
 */
export function taskSpans(events) {
  const spans = new Map();
  for (const event of events || []) {
    if (event.event_type !== 'TASK_STATUS') continue;
    const data = dataOf(event);
    if (!data.task_id) continue;
    const span = spans.get(data.task_id) || { start: seqOf(event), end: null, cycle: data.cycle ?? null,
      childRun: '', status: data.status || '' };
    if (data.child_trace_id) span.childRun = data.child_trace_id;
    if (data.cycle !== undefined) span.cycle = data.cycle;
    span.status = data.status || span.status;
    if (data.status && data.status !== 'running') span.end = seqOf(event);
    spans.set(data.task_id, span);
  }
  return spans;
}

// --- steps (the timeline) ---------------------------------------------------------------------

/** Step kinds that are tasks: a member's model call, a Manager's squad run, or a Novous step run by code. */
const TASK_KINDS = new Set(['member', 'squad', 'step']);
export const isTask = step => TASK_KINDS.has(step?.kind);

const NO_CALL_NOTE = 'Run by Novous code (a step such as build-references, the knowledge search or the save-file '
  + 'step): this task made no model call, so it had no context window or exact request.';

/** Entries in posting order: by `seq`, then timestamp (as squad_context_model.js `chronological`). */
function inPostingOrder(entries) {
  return [...(entries || [])].sort((a, b) =>
    (a.seq ?? 0) - (b.seq ?? 0) || String(a.created_at).localeCompare(String(b.created_at)));
}

/**
 * `calls` plus one 'step' call for each task entry no call covers. buildCalls lists model calls only, so a task
 * Novous ran in code (it posts a task and a result entry, but no context entry) would be missing from the timeline.
 */
function withCodeSteps(calls, entries) {
  const ordered = inPostingOrder(entries);
  const covered = new Set(calls.filter(isTask).map(call => call.taskId));
  const results = new Map(ordered.filter(entry => entry.kind === 'result').map(entry => [taskIdOf(entry.title), entry]));
  const added = ordered.filter(entry => entry.kind === 'task' && taskIdOf(entry.title) && !covered.has(taskIdOf(entry.title)))
    .map(task => {
      const taskId = taskIdOf(task.title);
      const result = results.get(taskId) || null;
      const agent = /->\s*(\S+)\s*$/.exec(String(task.title || ''))?.[1] || '';
      return { entryId: task.id, title: task.title, agent, kind: 'step', cycle: null, taskId, context: null,
        decisions: [], task, result, answer: null, measured: null, label: `${taskId} ${agent}`,
        status: result ? (/\((\w+)\)\s*$/.exec(String(result.title || ''))?.[1] || 'done') : 'running' };
    });
  if (!added.length) return calls;
  const place = new Map(ordered.map((entry, index) => [entry.id, index]));
  return [...calls, ...added].sort((a, b) => (place.get(a.entryId) ?? 0) - (place.get(b.entryId) ?? 0));
}

function requestsForCall(call, requests) {
  const own = (requests || []).filter(item => item.agent === call.agent);
  if (call.kind === 'member') return own.filter(item => item.task_id === call.taskId);
  if (call.kind === 'lead') return own.filter(item => String(item.call_key || '').endsWith(`:C${call.cycle}:decide`));
  if (call.kind === 'consolidation') return own.filter(item => String(item.call_key || '').endsWith(':answer'));
  return [];
}

/**
 * The run's steps, oldest first. Lead and Manager runs: one per model call from `calls` (Lead cycles, member
 * tasks, the consolidation, a Manager's squad tasks) plus one 'step' per task Novous ran in code (no model call),
 * each joined with its tool calls, handoff record, checks,
 * exact requests, context usage and artifacts. Other runs: from the archived execution trace, or failing that
 * from the agents' start messages.
 *
 * Each step: {id, kind, label, agent, taskId, cycle, status, call, task, result, handoff, checks, tools,
 * helpers, requests, usage, artifacts, childRun, startedAt, endedAt, provenance}.
 */
export function buildSteps({ calls = [], entries = [], events = [], requests = [], artifacts = [], result = null } = {}) {
  if (calls.length) return callSteps({ calls, entries, events, requests, artifacts });
  const trace = result?.execution_trace || [];
  if (trace.length) return trace.map(item => blankStep({
    id: `trace-${item.step_number}`, kind: 'trace', label: `${item.step_number} ${item.agent_id} · ${item.phase}`,
    agent: item.agent_id || '', status: String(item.status || '').toLowerCase(), startedAt: item.timestamp || '',
    note: [item.details, item.error_reason].filter(Boolean).join(' · '), provenance: RECORDED,
  }));
  return (events || []).filter(event => event.event_type === 'AGENT_MESSAGE' && event.sender === 'orchestrator'
      && dataOf(event).status === 'running')
    .map(event => blankStep({
      id: `event-${seqOf(event)}`, kind: 'agent', label: event.receiver || 'agent', agent: event.receiver || '',
      status: 'started', startedAt: event.timestamp || '', note: dataOf(event).summary || '', provenance: RECORDED,
    }));
}

function blankStep(fields) {
  return { id: '', kind: '', label: '', agent: '', taskId: '', cycle: null, status: '', call: null, task: null,
    result: null, handoff: null, checks: [], tools: [], helpers: [], requests: [], usage: [], artifacts: [],
    childRun: '', startedAt: '', endedAt: '', note: '', provenance: RECORDED, ...fields };
}

function callSteps({ calls, entries, events, requests, artifacts }) {
  const handoffs = new Map();
  for (const entry of entries) {
    if (entry.kind === 'handoff') handoffs.set(taskIdOf(entry.title), { entry, record: parseJson(entry.content) });
  }
  const checks = entries.filter(entry => entry.kind === 'check');
  const spans = taskSpans(events);
  const tools = toolCalls(events);
  const usage = events.filter(event => event.event_type === 'CONTEXT_USAGE');
  return withCodeSteps(calls, entries).map(call => {
    const taskId = isTask(call) ? call.taskId || '' : '';
    const span = taskId ? spans.get(taskId) : null;
    const own = requestsForCall(call, requests);
    const ids = new Set(own.map(item => item.request_id));
    const inSpan = span ? tools.filter(item => (item.startSeq ?? item.endSeq) > span.start
      && (span.end === null || (item.startSeq ?? item.endSeq) < span.end)) : [];
    const handoff = taskId ? handoffs.get(taskId) || null : null;
    return blankStep({
      id: call.entryId, kind: call.kind, label: call.label || `${taskId || 'C' + (call.cycle ?? '?')} ${call.agent}`,
      agent: call.agent || '', taskId, cycle: call.cycle ?? span?.cycle ?? null, status: call.status || '', call,
      task: call.task || null, result: call.result || call.answer || null, handoff,
      checks: taskId ? checks.filter(entry => taskIdOf(entry.title) === taskId) : [],
      tools: inSpan, helpers: [...new Set(inSpan.map(item => item.agent).filter(name => name && name !== call.agent))],
      requests: own,
      usage: usage.filter(event => (dataOf(event).request_id && ids.has(dataOf(event).request_id))
        || (taskId && dataOf(event).task_id === taskId && dataOf(event).agent_id === call.agent)).map(dataOf),
      artifacts: taskId ? artifacts.filter(item => item.task_id === taskId) : [],
      childRun: call.squadRun || span?.childRun || handoff?.record?.child_trace_id || '',
      startedAt: call.task?.created_at || '', endedAt: (call.result || call.answer)?.created_at || '',
      note: call.kind === 'step' ? NO_CALL_NOTE : '', provenance: RECORDED,
    });
  });
}

/** Everyone who took part, in order of first appearance: step agents, then helpers and entry authors. */
export function agentsOf(steps, entries) {
  const names = [];
  const add = name => { if (name && !names.includes(name)) names.push(name); };
  for (const step of steps || []) { add(step.agent); step.helpers.forEach(add); }
  for (const entry of entries || []) add(entry.author);
  return names;
}

/** Steps an agent took part in (as the step's agent or as a helper whose tool calls fell in its span). */
export function stepsOfAgent(steps, agent) {
  if (!agent) return steps || [];
  return (steps || []).filter(step => step.agent === agent || step.helpers.includes(agent));
}

// --- routing ---------------------------------------------------------------------------------

const CUT_LINE = /\[Cut at ([\d,]+) of ([\d,]+) characters\. To read the rest, call read_artifact with artifact_id "([^"]+)"/;

/** The reference line a member was given when its input was cut (orchestration rest_line), or null. */
export function cutLineOf(context) {
  for (const section of context?.sections || []) {
    const match = CUT_LINE.exec(String(section.text || ''));
    if (match) {
      return { section: String(section.name || '').replace(/:$/, ''), shown: Number(match[1].replace(/,/g, '')),
        total: Number(match[2].replace(/,/g, '')), artifactId: match[3] };
    }
  }
  return null;
}

/**
 * What each task was given: {taskId, agent, fromTask, artifactId, shown, total, provenance, note}.
 * Recorded: the handoff record's input (Novous5-v1 runs) or a cut line in the member's prompt.
 * Reconstructed: older runs, where the previous task's result is known to have been passed but no sizes were kept.
 */
export function inputsOf(steps) {
  const tasks = (steps || []).filter(isTask);
  return tasks.map((step, index) => {
    const given = step.handoff?.record?.input;
    const cut = cutLineOf(step.call?.context);
    const base = { taskId: step.taskId, agent: step.agent };
    if (given) {
      return { ...base, fromTask: given.from_task || '', artifactId: given.artifact_id || '',
        shown: given.chars_shown ?? null, total: given.chars_total ?? null, provenance: RECORDED,
        note: cut ? `Cut in "${cut.section}"; the member was told to read the rest from ${cut.artifactId}.` : '' };
    }
    if (cut) {
      return { ...base, fromTask: '', artifactId: cut.artifactId, shown: cut.shown, total: cut.total,
        provenance: RECORDED, note: `Cut in "${cut.section}".` };
    }
    if (step.handoff?.record) {  // recorded, and no earlier task: the member started from the request
      return { ...base, fromTask: '', artifactId: '', shown: null, total: null, provenance: RECORDED,
        note: 'No earlier task result: the member worked from the request.' };
    }
    const previous = tasks[index - 1];
    return { ...base, fromTask: previous?.taskId || '', artifactId: '', shown: null, total: null,
      provenance: previous ? RECONSTRUCTED : MISSING,
      note: previous ? 'The previous task\'s result was passed on; its size was not recorded in this run.'
        : 'Not recorded in this run.' };
  });
}

/**
 * One row per Lead (or Manager) cycle: what was proposed, whether Novous approved or rejected it, and what ran.
 * {cycle, agent, proposals: [{valid, attempt, action, target, error, provenance}], approved, executed, events}.
 * Proposals come from the scratchpad's decision entries; runs without them fall back to LEAD_DECISION events,
 * which carry the action and status but not the Lead's text.
 */
export function routingOf(steps, events) {
  const decisions = (events || []).filter(event => event.event_type === 'LEAD_DECISION');
  const leadSteps = (steps || []).filter(step => step.kind === 'lead');
  const work = (steps || []).filter(isTask);
  const cycles = leadSteps.length ? leadSteps.map(step => step.cycle)
    : [...new Set(decisions.map(event => dataOf(event).cycle))];
  return cycles.map(cycle => {
    const step = leadSteps.find(item => item.cycle === cycle) || null;
    let proposals = (step?.call?.decisions || []).map(item => ({
      valid: item.valid, attempt: item.attempt, action: item.decision?.action || (item.decision?.timed_out ? 'timed out' : ''),
      target: item.decision?.agent || item.decision?.outcome || '', task: item.decision?.task || '',
      error: item.error || '', provenance: RECORDED,
    }));
    if (!proposals.length) {
      proposals = decisions.filter(event => dataOf(event).cycle === cycle).map(event => ({
        valid: dataOf(event).status === 'success', attempt: null, action: dataOf(event).action || '',
        target: dataOf(event).agent_id || '', task: '', error: dataOf(event).status === 'success' ? '' : dataOf(event).status,
        provenance: RECORDED,
      }));
    }
    const approved = proposals.find(item => item.valid) || null;
    const executed = approved?.action === 'delegate'
      ? work.find(item => item.cycle === cycle && item.agent === approved.target) || null : null;
    return { cycle, agent: step?.agent || '', stepId: step?.id || '', proposals, approved, executed };
  });
}

// --- final answer ----------------------------------------------------------------------------

/**
 * The run's final answer and where it came from: the scratchpad's "Final answer" entry, or the archived run
 * result (used first when the entry was shortened to fit the scratchpad). {text, source, provenance} or null.
 */
export function finalAnswerOf(entries, result) {
  const entry = [...(entries || [])].filter(item => item.kind === 'summary' && item.title === 'Final answer')
    .sort((a, b) => (Number(b.seq) || 0) - (Number(a.seq) || 0))[0];
  const archived = typeof result?.final_answer === 'string' && result.final_answer.trim() ? result.final_answer : '';
  if (entry && !(entry.truncated && archived)) {
    return { text: entry.content, source: 'Scratchpad entry "Final answer"', provenance: RECORDED };
  }
  if (archived) return { text: archived, source: 'Archived run result', provenance: RECORDED };
  return null;
}

// --- filters ---------------------------------------------------------------------------------

/** Scratchpad entries for the selection: an agent's own entries, a task's entries, and an entry type. */
export function filterEntries(entries, { agent = '', taskId = '', kind = '' } = {}) {
  return (entries || []).filter(entry => (!agent || entry.author === agent)
    && (!taskId || taskIdOf(entry.title) === taskId) && (!kind || entry.kind === kind));
}

/** Artifacts for the selection: made by the agent, or in the task. */
export function filterArtifacts(artifacts, { agent = '', taskId = '' } = {}) {
  return (artifacts || []).filter(item => (!agent || item.created_by_agent === agent)
    && (!taskId || item.task_id === taskId));
}

/**
 * A request's messages rebuilt for display: [{role, content, toolCalls, chars}], tool calls as {name, args}.
 */
export function requestMessages(request) {
  return (request?.messages || []).map(message => {
    const content = typeof message?.content === 'string' ? message.content : JSON.stringify(message?.content ?? '');
    const toolCalls = (message?.tool_calls || []).map(call => ({
      name: call?.function?.name || '', args: call?.function?.arguments ?? {},
    }));
    return { role: message?.role || '', content, toolCalls, chars: content.length };
  });
}
