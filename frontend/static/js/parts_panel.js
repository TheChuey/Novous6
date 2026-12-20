/**
 * Novous7 parts panel for the Agent Diagnostics page.
 *
 * Lists every part in library/agents/ and lets you run its recorded cases through parts.run_part or
 * try it live with your own input (GET /api/agent-diagnostics/parts,
 * POST /api/agent-diagnostics/parts/{id}/run, POST .../try). It owns the #parts-panel view and the
 * sub-tab switch between this view and the legacy simulated-testing view (#diagnostics).
 */

const PANEL = document.getElementById('parts-panel');

/* ----- small helpers ------------------------------------------------------------------- */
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
    if (child == null || child === false) continue;
    node.append(child.nodeType ? child : document.createTextNode(String(child)));
  }
  return node;
}

/* ----- view switch (Parts <-> Simulated testing) --------------------------------------- */
function wireViewSwitch() {
  const tabs = [...document.querySelectorAll('.diag-subtab')];
  const views = { parts: document.getElementById('parts-panel'), legacy: document.getElementById('diagnostics') };
  for (const tab of tabs) {
    tab.addEventListener('click', () => {
      const which = tab.dataset.view;
      for (const other of tabs) {
        const on = other === tab;
        other.classList.toggle('active', on);
        other.setAttribute('aria-pressed', on ? 'true' : 'false');
      }
      for (const [name, node] of Object.entries(views)) {
        if (node) node.hidden = name !== which;
      }
    });
  }
}

/* ----- metadata ------------------------------------------------------------------------ */
// Each part's `mode` groups it under a human job in the sidebar.
const MODE_GROUPS = [
  ['pick', 'Find & read', 'Chooses from prepared options to gather evidence'],
  ['label', 'Judge', 'Returns one label from a fixed set'],
  ['list', 'Write queries', 'Writes a few short lines (queries or sub-questions)'],
  ['write', 'Write prose', 'Restates evidence as a note or section'],
  ['command', 'Build', 'Runs one prepared command'],
];
const MODE_LABEL = Object.fromEntries(MODE_GROUPS.map(([m, l]) => [m, l]));

function contractKinds(part) {
  const inK = (part.input_contract && part.input_contract.kind) || '—';
  const outK = (part.output_contract && part.output_contract.kind) || '—';
  return { inK, outK, pair: `${inK} → ${outK}` };
}

function barText(bar) {
  if (!bar) return '—';
  return `${Math.round((bar.pass_rate ?? 1) * 100)}% of ${bar.repeats}`;
}

function inputTemplate(part) {
  const kind = (part.input_contract && part.input_contract.kind) || 'text';
  const templates = {
    url: { url: 'https://example.org/page' },
    pdf_url: { pdf_url: 'https://example.org/file.pdf' },
    query: { query: 'measles incubation period' },
    document_id: { document_id: 'folder/document.md', branch: '' },
    file_path: { file_path: 'path/to/file.py' },
    passages: { passages: ['one source passage the agent should work from'] },
    note: { notes: ['one accepted note'] },
    text: { text: 'some text to label' },
  };
  return JSON.stringify(templates[kind] || {}, null, 2);
}

/* ----- result rendering ---------------------------------------------------------------- */
function statusBadge(status) {
  const cls = status === 'success' || status === 'pass' ? 'badge-success'
    : status === 'nothing_found' ? 'badge-warning'
    : status === 'fail' || status === 'error' ? 'badge-danger' : '';
  return el('span', { className: `badge ${cls}` }, status);
}

function renderCaseDetail(c) {
  const status = !c.assessed ? 'unassessed' : (c.passed ? 'pass' : 'fail');
  const counts = Object.entries(c.counts || {}).filter(([, n]) => n).map(([s, n]) => `${s}×${n}`).join(', ');
  const summary = el('summary', { className: `part-case is-${status}` },
    el('span', { className: 'part-case-dot' }),
    el('strong', {}, c.name || '(case)'),
    el('span', { className: 'text-muted small' },
      c.expected_status ? ` → ${c.status || '—'} (want ${c.expected_status})` : ' no expected status'),
    counts ? el('span', { className: 'text-muted small' }, ` · ${counts}`) : null);

  const body = el('div', { className: 'part-case-body' });
  const sent = c.sent || {};
  if (sent.error) {
    body.append(el('p', { className: 'part-result-label' }, 'Prepare failed'),
      el('pre', { className: 'part-pre' }, sent.error));
  } else {
    body.append(el('p', { className: 'part-result-label' }, `Sent to the model · ${sent.options_count ?? 0} option(s)`),
      el('pre', { className: 'part-pre' }, `[system]\n${sent.system || ''}\n\n[user]\n${sent.user || ''}`));
  }
  if (c.recorded_reply) {
    body.append(el('p', { className: 'part-result-label' }, 'Recorded example reply'),
      el('pre', { className: 'part-pre' }, c.recorded_reply));
  }
  if (c.raw && c.raw !== c.recorded_reply) {
    body.append(el('p', { className: 'part-result-label' }, 'Model actually replied'),
      el('pre', { className: 'part-pre' }, c.raw));
  }
  if (c.deliverable != null) {
    body.append(el('p', { className: 'part-result-label' }, 'Deliverable (assembled by code)'),
      el('pre', { className: 'part-pre' }, JSON.stringify(c.deliverable, null, 2)));
  }
  if ((c.problems || []).length) {
    const ul = el('ul', { className: 'part-case-list' });
    for (const p of c.problems) ul.append(el('li', { className: 'part-case is-fail' },
      el('span', { className: 'part-case-dot' }), p));
    body.append(el('p', { className: 'part-result-label' }, 'Problems'), ul);
  }
  return el('details', { className: 'part-case-detail' }, summary, body);
}

function renderCasesResult(container, result) {
  container.replaceChildren();
  container.append(el('div', { className: 'part-result-head' },
    el('span', { className: 'badge ' + (result.meets_bar ? 'badge-success' : 'badge-danger') },
      result.meets_bar ? 'Meets bar' : 'Below bar'),
    el('span', { className: 'text-muted small' },
      result.replay ? 'replayed recorded replies — no model called' : `live · model: ${result.model}`)));
  // The fixed line the part expects the LLM to produce, and its named gap exit.
  container.append(el('div', { className: 'part-contract-box' },
    el('div', {}, el('span', { className: 'text-muted small' }, 'Model must reply  '), el('code', {}, result.output_line || '')),
    el('div', {}, el('span', { className: 'text-muted small' }, 'or the gap exit  '), el('code', {}, result.exit || ''))));
  const list = el('div', { className: 'part-case-list' });
  for (const c of result.cases || []) list.append(renderCaseDetail(c));
  container.append(list);
}

function renderTryResult(container, data) {
  container.replaceChildren();
  container.append(el('div', { className: 'part-result-head' },
    statusBadge(data.status),
    el('span', { className: 'text-muted small' },
      `${data.mode} · model: ${data.model}` + (data.retries_used ? ` · retried ${data.retries_used}×` : ''))));
  if ((data.problems || []).length) {
    const list = el('ul', { className: 'part-case-list' });
    for (const problem of data.problems) list.append(el('li', { className: 'part-case is-fail' },
      el('span', { className: 'part-case-dot' }), problem));
    container.append(el('p', { className: 'part-result-label' }, 'Problems'), list);
  }
  container.append(el('p', { className: 'part-result-label' }, 'Deliverable'),
    el('pre', { className: 'part-pre' }, JSON.stringify(data.deliverable, null, 2)));
  if (data.raw) {
    container.append(el('p', { className: 'part-result-label' }, "Model's raw reply"),
      el('pre', { className: 'part-pre' }, data.raw));
  }
  if ((data.tool_calls || []).length) {
    container.append(el('p', { className: 'part-result-label' }, 'Tool calls'),
      el('pre', { className: 'part-pre' },
        data.tool_calls.map((t) => `${t.tool} ${JSON.stringify(t.args)}`).join('\n')));
  }
}

/* ----- detail pane --------------------------------------------------------------------- */
function renderDetail(part) {
  const { inK, outK } = contractKinds(part);

  // Overview header.
  const head = el('header', { className: 'part-head' },
    el('div', { className: 'part-head-main' },
      el('h2', {}, part.name || part.id),
      el('code', { className: 'part-id' }, part.id)),
    el('div', { className: 'part-badges' },
      el('span', { className: 'badge badge-accent' }, MODE_LABEL[part.mode] || part.mode || 'pick'),
      el('span', { className: 'badge' }, inK),
      el('span', { className: 'part-arrow' }, '→'),
      el('span', { className: 'badge' }, outK)));

  const chips = el('div', { className: 'part-chips' },
    el('span', {}, el('span', { className: 'text-muted' }, 'tools '), (part.tools || []).join(', ') || 'none'),
    el('span', {}, el('span', { className: 'text-muted' }, 'reliability bar '), barText(part.reliability_bar)),
    el('span', {}, el('span', { className: 'text-muted' }, 'cases '), (part.cases || []).join(', ') || 'none'));

  // Section 1: run recorded cases, either by replaying the saved reply or against the live model.
  const casesResult = el('div', { className: 'part-result' });
  const replayBtn = el('button', { className: 'btn btn-primary', type: 'button' }, 'Replay recorded');
  const liveBtn = el('button', { className: 'btn', type: 'button' }, 'Run against model');
  async function runCases(replay) {
    for (const b of [replayBtn, liveBtn]) b.disabled = true;
    casesResult.replaceChildren(el('p', { className: 'text-muted small pulse' },
      replay ? 'Replaying the recorded replies…'
             : 'Asking the live model to answer each case (several calls — this can take a while)…'));
    try {
      const data = await getJson(`/api/agent-diagnostics/parts/${encodeURIComponent(part.id)}/run`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ replay }),
      });
      renderCasesResult(casesResult, data);
    } catch (err) {
      casesResult.replaceChildren(el('span', { className: 'badge badge-danger' }, 'Could not run'),
        el('p', { className: 'text-muted small' }, String(err.message || err)));
    } finally {
      for (const b of [replayBtn, liveBtn]) b.disabled = false;
    }
  }
  replayBtn.addEventListener('click', () => runCases(true));
  liveBtn.addEventListener('click', () => runCases(false));
  const casesCard = el('section', { className: 'card part-section' },
    el('div', { className: 'card-head' }, el('h3', {}, 'Recorded cases'),
      el('div', { className: 'part-btn-row' }, replayBtn, liveBtn)),
    el('p', { className: 'text-muted small' },
      'Each case is a saved example: an input, the tool output to feed, a known-good reply, and the status ' +
      'it should reach. Expand a case to see exactly what the part sends the model and what it accepts back. ' +
      '“Replay recorded” feeds the saved reply (deterministic — how the part is meant to work); ' +
      '“Run against model” asks your live model to answer instead (the real reliability check).'),
    casesResult);

  // Section 2: try it live.
  const tryResult = el('div', { className: 'part-result' });
  const question = el('textarea', { className: 'form-input part-field', rows: 2,
    placeholder: 'e.g. what is the incubation period of measles?' });
  const input = el('textarea', { className: 'form-input part-field part-mono', rows: 6 });
  input.value = inputTemplate(part);
  const model = el('input', { className: 'form-input', type: 'text', placeholder: 'model (blank = default)' });
  const tryBtn = el('button', { className: 'btn btn-primary', type: 'button' }, 'Run live');
  tryBtn.addEventListener('click', async () => {
    let inputObj;
    try {
      inputObj = input.value.trim() ? JSON.parse(input.value) : {};
    } catch (err) {
      tryResult.replaceChildren(el('span', { className: 'badge badge-danger' }, 'Input is not valid JSON'),
        el('p', { className: 'text-muted small' }, String(err.message || err)));
      return;
    }
    tryBtn.disabled = true;
    tryResult.replaceChildren(el('p', { className: 'text-muted small pulse' }, 'Running this agent against the model…'));
    try {
      const data = await getJson(`/api/agent-diagnostics/parts/${encodeURIComponent(part.id)}/try`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ question: question.value, input: inputObj, model: model.value.trim() }),
      });
      renderTryResult(tryResult, data);
    } catch (err) {
      tryResult.replaceChildren(el('span', { className: 'badge badge-danger' }, 'Could not run'),
        el('p', { className: 'text-muted small' }, String(err.message || err)));
    } finally {
      tryBtn.disabled = false;
    }
  });
  const tryCard = el('section', { className: 'card part-section' },
    el('div', { className: 'card-head' }, el('h3', {}, 'Try it with your own input')),
    el('label', { className: 'part-label' }, 'Question'), question,
    el('label', { className: 'part-label' }, `Input — JSON, this agent needs “${inK}”`), input,
    el('div', { className: 'part-try-row' }, model, tryBtn),
    tryResult);

  return el('div', { className: 'part-detail' },
    head,
    part.description ? el('p', { className: 'part-desc' }, part.description) : null,
    chips,
    casesCard,
    tryCard);
}

/* ----- sidebar ------------------------------------------------------------------------- */
function renderSidebar(parts, onSelect) {
  const search = el('input', { className: 'form-input part-search', type: 'search',
    placeholder: `Search ${parts.length} agents…`, 'aria-label': 'Search agents' });
  const listWrap = el('div', { className: 'part-list' });
  const buttons = new Map();

  const byMode = new Map();
  for (const part of parts) {
    const mode = part.mode || 'pick';
    if (!byMode.has(mode)) byMode.set(mode, []);
    byMode.get(mode).push(part);
  }
  const order = MODE_GROUPS.map(([m]) => m);
  const modes = [...byMode.keys()].sort((a, b) => order.indexOf(a) - order.indexOf(b));

  for (const mode of modes) {
    const meta = MODE_GROUPS.find(([m]) => m === mode) || [mode, mode, ''];
    const group = el('div', { className: 'part-group' });
    group.append(el('div', { className: 'part-group-head' },
      el('span', { className: 'part-group-name' }, meta[1]),
      el('span', { className: 'part-group-count' }, String(byMode.get(mode).length))));
    for (const part of byMode.get(mode).sort((a, b) => (a.name || a.id).localeCompare(b.name || b.id))) {
      const { pair } = contractKinds(part);
      const btn = el('button', { className: 'part-item', type: 'button', 'aria-current': 'false' },
        el('span', { className: 'part-item-name' }, part.name || part.id),
        el('span', { className: 'part-item-sub' }, pair));
      btn.dataset.hay = `${part.name || ''} ${part.id} ${pair}`.toLowerCase();
      btn.addEventListener('click', () => onSelect(part.id));
      buttons.set(part.id, btn);
      group.append(btn);
    }
    listWrap.append(group);
  }

  search.addEventListener('input', () => {
    const q = search.value.trim().toLowerCase();
    for (const [, btn] of buttons) {
      btn.hidden = q ? !btn.dataset.hay.includes(q) : false;
    }
    for (const group of listWrap.querySelectorAll('.part-group')) {
      const anyVisible = [...group.querySelectorAll('.part-item')].some((b) => !b.hidden);
      group.hidden = !anyVisible;
    }
  });

  const aside = el('aside', { className: 'part-sidebar' }, search, listWrap);
  return { aside, buttons };
}

/* ----- load ---------------------------------------------------------------------------- */
async function load() {
  if (!PANEL) return;
  wireViewSwitch();
  PANEL.replaceChildren(el('p', { className: 'text-muted', style: 'padding:1.25rem' }, 'Loading parts…'));

  let parts = [];
  try {
    const data = await getJson('/api/agent-diagnostics/parts');
    parts = (data && data.parts) || [];
  } catch (err) {
    PANEL.replaceChildren(el('div', { className: 'error-panel', style: 'margin:1.25rem' },
      el('strong', {}, 'Could not load parts. '), String(err.message || err)));
    return;
  }
  if (!parts.length) {
    PANEL.replaceChildren(el('p', { className: 'text-muted', style: 'padding:1.25rem' }, 'No parts in library/agents yet.'));
    return;
  }

  const detail = el('section', { className: 'part-main' });
  const { aside, buttons } = renderSidebar(parts, select);
  const body = el('div', { className: 'part-body' }, aside, detail);
  const topbar = el('div', { className: 'part-topbar' },
    el('h2', {}, 'Parts'),
    el('span', { className: 'text-muted small' },
      `${parts.length} one-job agents · pick one to run its cases or try it live`));
  PANEL.replaceChildren(el('div', { className: 'part-shell' }, topbar, body));

  function select(partId) {
    const part = parts.find((p) => p.id === partId);
    if (!part) return;
    for (const [id, btn] of buttons) btn.setAttribute('aria-current', id === partId ? 'true' : 'false');
    detail.replaceChildren(renderDetail(part));
    detail.scrollTop = 0;
  }

  // A Diagnose button in the Inventory preselects a part and sends us here on the Parts tab.
  let wanted = null;
  try {
    wanted = sessionStorage.getItem('novous.parts.diagnose');
    if (wanted) sessionStorage.removeItem('novous.parts.diagnose');
  } catch (_) { /* storage unavailable */ }
  if (wanted && parts.some((p) => p.id === wanted)) {
    document.querySelector('.diag-subtab[data-view="parts"]')?.click();
    select(wanted);
  } else {
    select(parts[0].id);
  }
}

load();
