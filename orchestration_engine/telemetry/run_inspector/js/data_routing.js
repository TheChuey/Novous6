/**
 * Run Inspector: the Data Routing tab. Per cycle, what the Lead proposed, what Novous approved or rejected
 * and what ran; per task, what it was given; then the path from the request to the final answer.
 */
import { MISSING, inputsOf, isTask, routingOf } from './model.js';
import { artifactLink, runLink } from './execution.js';
import { button, el, fmt, heading, note, provenance, statusChip, table } from './dom.js';

export function renderRouting(target, ctx) {
  target.replaceChildren();
  const rows = routingOf(ctx.steps, ctx.data.events);
  const inputs = inputsOf(ctx.steps);
  const agent = ctx.selection.agent;
  target.append(heading(2, 'Data routing'));
  if (!rows.length && !inputs.length) {
    target.append(note('This run recorded no routing: only Lead and Manager runs choose each next step.'));
    return;
  }
  target.append(heading(3, 'Decisions per cycle'),
    note('Proposed: what the Lead (or Manager) asked for. Novous checks each proposal against the squad\'s pipeline '
      + 'and rules; a rejected one is retried. Executed: the task that ran.'));
  target.append(table(['Cycle', 'Proposed', 'Check', 'Executed', 'Source'], rows
    .filter(row => !agent || row.agent === agent || row.proposals.some(item => item.target === agent))
    .map(row => [
      button(`C${row.cycle ?? '?'}`, () => ctx.select({ agent: row.agent, step: row.stepId }), { className: 'ri-link' }),
      list(row.proposals.map(item => `${item.attempt ? `#${item.attempt} ` : ''}${item.action}${item.target ? ` → ${item.target}` : ''}`)),
      list(row.proposals.map(item => item.valid ? statusChip('approved') : chipWith('rejected', item.error))),
      row.executed ? button(`${row.executed.taskId} ${row.executed.agent}`, () => ctx.select({ agent: row.executed.agent, step: row.executed.id }),
        { className: 'ri-link' }) : el('span', 'ri-muted', row.approved?.action === 'finish' ? 'finished the run' : '—'),
      provenance(row.proposals[0]?.provenance || MISSING,
        row.proposals.some(item => item.task) ? 'Scratchpad decision entries' : 'LEAD_DECISION events (no decision text)'),
    ]), 'ri-table'));

  target.append(heading(3, 'What each task was given'));
  target.append(table(['Task', 'Agent', 'Input from', 'Shown / total chars', 'Full text', 'Source', 'Note'], inputs
    .filter(row => !agent || row.agent === agent)
    .map(row => {
      const step = ctx.steps.find(item => item.taskId === row.taskId);
      return [
        button(row.taskId, () => ctx.select({ agent: row.agent, step: step?.id || '' }), { className: 'ri-link' }),
        row.agent, row.fromTask || 'the request',
        row.total !== null ? `${fmt(row.shown)} / ${fmt(row.total)}${row.shown < row.total ? ' (cut)' : ''}` : '—',
        // A cut line names the short id (A7) the member saw; it is in this run.
        row.artifactId ? artifactLink(/^A\d+$/.test(row.artifactId) ? `${ctx.run.run_id}.${row.artifactId}` : row.artifactId, ctx) : '—',
        provenance(row.provenance), row.note,
      ];
    }), 'ri-table'));

  target.append(heading(3, 'Path through the run'), flow(ctx));
}

function list(items) {
  const box = el('div', 'ri-cell-list');
  items.forEach(item => box.append(item instanceof Node ? item : el('div', '', item)));
  return box;
}

function chipWith(status, error) {
  const box = el('div');
  box.append(statusChip(status));
  if (error) box.append(el('div', 'ri-muted', error));
  return box;
}

function flow(ctx) {
  const box = el('ol', 'ri-flow');
  const add = (label, detail, onClick) => {
    const item = el('li', 'ri-flow-step');
    item.append(onClick ? button(label, onClick, { className: 'ri-link' }) : el('strong', '', label));
    if (detail) item.append(el('div', 'ri-muted', detail));
    box.append(item);
  };
  add('Request', ctx.run.query || ctx.data.result?.query || '');
  for (const step of ctx.steps.filter(item => isTask(item) || item.kind === 'consolidation')) {
    const record = step.handoff?.record;
    const made = step.artifacts.length ? `${step.artifacts.length} artifact${step.artifacts.length === 1 ? '' : 's'}` : '';
    const detail = [step.status, record ? `handoff ${record.status}` : '', made].filter(Boolean).join(' · ');
    add(step.label, detail, () => ctx.select({ agent: step.agent, step: step.id }));
    if (step.childRun) box.lastChild.append(runLink(step.childRun, ctx));
  }
  const handoffs = ctx.data.artifacts.filter(item => item.kind === 'manager_handoff');
  if (handoffs.length) {
    add('Manager handoffs', `${handoffs.length} stored; each links back to the squad deliverable it carried.`);
    handoffs.forEach(item => box.lastChild.append(artifactLink(item.artifact_id, ctx), ' '));
  }
  return box;
}
