/** Run Inspector: the timeline (left column) and the Execution tab. */
import { describeEvent } from '/static/js/squads/run_client.js';
import { MISSING, RECONSTRUCTED, RECORDED, isTask, runOutcome, shortArtifactId, stepsOfAgent, taskSpans } from './model.js';
import {
  button, duration, el, facts, fmt, heading, markdownBlock, note, pre, provenance, statusChip, table, when,
} from './dom.js';

// --- timeline -------------------------------------------------------------------------------

export function renderTimeline(target, ctx) {
  target.replaceChildren();
  const { steps, selection } = ctx;
  const list = el('ol', 'ri-timeline');
  list.setAttribute('aria-label', 'Run steps');
  const overview = el('li');
  const top = button('Run overview', () => ctx.select({ agent: '', step: '' }), {
    className: `ri-step ri-step-run${!selection.step && !selection.agent ? ' is-selected' : ''}`,
  });
  top.setAttribute('aria-current', String(!selection.step && !selection.agent));
  overview.append(top);
  list.append(overview);
  for (const step of steps) {
    const item = el('li');
    const chosen = step.id === selection.step;
    const dimmed = selection.agent && step.agent !== selection.agent && !step.helpers.includes(selection.agent);
    const node = button('', () => ctx.select({ agent: step.agent, step: step.id }), {
      className: `ri-step ri-step-${step.kind}${chosen ? ' is-selected' : ''}${dimmed ? ' is-dimmed' : ''}`,
      data: { step: step.id },
    });
    node.setAttribute('aria-current', String(chosen));
    const counts = [
      step.tools.length ? `${step.tools.length} tool${step.tools.length === 1 ? '' : 's'}` : '',
      step.artifacts.length ? `${step.artifacts.length} artifact${step.artifacts.length === 1 ? '' : 's'}` : '',
      step.handoff ? 'handoff' : '', step.checks.length ? `${step.checks.length} check${step.checks.length === 1 ? '' : 's'}` : '',
      step.helpers.length ? `+ ${step.helpers.join(', ')}` : '',
    ].filter(Boolean).join(' · ');
    node.append(el('span', 'ri-step-label', step.label), statusChip(step.status));
    if (counts) node.append(el('span', 'ri-step-meta', counts));
    item.append(node);
    list.append(item);
  }
  target.append(list);
  if (!steps.length) target.append(note('No steps were recorded for this run.'));
}

// --- handoff records ------------------------------------------------------------------------

/** A handoff record (orchestration_engine/execution): built by Novous from what ran, never by the model. */
export function renderHandoff(handoff, ctx) {
  const box = el('section', 'ri-card ri-handoff');
  const record = handoff?.record;
  if (!record) {
    box.append(heading(4, 'Handoff record', provenance(MISSING)),
      note(handoff ? 'The handoff entry could not be read.' : 'No handoff record: runs before Novous5-v1 did not write one.'));
    return box;
  }
  box.append(heading(4, `Handoff ${record.task_id} → ${record.receiving_agent}`, statusChip(record.status),
    provenance(RECORDED, 'Built by Novous from the task ledger, tool evidence and artifacts')));
  const input = record.input;
  box.append(facts([
    ['From', record.sending_agent], ['Task status', record.task_status], ['Objective', record.objective_summary],
    ['Expected output', record.expected_output], ['Error', record.error],
    ['Input', input ? `${input.from_task || 'request'}${input.artifact_id ? ` (${shortArtifactId(input.artifact_id)})` : ''}`
      + `${input.chars_total !== undefined ? ` · ${fmt(input.chars_shown)} of ${fmt(input.chars_total)} chars shown` : ''}` : ''],
    ['Output', artifactLink(record.output_artifact_id, ctx)], ['Result', artifactLink(record.result_artifact_id, ctx)],
    ['Child run', record.child_trace_id ? runLink(record.child_trace_id, ctx) : ''],
  ]));
  if (record.actions_performed?.length) {
    box.append(heading(5, `Actions performed (${record.actions_performed.length})`),
      table(['Tool', 'Arguments'], record.actions_performed.map(item => [item.tool, item.args])));
  }
  if (record.tool_failures?.length) {
    box.append(heading(5, 'Tool failures'), table(['Tool', 'Error kind'],
      record.tool_failures.map(item => [item.tool, item.error_kind])));
  }
  if (record.artifacts_created?.length) {
    box.append(heading(5, `Artifacts created (${record.artifacts_created.length})`), table(['Artifact', 'Kind', 'Title', 'Chars'],
      record.artifacts_created.map(item => [artifactLink(item.artifact_id, ctx), item.kind, item.title, fmt(item.char_count)])));
  }
  if (record.supporting_evidence?.length) {
    const list = el('ul', 'ri-list');
    for (const item of record.supporting_evidence) {
      const row = el('li');
      row.append(artifactLink(item.artifact_id, ctx) || '', ' ', el('span', 'ri-url', item.source_url));
      list.append(row);
    }
    box.append(heading(5, 'Supporting evidence'), list);
  }
  for (const [label, rows] of [['Checks', (record.checks || []).map(item => `${item.author}: ${item.title}`)],
    ['Skill results', record.skill_results], ['Verified', record.verified]]) {
    if (!rows?.length) continue;
    const list = el('ul', 'ri-list');
    rows.forEach(text => list.append(el('li', '', text)));
    box.append(heading(5, label), list);
  }
  if (record.omitted?.length) box.append(note(`Shortened to fit: ${record.omitted.join('; ')}.`, 'ri-note ri-warn'));
  return box;
}

export function artifactLink(artifactId, ctx) {
  if (!artifactId) return '';
  return button(shortArtifactId(artifactId), () => ctx.showArtifact(artifactId), {
    className: 'ri-link', title: `Open ${artifactId} in the Artifacts tab`,
  });
}

export function runLink(runId, ctx) {
  return button(runId, () => ctx.openRun(runId), { className: 'ri-link', title: 'Inspect this run' });
}

// --- Execution tab --------------------------------------------------------------------------

export function renderExecution(target, ctx) {
  target.replaceChildren();
  const step = ctx.steps.find(item => item.id === ctx.selection.step);
  if (step) target.append(stepDetail(step, ctx));
  else if (ctx.selection.agent) target.append(agentSummary(ctx.selection.agent, ctx));
  else target.append(runOverview(ctx));
}

function runOverview(ctx) {
  const { run, data, steps } = ctx;
  const box = el('div', 'ri-stack');
  const outcome = runOutcome(data.events);
  const payload = data.result?.result_payload || {};
  box.append(heading(2, `${run.squad_id || 'Run'} · ${run.run_id}`, statusChip(run.status)));
  box.append(facts([
    ['Request', run.query || data.result?.query], ['Pattern', run.pattern || data.result?.pattern],
    ['Started', when(run.started_at)], ['Finished', when(run.finished_at || outcome?.at)],
    ['Duration', duration(outcome?.durationMs)], ['Lead outcome', payload.outcome], ['Cycles', payload.cycles],
    ['Output folder', payload.output_folder],
  ]));
  const sources = table(['Source', 'This run'], [
    ['Telemetry archive (events, result)', availability(data.events.length ? `${fmt(data.events.length)} events` : '', data.result ? 'result' : '')],
    ['Exact model requests', availability(data.requests.length ? `${fmt(data.requests.length)} requests` : '')],
    ['Squad scratchpad', availability(data.entries.length ? `${fmt(data.entries.length)} entries` : '')],
    ['Artifacts', availability(data.artifacts.length ? `${fmt(data.artifacts.length)} artifacts` : '')],
  ]);
  box.append(heading(3, 'What was recorded'), sources,
    note('Runs from before Novous5-v1 have only their scratchpad; the archive, exact requests and artifacts start with v1. '
      + 'Micro-agent model calls are not archived yet.'));
  const tools = steps.reduce((sum, step) => sum + step.tools.length, 0);
  box.append(heading(3, 'Steps'), table(['Step', 'Agent', 'Status', 'Tools', 'Artifacts', 'Requests'],
    steps.map(step => [
      button(step.label, () => ctx.select({ agent: step.agent, step: step.id }), { className: 'ri-link' }),
      step.agent, statusChip(step.status), String(step.tools.length), String(step.artifacts.length), String(step.requests.length),
    ])), note(`${steps.length} steps · ${tools} tool calls matched to tasks.`));
  const trace = data.result?.execution_trace || [];
  if (trace.length) {
    const details = el('details', 'ri-details');
    details.append(el('summary', '', `Execution trace (${trace.length}) · archived result`),
      table(['#', 'Agent', 'Phase', 'Status', 'Details'], trace.map(item => [
        String(item.step_number), item.agent_id, item.phase, statusChip(item.status),
        [item.details, item.error_reason].filter(Boolean).join(' · '),
      ])));
    box.append(details);
  }
  box.append(eventLog(data.events, 'Telemetry events'));
  return box;
}

function availability(...parts) {
  const text = parts.filter(Boolean).join(' · ');
  return text ? provenance(RECORDED, text) : provenance(MISSING);
}

function eventLog(events, title) {
  const details = el('details', 'ri-details');
  details.append(el('summary', '', `${title} (${events.length})`));
  if (!events.length) {
    details.append(note('No telemetry events were archived for this run.'));
    return details;
  }
  details.append(table(['#', 'Time', 'Type', 'Detail'], events.map(event => {
    const line = describeEvent(event);
    return [String(event.sequence), line.time, line.type, line.text];
  }), 'ri-table ri-table-dense'));
  return details;
}

function agentSummary(agent, ctx) {
  const box = el('div', 'ri-stack');
  const own = stepsOfAgent(ctx.steps, agent);
  box.append(heading(2, agent), note(`${own.length} step${own.length === 1 ? '' : 's'} in this run. Pick one in the timeline.`));
  for (const step of own) {
    const card = el('article', 'ri-card');
    card.append(heading(4, step.label, statusChip(step.status)),
      facts([['Role', step.agent === agent ? 'ran this step' : 'helped (tool calls during this step)'],
        ['Tools', step.tools.filter(item => item.agent === agent).map(item => item.tool).join(', ')]]),
      button('Open step', () => ctx.select({ agent, step: step.id })));
    box.append(card);
  }
  return box;
}

function stepDetail(step, ctx) {
  const box = el('div', 'ri-stack');
  box.append(heading(2, step.label, statusChip(step.status)));
  box.append(facts([
    ['Agent', step.agent], ['Kind', step.kind], ['Cycle', step.cycle ?? ''], ['Task', step.taskId],
    ['Started', when(step.startedAt)], ['Finished', when(step.endedAt)],
    ['Helpers', step.helpers.join(', ')], ['Child run', step.childRun ? runLink(step.childRun, ctx) : ''],
    ['Exact requests', step.requests.map(item => item.request_id).join(', ')
      || (step.kind === 'step' ? 'none (no model call)' : step.kind === 'trace' || step.kind === 'agent' ? '' : 'not recorded')],
  ]));
  if (step.note) box.append(note(step.note));
  if (step.kind === 'lead') {
    const decisions = step.call?.decisions || [];
    box.append(heading(3, 'Decisions', provenance(RECORDED)));
    if (!decisions.length) box.append(note('No decision recorded for this cycle yet.'));
    for (const item of decisions) {
      const decision = item.decision || {};
      const card = el('article', `ri-card ${item.valid ? 'is-valid' : 'is-rejected'}`);
      card.append(heading(4, `${item.valid ? 'Approved' : 'Rejected'} · ${decision.action || (decision.timed_out ? 'timed out' : 'unreadable')}`
        + `${decision.agent ? ` → ${decision.agent}` : ''}${decision.outcome ? ` (${decision.outcome})` : ''}${item.attempt ? ` · attempt ${item.attempt}` : ''}`));
      card.append(facts([['Problem', item.error], ['Assessment', decision.assessment], ['Task', decision.task],
        ['Expected output', decision.expected_output], ['Note', decision.note]]));
      box.append(card);
    }
  }
  if (step.task) box.append(heading(3, 'Task given', provenance(RECORDED)), pre(step.task.content));
  if (step.tools.length) {
    box.append(heading(3, `Tool calls (${step.tools.length})`,
      provenance(RECONSTRUCTED, 'Recorded TOOL_CALL events, matched to this task by order (tasks run one at a time)')),
    table(['Tool', 'Agent', 'Status', 'Time', 'Error kind'], step.tools.map(item => [
      item.tool, item.agent, statusChip(item.status), item.durationMs !== null ? duration(item.durationMs) : '', item.errorKind,
    ])));
  } else if (step.kind === 'member' || step.kind === 'step') {
    box.append(heading(3, 'Tool calls'), note(ctx.data.events.length ? 'No tool calls during this task.'
      : 'Tool calls were not recorded for this run.'));
  }
  if (isTask(step)) box.append(renderHandoff(step.handoff, ctx));
  for (const entry of step.checks) {
    const card = el('article', 'ri-card');
    card.append(heading(4, entry.title, provenance(RECORDED)), el('p', 'ri-muted', entry.author), markdownBlock(entry.content));
    box.append(card);
  }
  if (step.result) {
    box.append(heading(3, step.kind === 'consolidation' ? 'Final answer' : 'Result', provenance(RECORDED)),
      markdownBlock(step.result.content));
    if (step.result.truncated) box.append(note('This entry was shortened to fit the scratchpad.', 'ri-note ri-warn'));
    if (step.kind === 'consolidation') box.append(button('Open the Final Answer view', () => ctx.showFinal()));
  }
  const span = step.taskId ? taskSpans(ctx.data.events).get(step.taskId) : null;
  if (span) {
    box.append(eventLog(ctx.data.events.filter(event => event.sequence >= span.start
      && (span.end === null || event.sequence <= span.end)), 'Telemetry events during this task'));
  }
  return box;
}
