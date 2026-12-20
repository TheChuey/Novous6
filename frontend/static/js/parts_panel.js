/**
 * Novus7 parts panel for the Agent Diagnostics page.
 *
 * Lists every part in library/agents/ with its input/output contract, reliability bar and cases, and
 * runs a part's recorded cases through parts.run_part (GET /api/agent-diagnostics/parts,
 * POST /api/agent-diagnostics/parts/{id}/run). It renders into its own #parts-panel container, so it
 * never collides with the existing diagnostics renderer.
 */

const PANEL = document.getElementById('parts-panel');

async function getJson(url, options) {
  const res = await fetch(url, options);
  let data = null;
  try { data = await res.json(); } catch (_) { /* no body */ }
  if (!res.ok) {
    const detail = data && (data.detail || data.message);
    throw new Error(typeof detail === 'string' ? detail : (detail && detail.message) || res.statusText);
  }
  return data;
}

function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  Object.assign(node, props);
  for (const child of children) {
    if (child == null) continue;
    node.append(child.nodeType ? child : document.createTextNode(String(child)));
  }
  return node;
}

function contractPair(part) {
  const inK = (part.input_contract && part.input_contract.kind) || '—';
  const outK = (part.output_contract && part.output_contract.kind) || '—';
  return el('span', { className: 'parts-contract' }, `${inK} → ${outK}`);
}

function barText(bar) {
  if (!bar) return '';
  return `${Math.round((bar.pass_rate ?? 1) * 100)}% of ${bar.repeats}`;
}

function renderResult(container, result) {
  container.textContent = '';
  const badge = el('span', {
    className: 'parts-badge ' + (result.meets_bar ? 'parts-ok' : 'parts-fail'),
  }, result.meets_bar ? 'Meets bar' : 'Below bar');
  container.append(el('div', { className: 'parts-result-head' },
    badge, el('span', { className: 'parts-muted' }, ` model: ${result.model}`)));
  const list = el('ul', { className: 'parts-cases' });
  for (const c of result.cases || []) {
    const status = !c.assessed ? 'unassessed'
      : (c.passed ? 'pass' : 'fail');
    const counts = Object.entries(c.counts || {})
      .filter(([, n]) => n).map(([s, n]) => `${s}×${n}`).join(', ');
    list.append(el('li', { className: `parts-case parts-${status}` },
      el('strong', {}, c.name || '(case)'),
      ` — ${status}`,
      c.expected_status ? ` (expected ${c.expected_status}; ${Math.round((c.pass_rate || 0) * 100)}% of ${c.runs})` : ' (no expected status)',
      counts ? el('span', { className: 'parts-muted' }, ` [${counts}]`) : null));
  }
  container.append(list);
}

function renderPart(part) {
  const result = el('div', { className: 'parts-result' });
  const runBtn = el('button', { className: 'nav-btn', type: 'button' }, 'Run cases');
  runBtn.addEventListener('click', async () => {
    runBtn.disabled = true;
    result.textContent = 'Running the cases through the model…';
    try {
      const data = await getJson(`/api/agent-diagnostics/parts/${encodeURIComponent(part.id)}/run`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}',
      });
      renderResult(result, data);
    } catch (err) {
      result.textContent = '';
      result.append(el('div', { className: 'parts-badge parts-fail' }, 'Could not run'),
        el('div', { className: 'parts-muted' }, String(err.message || err)));
    } finally {
      runBtn.disabled = false;
    }
  });

  return el('div', { className: 'parts-card' },
    el('div', { className: 'parts-card-head' },
      el('strong', {}, part.name || part.id),
      el('code', { className: 'parts-id' }, part.id),
      contractPair(part)),
    el('div', { className: 'parts-muted' }, part.description || ''),
    el('div', { className: 'parts-meta' },
      el('span', {}, `bar: ${barText(part.reliability_bar)}`),
      el('span', {}, `tools: ${(part.tools || []).join(', ') || 'none'}`),
      el('span', {}, `cases: ${(part.cases || []).join(', ') || 'none'}`)),
    el('div', { className: 'parts-actions' }, runBtn),
    result);
}

async function load() {
  if (!PANEL) return;
  PANEL.textContent = '';
  const header = el('div', { className: 'parts-header' },
    el('h2', {}, 'Parts (Novus7)'),
    el('span', { className: 'parts-muted' },
      'Agent packages in library/agents/. Run a part\'s recorded cases against its reliability bar.'));
  PANEL.append(header);
  try {
    const data = await getJson('/api/agent-diagnostics/parts');
    const parts = (data && data.parts) || [];
    if (!parts.length) {
      PANEL.append(el('div', { className: 'parts-muted' }, 'No parts yet.'));
      return;
    }
    const grid = el('div', { className: 'parts-grid' });
    for (const part of parts) grid.append(renderPart(part));
    PANEL.append(grid);
  } catch (err) {
    PANEL.append(el('div', { className: 'parts-badge parts-fail' }, 'Could not load parts'),
      el('div', { className: 'parts-muted' }, String(err.message || err)));
  }
}

load();
