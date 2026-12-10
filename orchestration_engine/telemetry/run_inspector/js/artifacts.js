/** Run Inspector: the Artifacts tab (what the run stored, a paged viewer and each artifact's lineage). */
import { MISSING, RECORDED, filterArtifacts, shortArtifactId } from './model.js';
import { button, el, facts, fmt, heading, note, pre, provenance, table, when } from './dom.js';

const PAGE = 20000;

export function renderArtifacts(target, ctx, state) {
  target.replaceChildren();
  const all = ctx.data.artifacts;
  const step = ctx.steps.find(item => item.id === ctx.selection.step);
  const shown = filterArtifacts(all, { agent: ctx.selection.agent, taskId: step?.taskId || '' });
  target.append(heading(2, 'Artifacts', provenance(all.length ? RECORDED : MISSING)));
  if (!all.length) {
    target.append(note('No artifacts were stored for this run. Runs before Novous5-v1 kept none; v1 stores web pages, '
      + 'PDF text, lookups, task results and outputs, reports and Manager handoffs.'));
    return;
  }
  target.append(note(`${shown.length} of ${all.length} artifacts`
    + `${ctx.selection.agent ? ` made by ${ctx.selection.agent}` : ''}${step?.taskId ? ` in ${step.taskId}` : ''}.`));
  const layout = el('div', 'ri-columns ri-columns-list');
  const list = el('div', 'ri-col');
  const viewer = el('section', 'ri-card ri-col ri-artifact-viewer');
  list.append(table(['Id', 'Kind', 'Title', 'Agent', 'Task', 'Chars'], shown.map(item => [
    button(shortArtifactId(item.artifact_id), () => open(item.artifact_id), {
      className: `ri-link${item.artifact_id === state.open ? ' is-selected' : ''}`,
    }),
    item.kind, item.title, item.created_by_agent, item.task_id, fmt(item.char_count),
  ]), 'ri-table ri-table-dense'));
  layout.append(list, viewer);
  target.append(layout);

  async function open(artifactId, offset = 0) {
    state.open = artifactId;
    list.querySelectorAll('.ri-link').forEach(node => node.classList.toggle('is-selected',
      node.textContent === shortArtifactId(artifactId)));
    viewer.replaceChildren(note('Loading…'));
    try {
      const [page, lineage] = await Promise.all([ctx.api.artifactContent(artifactId, offset, PAGE), ctx.api.lineage(artifactId)]);
      viewer.replaceChildren(...artifactView(page, lineage, ctx, open));
    } catch (error) {
      viewer.replaceChildren(note(`Could not open ${artifactId}: ${error.message}`, 'ri-note ri-bad'));
    }
  }
  const first = state.open && all.some(item => item.artifact_id === state.open) ? state.open : shown[0]?.artifact_id;
  if (first) open(first);
  else viewer.append(note('Pick an artifact.'));
}

function artifactView(page, lineage, ctx, open) {
  const meta = page.artifact;
  const nodes = [heading(3, `${shortArtifactId(meta.artifact_id)} · ${meta.title}`, provenance(RECORDED))];
  nodes.push(facts([['Id', meta.artifact_id], ['Kind', meta.kind], ['Type', meta.mime_type],
    ['Made by', meta.created_by_agent], ['Task', meta.task_id], ['Created', when(meta.created_at)],
    ['Size', `${fmt(meta.char_count)} characters · ${fmt(meta.byte_size)} bytes`], ['Version', meta.version],
    ['Source', meta.source_url], ['Tags', (meta.tags || []).join(', ')], ['SHA-256', meta.content_hash]]));
  const chain = [...(lineage?.ancestors || [])].reverse();
  if (chain.length || lineage?.children?.length) {
    const box = el('div', 'ri-lineage');
    box.append(heading(4, 'Lineage'));
    const row = el('p', 'ri-chain');
    for (const item of chain) row.append(link(item, ctx, open), ' → ');
    row.append(el('strong', '', shortArtifactId(meta.artifact_id)));
    box.append(row);
    if (lineage.children.length) {
      const children = el('p', 'ri-chain');
      children.append('Used by: ');
      lineage.children.forEach((item, index) => children.append(index ? ', ' : '', link(item, ctx, open)));
      box.append(children);
    }
    nodes.push(box);
  }
  const end = page.offset + page.content.length;
  const pager = el('div', 'ri-toolbar');
  pager.append(el('span', 'ri-muted', `Characters ${fmt(page.offset)}–${fmt(end)} of ${fmt(page.total_chars)}`));
  if (page.offset > 0) pager.append(button('Previous', () => open(meta.artifact_id, Math.max(0, page.offset - PAGE))));
  if (page.next_offset !== null && page.next_offset !== undefined) pager.append(button('Next', () => open(meta.artifact_id, page.next_offset)));
  nodes.push(pager, pre(page.content, 'ri-pre ri-pre-tall'));
  return nodes;
}

/** A link to another artifact: in this run it opens here; in another run (a Manager input) it opens that run. */
function link(item, ctx, open) {
  const sameRun = item.run_id === ctx.run.run_id;
  return button(sameRun ? shortArtifactId(item.artifact_id) : item.artifact_id, () => {
    if (sameRun) open(item.artifact_id);
    else ctx.openRun(item.run_id, { tab: 'artifacts', artifact: item.artifact_id });
  }, { className: 'ri-link', title: `${item.kind} · ${item.title}` });
}
