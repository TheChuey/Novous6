/**
 * Run Inspector page (/run-inspector): one run's execution, context windows, scratchpad, artifacts and data
 * routing, from what each part of Novous recorded (orchestration_engine/telemetry/README.md, "Run Inspector").
 *
 * URL: ?run=<trace id>&agent=<agent>&step=<step id>&tab=execution|context|scratchpad|artifacts|routing&view=final
 * The page fetches each source's own routes and joins them in model.js; nothing here writes to a run.
 */
import { buildCalls, callLabel } from '/static/js/squad_context_model.js';
import { agentsOf, buildSteps, mergeEvents, mergeRuns } from './model.js';
import { renderExecution, renderTimeline } from './execution.js';
import { renderContextWindow } from './context_window.js';
import { renderScratchpad } from './scratchpad.js';
import { renderArtifacts } from './artifacts.js';
import { renderRouting } from './data_routing.js';
import { renderFinalAnswer } from './final_answer.js';
import { el, statusChip, when } from './dom.js';

const TABS = {
  execution: ['Execution', renderExecution],
  context: ['Context Window', renderContextWindow],
  scratchpad: ['Scratchpad', renderScratchpad],
  artifacts: ['Artifacts', renderArtifacts],
  routing: ['Data Routing', renderRouting],
};
const LAYOUT_KEY = 'novous.runInspector.layout';
const LEFT_DEFAULT = 20;
const LEFT_MIN = 12;
const LEFT_MAX = 40;
const LIVE_REFRESH_MS = 400;

const $ = role => document.querySelector(`[data-role="${role}"]`);
const app = $('app');
const status = $('status');
const panel = $('panel');
const finalView = $('final');

const state = {
  runs: [], run: null, steps: [], agents: [],
  data: { entries: [], events: [], requests: [], artifacts: [], result: null, scratchpadVersion: 0 },
  selection: { agent: '', step: '' }, tab: 'execution', view: '',
  tabState: { scratchpad: { kind: '', byTask: false }, artifacts: { open: '' } },
  stream: null, refreshTimer: null, panelKey: '', finalKey: '', requestCache: new Map(), loadToken: 0,
};

// --- fetching --------------------------------------------------------------------------------

async function getJson(url) {
  const response = await fetch(url);
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    const error = new Error(typeof body.detail === 'string' ? body.detail : `Request failed (${response.status})`);
    error.status = response.status;
    throw error;
  }
  return response.json();
}

/** A source that may hold nothing for this run: 404 (and 400, an id it cannot store) mean "not recorded". */
async function optional(url, problems) {
  try {
    return await getJson(url);
  } catch (error) {
    if (error.status !== 404 && error.status !== 400) problems.push(`${url}: ${error.message}`);
    return null;
  }
}

const enc = encodeURIComponent;

const api = {
  async request(requestId) {
    const key = `${state.run.run_id}/${requestId}`;
    if (!state.requestCache.has(key)) {
      state.requestCache.set(key, getJson(`/api/telemetry/runs/${enc(state.run.run_id)}/requests/${enc(requestId)}`)
        .catch(error => { state.requestCache.delete(key); throw error; }));
    }
    return state.requestCache.get(key);
  },
  artifactContent: (id, offset, limit) => getJson(`/api/artifacts/${enc(id)}/content?offset=${offset}&limit=${limit}`),
  lineage: id => getJson(`/api/artifacts/${enc(id)}/lineage`),
};

// --- URL state -------------------------------------------------------------------------------

function readUrl() {
  const params = new URLSearchParams(location.search);
  const tab = params.get('tab') || 'execution';
  return { run: params.get('run') || '', agent: params.get('agent') || '', step: params.get('step') || '',
    tab: TABS[tab] ? tab : 'execution', view: params.get('view') === 'final' ? 'final' : '' };
}

function writeUrl(push = false) {
  const params = new URLSearchParams();
  if (state.run) params.set('run', state.run.run_id);
  if (state.selection.agent) params.set('agent', state.selection.agent);
  if (state.selection.step) params.set('step', state.selection.step);
  if (state.tab !== 'execution') params.set('tab', state.tab);
  if (state.view) params.set('view', state.view);
  const url = `${location.pathname}?${params}`;
  if (url === `${location.pathname}${location.search}`) return;
  if (push) history.pushState(null, '', url); else history.replaceState(null, '', url);
}

// --- loading a run ---------------------------------------------------------------------------

async function loadRuns() {
  const problems = [];
  const [archived, scratchpads] = await Promise.all([
    optional('/api/telemetry/runs', problems), optional('/api/agent-memory/squad-scratchpads', problems)]);
  state.runs = mergeRuns(archived?.runs, scratchpads?.runs);
  fillRunPicker();
  if (problems.length) status.textContent = `Some sources could not be read: ${problems.join('; ')}`;
}

function fillRunPicker(current = state.run?.run_id) {
  const picker = $('run');
  picker.replaceChildren();
  for (const run of state.runs) {
    const where = run.inArchive ? '' : ' · scratchpad only';
    picker.add(new Option(`${run.squad_id || 'run'} · ${run.status || '?'} · ${when(run.started_at)}${where}`, run.run_id));
  }
  if (current && !state.runs.some(run => run.run_id === current)) picker.add(new Option(current, current), 0);
  if (current) picker.value = current;
}

async function loadRun(runId, { keepSelection = false } = {}) {
  const token = ++state.loadToken;
  stopLive();
  status.textContent = `Loading ${runId}…`;
  const problems = [];
  const base = `/api/telemetry/runs/${enc(runId)}`;
  const [archive, events, requests, artifacts, scratchpad] = await Promise.all([
    optional(base, problems), optional(`${base}/events`, problems), optional(`${base}/requests`, problems),
    optional(`/api/artifacts/runs/${enc(runId)}`, problems),
    optional(`/api/agent-memory/squad-scratchpads/${enc(runId)}`, problems),
  ]);
  if (token !== state.loadToken) return;
  const listed = state.runs.find(run => run.run_id === runId) || { run_id: runId };
  const meta = archive?.run || {};
  state.run = {
    ...listed, ...Object.fromEntries(Object.entries(meta).filter(([, value]) => value !== '' && value !== null)),
    status: scratchpad?.status || (meta.status && meta.status !== 'running' ? meta.status : listed.status || meta.status || ''),
    query: meta.query || scratchpad?.query || listed.query || '', squad_id: meta.squad_id || scratchpad?.squad_id || listed.squad_id || '',
  };
  state.data = {
    entries: scratchpad?.entries || [], events: events?.events || [], requests: requests?.requests || [],
    artifacts: artifacts?.artifacts || [], result: archive?.result || null, scratchpadVersion: scratchpad?.version || 0,
  };
  if (!keepSelection) state.selection = { agent: '', step: '' };
  derive();
  fillRunPicker(runId);
  document.title = `Run Inspector · ${state.run.squad_id || runId}`;
  const found = [state.data.entries.length, state.data.events.length, state.data.artifacts.length].some(Boolean) || archive;
  status.textContent = problems.length ? `Some sources could not be read: ${problems.join('; ')}`
    : found ? '' : 'Nothing was recorded for this run.';
  renderAll(true);
  if (state.run.status === 'running') startLive();
}

/** Recompute the joined model after any data change. */
function derive() {
  const calls = buildCalls(state.data.entries).map(call => ({ ...call, label: callLabel(call) }));
  state.steps = buildSteps({ calls, ...state.data });
  state.agents = agentsOf(state.steps, state.data.entries);
  if (state.selection.step && !state.steps.some(step => step.id === state.selection.step)) state.selection.step = '';
}

// --- live runs -------------------------------------------------------------------------------

function startLive() {
  const runId = state.run.run_id;
  const source = new EventSource(`/api/orchestration/stream/${enc(runId)}`);
  state.stream = source;
  $('live').hidden = false;
  source.addEventListener('telemetry', message => {
    let event;
    try { event = JSON.parse(message.data); } catch { return; }
    if (state.run?.run_id !== runId || event.event_type === 'AGENT_TOKEN') return;
    state.data.events = mergeEvents(state.data.events, [event]);
    clearTimeout(state.refreshTimer);
    if (event.event_type === 'RUN_COMPLETE') {
      stopLive();
      state.refreshTimer = setTimeout(() => {
        loadRuns().then(() => loadRun(runId, { keepSelection: true }))
          .catch(error => { status.textContent = `Could not reload: ${error.message}`; });
      }, LIVE_REFRESH_MS);
      return;
    }
    state.refreshTimer = setTimeout(() => refreshLive(runId), LIVE_REFRESH_MS);
  });
  source.addEventListener('error', () => {
    if (source.readyState === EventSource.CLOSED && state.stream === source) stopLive();
  });
}

function stopLive() {
  clearTimeout(state.refreshTimer);
  state.stream?.close();
  state.stream = null;
  $('live').hidden = true;
}

/** While a run is live: fetch what is new from each source, then redraw. */
async function refreshLive(runId) {
  const problems = [];
  const [entries, requests, artifacts] = await Promise.all([
    optional(`/api/agent-memory/squad-scratchpads/${enc(runId)}?after_version=${state.data.scratchpadVersion}`, problems),
    optional(`/api/telemetry/runs/${enc(runId)}/requests`, problems),
    optional(`/api/artifacts/runs/${enc(runId)}`, problems),
  ]);
  if (state.run?.run_id !== runId) return;
  if (entries) {
    const known = new Map(state.data.entries.map(entry => [entry.id, entry]));
    entries.entries.forEach(entry => known.set(entry.id, entry));
    state.data.entries = [...known.values()];
    state.data.scratchpadVersion = entries.version || state.data.scratchpadVersion;
  }
  if (requests) state.data.requests = requests.requests;
  if (artifacts) state.data.artifacts = artifacts.artifacts;
  derive();
  renderAll(false);
}

// --- rendering -------------------------------------------------------------------------------

const ctx = {
  get run() { return state.run; },
  get data() { return state.data; },
  get steps() { return state.steps; },
  get selection() { return state.selection; },
  api,
  select(next) {
    state.selection = { agent: next.agent || '', step: next.step || '' };
    writeUrl();
    renderAll(true);
  },
  openRun(runId, { tab = 'execution', artifact = '' } = {}) {
    state.tab = TABS[tab] ? tab : 'execution';
    state.view = '';
    state.tabState.artifacts.open = artifact;
    state.requestCache.clear();
    loadRun(runId).then(() => writeUrl(true)).catch(error => { status.textContent = error.message; });
  },
  showArtifact(artifactId) {
    const runId = String(artifactId).split('.A')[0];
    if (state.run && runId !== state.run.run_id && artifactId.includes('.A')) {
      ctx.openRun(runId, { tab: 'artifacts', artifact: artifactId });
      return;
    }
    state.tabState.artifacts.open = artifactId;
    setTab('artifacts');
  },
  showFinal() { setView('final'); },
  closeFinal() { setView(''); setTab('execution'); },
};

function panelKey() {
  const step = state.steps.find(item => item.id === state.selection.step);
  const { entries, events, requests, artifacts } = state.data;
  const counts = {
    execution: [events.length, entries.length], context: [step?.requests.length, step?.usage.length, step?.status],
    scratchpad: [entries.length], artifacts: [artifacts.length], routing: [entries.length, events.length],
  }[state.tab];
  return JSON.stringify([state.run?.run_id, state.tab, state.selection, counts]);
}

function renderAll(force) {
  if (!state.run) return;
  renderRunMeta();
  renderAgentPicker();
  renderTimeline($('timeline'), ctx);
  document.querySelectorAll('[data-tab]').forEach(tab => {
    const on = tab.dataset.tab === state.tab;
    tab.setAttribute('aria-selected', String(on));
    tab.tabIndex = on ? 0 : -1;
  });
  const key = panelKey();
  if (force || key !== state.panelKey) {
    const scroll = panel.scrollTop;
    TABS[state.tab][1](panel, ctx, state.tabState[state.tab]);
    if (!force) panel.scrollTop = scroll;
    state.panelKey = key;
  }
  renderFinal();
}

function renderRunMeta() {
  const box = $('run-meta');
  box.replaceChildren(statusChip(state.run.status), ' ', el('span', '', state.run.query || ''));
}

function renderAgentPicker() {
  const picker = $('agent');
  picker.replaceChildren(new Option('All agents', ''));
  state.agents.forEach(name => picker.add(new Option(name, name)));
  if (state.selection.agent && !state.agents.includes(state.selection.agent)) picker.add(new Option(state.selection.agent, state.selection.agent));
  picker.value = state.selection.agent;
}

/** The Final Answer view; redrawn only when the answer's sources change (live updates keep its scroll). */
function renderFinal() {
  const open = state.view === 'final';
  finalView.hidden = !open;
  app.inert = open;
  const key = JSON.stringify([state.run?.run_id, state.data.entries.length, Boolean(state.data.result)]);
  if (open && key !== state.finalKey) {
    renderFinalAnswer(finalView, ctx);
    state.finalKey = key;
  }
  if (!open) state.finalKey = '';
}

function setTab(tab) {
  state.tab = TABS[tab] ? tab : 'execution';
  writeUrl();
  renderAll(true);
}

function setView(view) {
  state.view = view;
  writeUrl(true);
  renderFinal();
  if (!view) panel.focus();
}

// --- layout: the resizable timeline column ---------------------------------------------------

const splitter = $('splitter');
const layout = { left: LEFT_DEFAULT, collapsed: false };

function applyLayout() {
  app.style.setProperty('--ri-left', `${layout.left}%`);
  app.classList.toggle('is-collapsed', layout.collapsed);
  splitter.setAttribute('aria-valuenow', String(Math.round(layout.left)));
  $('reopen').hidden = !layout.collapsed;
  try { localStorage.setItem(LAYOUT_KEY, JSON.stringify(layout)); } catch { /* storage unavailable */ }
}

function setLeft(percent) {
  layout.left = Math.round(Math.max(LEFT_MIN, Math.min(LEFT_MAX, percent)) * 10) / 10;
  applyLayout();
}

try {
  const stored = JSON.parse(localStorage.getItem(LAYOUT_KEY) || '{}');
  if (Number.isFinite(stored.left)) layout.left = Math.max(LEFT_MIN, Math.min(LEFT_MAX, stored.left));
  layout.collapsed = Boolean(stored.collapsed);
} catch { /* unreadable: keep the defaults */ }
splitter.setAttribute('aria-valuemin', String(LEFT_MIN));
splitter.setAttribute('aria-valuemax', String(LEFT_MAX));
applyLayout();

splitter.addEventListener('pointerdown', event => {
  if (event.button !== 0) return;
  event.preventDefault();
  splitter.setPointerCapture(event.pointerId);
  document.body.classList.add('ri-resizing');
  const move = moveEvent => {
    const box = app.getBoundingClientRect();
    setLeft((moveEvent.clientX - box.left) / box.width * 100);
  };
  const end = () => {
    splitter.removeEventListener('pointermove', move);
    document.body.classList.remove('ri-resizing');
  };
  splitter.addEventListener('pointermove', move);
  splitter.addEventListener('pointerup', end, { once: true });
  splitter.addEventListener('pointercancel', end, { once: true });
});
splitter.addEventListener('dblclick', () => setLeft(LEFT_DEFAULT));
splitter.addEventListener('keydown', event => {
  const step = event.shiftKey ? 5 : 1;
  const moves = { ArrowLeft: layout.left - step, ArrowRight: layout.left + step, Home: LEFT_MIN, End: LEFT_MAX };
  if (event.key in moves) {
    event.preventDefault();
    setLeft(moves[event.key]);
  } else if (event.key === 'Enter') {
    event.preventDefault();
    layout.collapsed = true;
    applyLayout();
    $('reopen').focus();
  }
});
$('collapse').addEventListener('click', () => { layout.collapsed = true; applyLayout(); $('reopen').focus(); });
$('reopen').addEventListener('click', () => { layout.collapsed = false; applyLayout(); splitter.focus(); });

// --- controls --------------------------------------------------------------------------------

$('run').addEventListener('change', event => ctx.openRun(event.target.value));
$('agent').addEventListener('change', event => {
  const agent = event.target.value;
  const step = state.steps.find(item => item.id === state.selection.step);
  ctx.select({ agent, step: step && (!agent || step.agent === agent || step.helpers.includes(agent)) ? step.id : '' });
});
$('refresh').addEventListener('click', () => {
  state.requestCache.clear();
  loadRuns().then(() => state.run && loadRun(state.run.run_id, { keepSelection: true }))
    .catch(error => { status.textContent = `Could not refresh: ${error.message}`; });
});
$('open-final').addEventListener('click', () => setView('final'));
const tabs = [...document.querySelectorAll('[data-tab]')];
tabs.forEach((tab, index) => {
  tab.addEventListener('click', () => setTab(tab.dataset.tab));
  tab.addEventListener('keydown', event => {
    const next = { ArrowRight: index + 1, ArrowLeft: index - 1, Home: 0, End: tabs.length - 1 }[event.key];
    if (next === undefined) return;
    event.preventDefault();
    const target = tabs[(next + tabs.length) % tabs.length];
    setTab(target.dataset.tab);
    target.focus();
  });
});
document.addEventListener('keydown', event => {
  if (event.key === 'Escape' && state.view === 'final') ctx.closeFinal();
});
// Printing shows only the final answer (run_inspector.css @media print), even from the main view.
window.addEventListener('beforeprint', () => {
  if (state.run && state.view !== 'final') {
    renderFinalAnswer(finalView, ctx);
    state.finalKey = '';
  }
});
window.addEventListener('popstate', () => {
  const url = readUrl();
  state.tab = url.tab;
  state.view = url.view;
  if (url.run && url.run !== state.run?.run_id) {
    state.selection = { agent: url.agent, step: url.step };
    loadRun(url.run, { keepSelection: true }).catch(error => { status.textContent = error.message; });
  } else {
    state.selection = { agent: url.agent, step: url.step };
    renderAll(true);
  }
});

// --- start -----------------------------------------------------------------------------------

(async () => {
  const url = readUrl();
  state.tab = url.tab;
  state.view = url.view;
  try {
    await loadRuns();
    const runId = url.run || state.runs[0]?.run_id;
    if (!runId) {
      status.textContent = 'No runs yet. Start a squad run; its record appears here.';
      return;
    }
    state.selection = { agent: url.agent, step: url.step };
    await loadRun(runId, { keepSelection: true });
    writeUrl();
  } catch (error) {
    status.textContent = `The Run Inspector could not load: ${error.message}`;
  }
})();
