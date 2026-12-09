/**
 * Context window model for Lead runs (orchestration/LEAD_ORCHESTRATION.md, section 14).
 *
 * Turns a squad scratchpad's entries into the list of model calls a Lead run made: each `context`
 * entry (what the call was given) joined with what came out of it (Lead decisions, a member's task
 * and result, or the final answer). Pure functions, no DOM, so they can be tested with node.
 */

const SEGMENTS = ['system', 'context', 'tools', 'reply_reserve', 'free'];

export function parseJson(text) {
  try {
    const value = JSON.parse(text);
    return value && typeof value === 'object' ? value : null;
  } catch {
    return null;
  }
}

/** Entries in posting order: by `seq` (older entries without one keep their timestamps' order). */
export function chronological(entries) {
  return [...(entries || [])].sort((a, b) =>
    (a.seq ?? 0) - (b.seq ?? 0) || String(a.created_at).localeCompare(String(b.created_at)));
}

/** Add newly fetched entries to the known ones, without duplicates; returns newest first. */
export function mergeEntries(existing, incoming) {
  const byId = new Map((existing || []).map(entry => [entry.id, entry]));
  for (const entry of incoming || []) byId.set(entry.id, entry);
  return chronological([...byId.values()]).reverse();
}

function taskIdOf(title) {
  const match = /^(T\d+)\b/.exec(String(title || ''));
  return match ? match[1] : '';
}

function resultStatus(title) {
  const match = /\((\w+)\)\s*$/.exec(String(title || ''));
  return match ? match[1] : '';
}

/** The Manager's agent id (orchestration/logic_manager.py): its calls are labelled "manager", not "lead". */
export const MANAGER_ID = 'orchestrator-manager';

/** The squad run a Manager task started: its task entry ends with "Squad run: <trace id>" ('' otherwise). */
export function squadRunOf(content) {
  const match = /(?:^|\n)Squad run: (tr_[A-Za-z0-9_.-]+)\s*$/.exec(String(content || ''));
  return match ? match[1] : '';
}

/**
 * The model calls of a Lead run, oldest first. Each call:
 * { entryId, title, agent, kind: 'lead'|'member'|'consolidation'|'squad', cycle, taskId, context,
 *   decisions, task, result, answer, status, measured, squadRun }
 * A Manager run's tasks are whole squad runs, not model calls: each is a 'squad' step built from its
 * task entry (no context), with ``squadRun`` the trace id of that squad's own run.
 */
export function buildCalls(entries) {
  const ordered = chronological(entries);
  const decisions = ordered.filter(entry => entry.kind === 'decision')
    .map(entry => ({ entry, data: parseJson(entry.content) || {} }));
  const tasks = new Map(ordered.filter(entry => entry.kind === 'task').map(entry => [taskIdOf(entry.title), entry]));
  const results = new Map(ordered.filter(entry => entry.kind === 'result').map(entry => [taskIdOf(entry.title), entry]));
  const answer = ordered.filter(entry => entry.kind === 'summary' && entry.title === 'Final answer').at(-1) || null;

  const place = new Map(ordered.map((entry, index) => [entry.id, index]));
  const calls = ordered.filter(entry => entry.kind === 'context').map(entry => {
    const context = parseJson(entry.content);
    const title = String(entry.title || '');
    const kind = /consolidation context$/.test(title) ? 'consolidation'
      : /member context$/.test(title) ? 'member' : 'lead';
    const call = {
      entryId: entry.id, title, agent: entry.author, kind,
      cycle: context?.cycle ?? null, taskId: context?.task_id || taskIdOf(title),
      context, decisions: [], task: null, result: null, answer: null, status: 'running', measured: null,
    };
    if (kind === 'lead') {
      call.decisions = decisions.filter(item => item.data.cycle === call.cycle).map(item => ({
        id: item.entry.id, valid: Boolean(item.data.valid), attempt: item.data.attempt ?? null,
        decision: item.data.decision || {}, error: item.data.error || '',
        measured: item.data.measured_prompt_tokens ?? null,
      }));
      const accepted = call.decisions.find(item => item.valid);
      call.status = accepted ? 'success' : call.decisions.length ? 'rejected' : 'running';
      const withTokens = [...call.decisions].reverse().find(item => item.measured);
      call.measured = withTokens ? withTokens.measured : null;
    } else if (kind === 'member') {
      call.task = tasks.get(call.taskId) || null;
      call.result = results.get(call.taskId) || null;
      call.status = call.result ? (resultStatus(call.result.title) || 'done') : 'running';
    } else {
      call.answer = answer;
      call.status = answer ? 'done' : 'running';
    }
    return call;
  });
  const withContext = new Set(calls.filter(call => call.kind === 'member').map(call => call.taskId));
  for (const [taskId, task] of tasks) {
    const squadRun = squadRunOf(task.content);
    if (!squadRun || withContext.has(taskId)) continue;
    const result = results.get(taskId) || null;
    calls.push({
      entryId: task.id, title: task.title, agent: /->\s*(\S+)\s*$/.exec(task.title)?.[1] || '', kind: 'squad',
      cycle: null, taskId, context: null, decisions: [], task, result, answer: null,
      status: result ? (resultStatus(result.title) || 'done') : 'running', measured: null, squadRun,
    });
  }
  return calls.sort((a, b) => place.get(a.entryId) - place.get(b.entryId));
}

/** Short label for the timeline: "C3 lead", "T2 researcher", "Final answer". */
export function callLabel(call) {
  if (call.kind === 'consolidation') return 'Final answer';
  if (call.kind === 'member' || call.kind === 'squad') return `${call.taskId || 'T?'} ${call.agent}`;
  return `C${call.cycle ?? '?'} ${call.agent === MANAGER_ID ? 'manager' : 'lead'}`;
}

/** The gauge: each segment's token count and its share of the window (percent, 0-100). */
export function gaugeSegments(context) {
  const segments = context?.segments || {};
  const window = Number(context?.num_ctx) || 0;
  return SEGMENTS.map(name => {
    const tokens = Number(segments[name]) || 0;
    return { name, tokens, percent: window ? Math.min(100, Math.round(tokens / window * 1000) / 10) : 0 };
  }).filter(segment => segment.tokens > 0);
}

/** Key under which CONTEXT_USAGE events for a call are kept: the task id, or the agent for Lead calls. */
export function usageKey(agentId, taskId) {
  return taskId ? `task:${taskId}` : `agent:${agentId}`;
}
