/** Run Inspector: the Scratchpad tab (the run's squad scratchpad entries, by agent, task and type). */
import { RECORDED, filterEntries, parseJson } from './model.js';
import { renderHandoff } from './execution.js';
import { el, heading, markdownBlock, note, pre, provenance, when } from './dom.js';

const KIND_NOTES = {
  context: 'What a model call was given (shown in full in the Context Window tab).',
  decision: 'A Lead or Manager decision, approved or rejected.',
  handoff: 'The record Novous built after a task (Novous5-v1).',
};

export function renderScratchpad(target, ctx, state) {
  target.replaceChildren();
  const { entries } = ctx.data;
  const step = ctx.steps.find(item => item.id === ctx.selection.step);
  const taskId = state.byTask && step?.taskId ? step.taskId : '';
  const kinds = [...new Set(entries.map(entry => entry.kind))].sort();
  const bar = el('div', 'ri-toolbar');
  const kind = el('select', 'ri-select');
  kind.setAttribute('aria-label', 'Entry type');
  kind.add(new Option('All types', ''));
  kinds.forEach(name => kind.add(new Option(name, name)));
  kind.value = kinds.includes(state.kind) ? state.kind : '';
  kind.addEventListener('change', () => { state.kind = kind.value; renderScratchpad(target, ctx, state); });
  const scope = el('label', 'ri-check');
  const box = el('input');
  box.type = 'checkbox';
  box.checked = Boolean(state.byTask);
  box.disabled = !step?.taskId;
  box.addEventListener('change', () => { state.byTask = box.checked; renderScratchpad(target, ctx, state); });
  scope.append(box, ` Only ${step?.taskId || 'the selected task'}`);
  bar.append(kind, scope);
  const shown = filterEntries(entries, { agent: ctx.selection.agent, taskId, kind: kind.value })
    .sort((a, b) => (Number(a.seq) || 0) - (Number(b.seq) || 0));
  bar.append(el('span', 'ri-muted', `${shown.length} of ${entries.length} entries${ctx.selection.agent ? ` · ${ctx.selection.agent}` : ''}`));
  target.append(heading(2, 'Scratchpad', provenance(entries.length ? RECORDED : 'not recorded')), bar,
    note('Entry types are the squad scratchpad\'s own (plan, note, context, decision, task, result, check, handoff, summary...). '
      + 'Findings, questions, assumptions and blockers are not recorded as separate types: they appear inside result and note text.'));
  if (!entries.length) {
    target.append(note('This run has no squad scratchpad (it may have been cleared).'));
    return;
  }
  if (!shown.length) target.append(note('No entries match this selection.'));
  for (const entry of shown) target.append(entryCard(entry, ctx));
}

function entryCard(entry, ctx) {
  const card = el('details', `ri-card ri-entry ri-entry-${entry.kind}`);
  card.open = entry.kind !== 'context';
  card.append(el('summary', '', `${entry.author} · ${entry.kind} · ${entry.title}`));
  card.append(el('p', 'ri-muted', `${when(entry.created_at)}${entry.seq ? ` · #${entry.seq}` : ''}`
    + `${entry.truncated ? ' · shortened to fit the scratchpad' : ''}${KIND_NOTES[entry.kind] ? ` · ${KIND_NOTES[entry.kind]}` : ''}`));
  if (entry.kind === 'handoff') {
    card.append(renderHandoff({ entry, record: parseJson(entry.content) }, ctx));
  } else if (entry.kind === 'context' || entry.kind === 'decision') {
    const data = parseJson(entry.content);
    card.append(pre(data ? JSON.stringify(data, null, 2) : entry.content));
  } else {
    card.append(markdownBlock(entry.content));
  }
  return card;
}
