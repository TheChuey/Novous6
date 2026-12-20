/**
 * Orchestrator Manager (/orchestrator-manager): one Manager agent controls the Leads of the squads
 * (orchestration/MANAGER_ORCHESTRATION.md). This page organizes squads: add them to the Manager's graph,
 * draw the moves it may make (START -> squad -> ... -> FINISH), write the Manager's prompt, and run a
 * request. Squads and their Leads are built in Squad Developer. Its page is
 * frontend/pages/orchestrator_manager.html, its own styles css/orchestrator_manager.css; the header, the
 * Support menu and the support sections come from app.js.
 */
import { Api } from './api.js';
import { startPage } from './app.js';
import { appendMarkdown } from './markdown.js';
import { esc } from './shell.js';
import { openSquadScratchpad } from './squad_scratchpad.js';
import { renderArchitectCanvas } from './squads/architect_canvas.js';
import {
  FINISH, LIMIT_RANGES, NODE_RANGES, START, executionOrder, isRework, pipelineDepths, placeInOrder,
  safeLabelEdit,
} from './squads/pipeline_model.js';
import { createManagerCanvas } from './manager/manager_canvas.js';
import {
  MANAGER_ID, MANAGER_LIMITS, addSquad, checkManager, draftFromDescribe, fillTemplate, hasSquad, layoutManager,
  refreshSquadList,
  removeSquad, sameDraft, savePayload, setLimit, setNodeSetting,
} from './manager/manager_model.js';

const DEVELOPER = '/squad-developer';
const POLL_MS = 3000;
let mounted = null;  // the open view: { dirty(), dispose() }

/** Before the view is left (a support section, Squad Developer): unsaved Manager changes ask first. */
export function leaveOrchestratorManager() {
  if (!mounted) return true;
  if (mounted.dirty() && !confirm('The Manager has unsaved changes. Leave without saving them?')) return false;
  mounted.dispose();
  mounted = null;
  return true;
}

function clone(value) {
  return JSON.parse(JSON.stringify(value));
}

function developerLink(squadId, label = 'Open in Squad Developer ↗') {
  return `<a class="small om-link" href="${DEVELOPER}?squad=${encodeURIComponent(squadId)}">${esc(label)}</a>`;
}

function healthBadge(status) {
  if (!status) return '';
  const cls = status === 'healthy' ? 'badge-success' : status === 'degraded' ? 'badge-warning' : 'badge-danger';
  return `<span class="badge ${cls}">${esc(status)}</span>`;
}

function plural(count, word) {
  return `${count} ${word}${count === 1 ? '' : 's'}`;
}

// Novus7: a squad built from parts carries an input -> output contract, derived from its first and last
// part members. Shown so an incompatible handoff is visible before a run.
function contractLine(squad) {
  const inK = squad.input_contract || '';
  const outK = squad.output_contract || '';
  if (!inK && !outK) return '';
  return `<span class="small om-contract">contract: ${esc(inK || '—')} → ${esc(outK || '—')}</span>`;
}

export function renderOrchestratorManager(container, payload = null) {
  mounted?.dispose();
  container.innerHTML = `
    <div class="sq-page om-page">
      <header class="sq-page-head">
        <div>
          <h2>Orchestrator Manager</h2>
          <p class="text-muted">One Manager agent controls the Leads of your squads. Add squads to its graph, draw the
            moves it may make, and give it a request. Squads and their Leads are built in
            <a class="om-link" href="${DEVELOPER}">Squad Developer</a>.</p>
        </div>
      </header>
      <div class="om-layout">
        <aside class="card om-squads" aria-label="Squads">
          <h3>Squads</h3>
          <div class="om-squad-list" data-role="squads"><p class="text-muted small">Loading squads…</p></div>
          <p class="small om-squads-foot"><a class="om-link" href="${DEVELOPER}?create=1">+ Build a new squad in Squad Developer</a></p>
        </aside>
        <section class="om-main">
          <div class="om-toolbar">
            <button type="button" class="btn btn-sm" data-act="connect" aria-pressed="false"
              title="Click START or a squad, then the squad that may follow it">Connect</button>
            <button type="button" class="btn btn-sm" data-act="tidy">Tidy layout</button>
            <button type="button" class="btn btn-sm btn-primary" data-act="save">Save</button>
            <span class="om-unsaved" data-role="unsaved" hidden>Unsaved</span>
          </div>
          <ul class="om-problems" data-role="problems"></ul>
          <div class="om-canvas-host"><svg class="om-canvas" data-role="canvas" tabindex="0" role="group" aria-label="The Manager's graph of squads"></svg></div>
          <div class="om-order" data-role="order"></div>
          <p class="om-status" data-role="status" role="status" aria-live="polite"></p>
          <div class="card om-run">
            <label for="om-request"><strong>Request for the Manager</strong></label>
            <textarea id="om-request" class="form-input" data-role="request" rows="3" maxlength="20000"
              placeholder="What should the squads do? The Manager splits the work between them."></textarea>
            <label for="om-topic-plan"><strong>Topic plan</strong>
              <span class="small text-muted">(optional) a Topic Explorer run's plan for the Research Squad to search</span></label>
            <select id="om-topic-plan" class="form-input" data-role="topic-plan">
              <option value="">None: Topic Explorer plans the topic first</option>
            </select>
            <div class="om-run-actions">
              <button type="button" class="btn btn-primary" data-act="run">▶ Run</button>
              <button type="button" class="btn" data-act="open-run" hidden>Open live view</button>
              <button type="button" class="btn btn-danger" data-act="stop" hidden>Stop</button>
              <span class="small text-muted" data-role="run-status"></span>
            </div>
            <div class="om-run-result" data-role="run-result"></div>
          </div>
        </section>
        <aside class="card om-inspector" data-role="inspector" aria-label="Inspector"></aside>
      </div>
    </div>`;

  const $ = role => container.querySelector(`[data-role="${role}"]`);
  const squadList = $('squads');
  const inspector = $('inspector');
  const state = {
    described: null, squads: {}, draft: null, saved: null, selection: null,
    defaults: { node: {}, limits: {}, model: '' }, models: [], template: '', blueprints: new Map(),
    run: null, connect: false,
  };

  const dirty = () => Boolean(state.draft && state.saved && !sameDraft(state.draft, state.saved));
  const nameOf = id => (id === START || id === FINISH ? id : id === MANAGER_ID ? (state.draft.name || 'Manager')
    : state.squads[id]?.name || id);

  function say(text, tone = '') {
    const status = $('status');
    status.textContent = text || '';
    status.className = `om-status${tone ? ` is-${tone}` : ''}`;
  }

  const canvas = createManagerCanvas($('canvas'), {
    draft: () => state.draft,
    squad: id => state.squads[id] || null,
    selection: () => state.selection,
    select,
    changed,
    remove: removeSquadNow,
    say,
  });

  // --- Loading -------------------------------------------------------------------------------

  function apply(described) {
    state.described = described;
    state.squads = Object.fromEntries(described.squads.map(squad => [squad.id, squad]));
    state.defaults = described.defaults || state.defaults;
    state.draft = draftFromDescribe(described);
    layoutManager(state.draft);  // positions for squads without one, so a fresh load is not "Unsaved"
    state.saved = clone(state.draft);
    if (state.selection?.type === 'edge' || (state.selection?.id && !state.squads[state.selection.id]
        && !hasSquad(state.draft, state.selection.id))) state.selection = null;
    renderAll();
  }

  async function load() {
    const [described, models, template, plans] = await Promise.all([
      Api.getManager(),
      Api.getModels().catch(() => ({})),
      Api.getManagerTemplate().catch(() => ({ template: '' })),
      Api.listTopicPlans().catch(() => ({ plans: [] })),
    ]);
    state.models = (models.models || []).filter(model => !/embed/i.test(model));
    state.template = template.template || '';
    renderTopicPlans(plans.plans || []);
    if (payload?.squadId) state.selection = { type: 'node', id: payload.squadId };
    apply(described);
    if (!described.exists) say('Set up the Manager: add squads, connect them, load the prompt template, then Save.');
  }

  // --- Rendering -----------------------------------------------------------------------------

  /** The Topic plan picker: successful Topic Explorer runs, newest first; the chosen one goes with the run. */
  function renderTopicPlans(plans) {
    const select = $('topic-plan');
    const when = iso => (iso ? new Date(iso).toLocaleString() : '');
    select.innerHTML = '<option value="">None: Topic Explorer plans the topic first</option>' + plans.map(plan =>
      `<option value="${esc(plan.run_id)}" title="${esc(plan.query)}">${esc(plan.topic)} (${plan.subtopics} subtopics, `
      + `${plan.calls} calls) · ${esc(when(plan.finished_at))} · ${esc(plan.run_id)}</option>`).join('');
  }

  function renderAll() {
    renderSquads();
    canvas.render();
    renderOrder();
    renderProblems();
    renderInspector();
    renderDirty();
  }

  /** After an edit of the graph (canvas, list, order strip). */
  function changed() {
    canvas.render();
    renderSquads();
    renderOrder();
    renderProblems();
    renderDirty();
    if (state.selection?.type === 'edge') renderInspector();
  }

  function renderDirty() {
    $('unsaved').hidden = !dirty();
  }

  function renderProblems(problems = checkManager(state.draft, state.squads)) {
    $('problems').innerHTML = problems.map(problem => `<li>${esc(problem)}</li>`).join('');
  }

  function squadCard(squad) {
    const inGraph = hasSquad(state.draft, squad.id);
    const members = squad.members?.length || 0;
    return `
      <div class="om-squad${inGraph ? ' is-in' : ''}${squad.runnable ? '' : ' is-blocked'}">
        <div class="om-squad-head">
          <button type="button" class="om-squad-name" data-select="${esc(squad.id)}">${esc(squad.name)}</button>
          ${healthBadge(squad.health)}
        </div>
        <span class="small text-muted">Lead: ${esc(squad.lead_name || 'none')} · ${plural(members, 'member')}</span>
        ${contractLine(squad)}
        ${squad.runnable ? '' : `<span class="small text-danger">${esc(squad.problem)}</span>`}
        <div class="om-squad-actions">
          ${inGraph ? '<span class="badge badge-success">✓ In the graph</span>'
            : `<button type="button" class="btn btn-sm" data-add="${esc(squad.id)}" ${squad.runnable ? '' : 'disabled'}>+ Add to graph</button>`}
          ${developerLink(squad.id)}
        </div>
      </div>`;
  }

  function renderSquads() {
    const missing = state.draft.members.map(member => member.agent_id).filter(id => !state.squads[id]);
    const cards = [
      ...missing.map(id => `
        <div class="om-squad is-blocked is-in">
          <strong>${esc(id)}</strong>
          <span class="small text-danger">This squad no longer exists.</span>
          <div class="om-squad-actions"><button type="button" class="btn btn-sm btn-danger" data-remove="${esc(id)}">Remove from graph</button></div>
        </div>`),
      ...state.described.squads.map(squadCard),
    ];
    squadList.innerHTML = cards.join('') || `
      <div class="om-empty-state">
        <p>No squads yet.</p>
        <a class="btn btn-primary btn-sm" href="${DEVELOPER}?create=1">Build one in Squad Developer</a>
      </div>`;
  }

  function renderOrder() {
    const { order, loose, straight } = executionOrder(state.draft);
    const steps = order.map((id, index) => `
      <li>
        <span class="om-order-num">${index + 1}</span>
        <button type="button" class="om-order-name" data-select="${esc(id)}">${esc(nameOf(id))}</button>
        <button type="button" class="om-order-move" data-move="${esc(id)}" data-to="${index - 1}" ${index === 0 ? 'disabled' : ''}
          aria-label="Move ${esc(nameOf(id))} earlier">‹</button>
        <button type="button" class="om-order-move" data-move="${esc(id)}" data-to="${index + 1}" ${index === order.length - 1 ? 'disabled' : ''}
          aria-label="Move ${esc(nameOf(id))} later">›</button>
      </li>`).join('');
    $('order').innerHTML = state.draft.members.length ? `
      <span class="text-muted">Order:</span>
      <ol class="om-order-list"><li><span class="om-order-terminal">START</span></li>${steps}<li><span class="om-order-terminal">FINISH</span></li></ol>
      ${straight ? '' : '<span class="small text-muted">The graph branches or skips squads; moving a squad makes it a straight line.</span>'}
      ${loose.length ? `<span class="small text-warning">Not connected: ${loose.map(id => esc(nameOf(id))).join(', ')}</span>` : ''}` : '';
  }

  // --- Inspector -----------------------------------------------------------------------------

  function renderInspector() {
    const selection = state.selection;
    if (selection?.type === 'edge' && state.draft.edges[selection.index]) renderEdgeInspector(selection.index);
    else if (selection?.type === 'node' && ![MANAGER_ID, START, FINISH].includes(selection.id)) renderSquadInspector(selection.id);
    else renderManagerInspector();
  }

  function numberInput(attr, key, value, placeholder, [low, high]) {
    return `<input type="number" class="form-input" ${attr}="${key}" min="${low}" max="${high}" step="1"
      placeholder="${esc(placeholder ?? '')}" value="${value ?? ''}">`;
  }

  function renderManagerInspector() {
    const draft = state.draft;
    const models = [...new Set([...state.models, ...(draft.model ? [draft.model] : [])])];
    inspector.innerHTML = `
      <div class="om-inspector-head"><h3>Manager</h3><span class="badge badge-warning">controls the Leads</span></div>
      <p class="small text-muted">Each turn the Manager chooses the next squad along the arrows and gives its Lead a task;
        at the end it writes the final answer from the squads' results. It has no tools.</p>
      <label>Name <input class="form-input" data-field="name" maxlength="80"></label>
      <label>Description <input class="form-input" data-field="description" maxlength="500"></label>
      <label>Model
        <select class="form-select" data-field="model">
          <option value="">Default (${esc(state.defaults.model || 'qwen2.5-coder:14b')})</option>
          ${models.map(model => `<option value="${esc(model)}"${model === draft.model ? ' selected' : ''}>${esc(model)}</option>`).join('')}
        </select></label>
      <label>Objective <textarea class="form-input" data-field="objective" rows="2" maxlength="2000"
        placeholder="What the Manager is for; Load template puts it in the prompt"></textarea></label>
      <div class="om-grid">
        ${Object.entries(MANAGER_LIMITS).map(([key, label]) => `<label>${esc(label)}
          ${numberInput('data-limit', key, draft.limits[key], state.defaults.limits?.[key], LIMIT_RANGES[key])}</label>`).join('')}
      </div>
      <div class="om-prompt-head">
        <strong>Prompt</strong>
        <button type="button" class="btn btn-sm" data-act="template">Load template</button>
        <button type="button" class="btn btn-sm" data-act="refresh-list" title="Rewrite the prompt's ## Squads section from the graph">Update squad list</button>
      </div>
      <textarea class="form-input om-prompt" data-field="prompt" rows="18" spellcheck="false" aria-label="The Manager's prompt"></textarea>
      <p class="small text-muted">Novous adds the decision rules (choose a squad or finish, as JSON) to this prompt on every
        turn, so the prompt never needs to explain them.</p>`;
    for (const field of ['name', 'description', 'objective', 'prompt']) {
      inspector.querySelector(`[data-field="${field}"]`).value = draft[field] || '';
    }
  }

  function renderSquadInspector(id) {
    const squad = state.squads[id];
    const inGraph = hasSquad(state.draft, id);
    const node = state.draft.nodes[id] || {};
    inspector.innerHTML = `
      <div class="om-inspector-head"><h3>${esc(nameOf(id))}</h3><span class="badge">squad</span></div>
      ${!squad ? '<p class="small text-danger">This squad no longer exists (it was deleted in Squad Developer). Remove it from the graph.</p>' : `
        <p class="small">${esc(squad.objective || squad.description || 'No objective.')}</p>
        <p class="small text-muted">Lead: <strong>${esc(squad.lead_name || 'none')}</strong> · members:
          ${esc(squad.members.join(', ') || 'none')}</p>
        <p class="small">${contractLine(squad) || '<span class="text-muted">contract: not built from parts</span>'}</p>
        ${squad.runnable ? '' : `<p class="small text-danger">Cannot run: ${esc(squad.problem)}</p>`}
        <div class="sq-canvas-host om-preview" data-role="preview"><p class="small text-muted">Loading the squad…</p></div>`}
      ${inGraph ? `
        <div class="om-grid om-grid-2">
          <label>Max calls ${numberInput('data-node-setting', 'max_calls', node.max_calls, state.defaults.node?.max_calls, NODE_RANGES.max_calls)}</label>
          <label>Timeout (s) ${numberInput('data-node-setting', 'timeout_s', node.timeout_s, state.defaults.node?.timeout_s, NODE_RANGES.timeout_s)}</label>
        </div>
        <p class="small text-muted">How many tasks the Manager may give this squad, and how long one squad run may take.</p>` : ''}
      <div class="om-inspector-actions">
        ${inGraph ? `<button type="button" class="btn btn-sm btn-danger" data-remove="${esc(id)}">Remove from graph</button>`
          : squad?.runnable ? `<button type="button" class="btn btn-sm btn-primary" data-add="${esc(id)}">+ Add to graph</button>` : ''}
        ${squad ? developerLink(id) : ''}
      </div>`;
    if (squad) showPreview(id);
  }

  async function showPreview(id) {
    const host = inspector.querySelector('[data-role="preview"]');
    try {
      if (!state.blueprints.has(id)) state.blueprints.set(id, await Api.getSquadBlueprint(id));
      if (host.isConnected) renderArchitectCanvas(host, state.blueprints.get(id));
    } catch (err) {
      if (host.isConnected) host.innerHTML = `<p class="small text-muted">No preview: ${esc(err.message)}</p>`;
    }
  }

  function renderEdgeInspector(index) {
    const edge = state.draft.edges[index];
    const [from, to] = edge;
    const rework = isRework(pipelineDepths(state.draft.edges), edge);
    inspector.innerHTML = `
      <div class="om-inspector-head"><h3>Arrow</h3>${rework ? '<span class="badge badge-warning">rework</span>' : ''}</div>
      <p>${esc(nameOf(from))} → ${esc(nameOf(to))}</p>
      <p class="small text-muted">${to === FINISH ? `The Manager may finish after ${esc(nameOf(from))}.`
        : rework ? `The Manager may send the work back to ${esc(nameOf(to))}.`
        : `After ${esc(nameOf(from))}, the Manager may give ${esc(nameOf(to))} a task.`}</p>
      <div class="om-inspector-actions"><button type="button" class="btn btn-sm btn-danger" data-act="delete-edge">Delete arrow</button></div>`;
  }

  // --- Editing -------------------------------------------------------------------------------

  function select(selection) {
    state.selection = selection;
    canvas.render();
    renderInspector();
  }

  /** The prompt's squad list follows the graph, when the prompt has one. */
  function followSquadList() {
    state.draft.prompt = refreshSquadList(state.draft.prompt, state.draft, state.squads);
    const prompt = inspector.querySelector('[data-field="prompt"]');
    if (prompt) prompt.value = state.draft.prompt;
  }

  function addSquadNow(id) {
    const problem = addSquad(state.draft, id);
    if (problem) { say(problem, 'warning'); return; }
    layoutManager(state.draft);
    followSquadList();
    say(`Added ${nameOf(id)} as the last step.`);
    state.selection = { type: 'node', id };
    changed();
    renderInspector();
  }

  function removeSquadNow(id) {
    const name = nameOf(id);
    removeSquad(state.draft, id);
    followSquadList();
    say(`Removed ${name} from the graph; the squads before it now lead to the squads after it.`);
    state.selection = null;
    changed();
    renderInspector();
  }

  inspector.addEventListener('input', event => {
    const target = event.target;
    const field = target.dataset.field;
    if (field) {
      if (field === 'name' || field === 'description') {
        const edit = safeLabelEdit(target.value, target.selectionStart ?? target.value.length);
        if (edit) { target.value = edit.value; target.setSelectionRange(edit.caret, edit.caret); }
      }
      state.draft[field] = target.value;
      if (field === 'name') { state.draft.lead.name = target.value; canvas.render(); }
    } else if (target.dataset.limit) {
      setLimit(state.draft, target.dataset.limit, target.value);
    } else if (target.dataset.nodeSetting && state.selection?.id) {
      setNodeSetting(state.draft, state.selection.id, target.dataset.nodeSetting, target.value);
    } else {
      return;
    }
    renderProblems();
    renderDirty();
  });
  inspector.addEventListener('change', event => {
    if (event.target.dataset.field === 'model') {  // a select fires change, not always input
      state.draft.model = event.target.value;
      renderProblems();
      renderDirty();
    }
  });

  inspector.addEventListener('click', event => {
    const act = event.target.closest('[data-act]')?.dataset.act;
    if (act === 'template') {
      if (!state.template) { say('The template could not be loaded.', 'error'); return; }
      if (state.draft.prompt.trim() && !confirm('Replace the prompt with the template?')) return;
      state.draft.prompt = fillTemplate(state.template, state.draft, state.squads);
      inspector.querySelector('[data-field="prompt"]').value = state.draft.prompt;
      say('Template loaded with the squads in the graph. Edit it, then Save.');
    } else if (act === 'refresh-list') {
      const before = state.draft.prompt;
      followSquadList();
      say(before === state.draft.prompt
        ? 'The squad list is already current, or the prompt has no "## Squads" section (Load template adds one).'
        : 'Squad list updated.');
    } else if (act === 'delete-edge' && state.selection?.type === 'edge') {
      canvas.deleteSelected();
      return;
    } else {
      return;
    }
    renderProblems();
    renderDirty();
  });

  // Squad list, order strip, toolbar and run box.
  container.addEventListener('click', event => {
    const add = event.target.closest('[data-add]');
    const remove = event.target.closest('[data-remove]');
    const pick = event.target.closest('[data-select]');
    const move = event.target.closest('[data-move]');
    const act = event.target.closest('.om-main [data-act]')?.dataset.act;
    if (add) addSquadNow(add.dataset.add);
    else if (remove) removeSquadNow(remove.dataset.remove);
    else if (pick) select({ type: 'node', id: pick.dataset.select });
    else if (move) {
      placeInOrder(state.draft, move.dataset.move, Number(move.dataset.to));
      layoutManager(state.draft, true);
      say(`Moved ${nameOf(move.dataset.move)}; the graph is now a straight line in this order.`);
      changed();
    } else if (act === 'connect') {
      state.connect = canvas.toggleConnect();
      event.target.closest('[data-act]').setAttribute('aria-pressed', String(state.connect));
    } else if (act === 'tidy') {
      layoutManager(state.draft, true);
      changed();
    } else if (act === 'save') save();
    else if (act === 'run') run();
    else if (act === 'open-run' && state.run) openSquadScratchpad(state.run.traceId, { view: 'context' });
    else if (act === 'stop') stop();
  });

  async function save() {
    const problems = checkManager(state.draft, state.squads);
    if (problems.length) { renderProblems(problems); say('Fix the problems above before saving.', 'warning'); return; }
    const button = container.querySelector('[data-act="save"]');
    button.disabled = true;
    try {
      apply(await Api.saveManager(savePayload(state.draft)));
      say('Saved.');
    } catch (err) {
      say(`Not saved: ${err.message}`, 'error');
      if (err.problems?.length) renderProblems(err.problems);
    } finally {
      button.disabled = false;
    }
  }

  // --- Running -------------------------------------------------------------------------------

  function runStatus(text) {
    $('run-status').textContent = text;
  }

  function showRunButtons(running) {
    container.querySelector('[data-act="open-run"]').hidden = !state.run;
    container.querySelector('[data-act="stop"]').hidden = !running;
    container.querySelector('[data-act="run"]').disabled = running;
  }

  async function run() {
    const topicPlan = $('topic-plan').value;
    const query = $('request').value.trim() || (topicPlan ? 'Research the topic in the chosen topic plan.' : '');
    if (!query) { runStatus('Write a request first.'); return; }
    if (dirty()) { runStatus('Save the Manager first: a run uses the saved Manager.'); return; }
    const problems = checkManager(state.draft, state.squads);
    if (problems.length) { renderProblems(problems); runStatus('Fix the problems above first.'); return; }
    try {
      const started = await Api.startManagerRun(query, topicPlan ? { topic_plan_run: topicPlan } : {});
      state.run = { traceId: started.trace_id, timer: null };
      $('run-result').replaceChildren();
      showRunButtons(true);
      runStatus('Running… each squad runs in turn; the live view follows the Manager.');
      openSquadScratchpad(started.trace_id, { view: 'context' });
      poll();
    } catch (err) {
      runStatus(`Could not start: ${err.message}`);
      if (err.problems?.length) renderProblems(err.problems);
    }
  }

  function poll() {
    const current = state.run;
    clearTimeout(current?.timer);
    if (!current || !container.isConnected) return;
    current.timer = setTimeout(async () => {
      try {
        showResult(await Api.getOrchestrationRunResult(current.traceId));
      } catch {
        poll();  // 404 until the run has finished
      }
    }, POLL_MS);
  }

  async function stop() {
    if (!state.run) return;
    try {
      await Api.cancelOrchestrationRun(state.run.traceId);
      runStatus('Stopping… the running squad stops at its next step, then the Manager stops.');
    } catch (err) {
      runStatus(`Could not stop: ${err.message}`);
    }
  }

  function showResult(result) {
    showRunButtons(false);
    runStatus(`Finished: ${result.status}.`);
    const box = $('run-result');
    const ledger = result.result_payload?.ledger || [];
    const cls = result.status === 'success' ? 'badge-success'
      : ['incomplete', 'cancelled'].includes(result.status) ? 'badge-warning' : 'badge-danger';
    box.innerHTML = `
      <p><span class="badge ${cls}">${esc(result.status)}</span>
        ${ledger.length ? ` ${plural(ledger.length, 'squad task')}` : ''}</p>
      ${ledger.length ? `<ol class="om-ledger">${ledger.map(task => `
        <li><strong>${esc(task.id)}</strong> ${esc(nameOf(task.agent))} · ${esc(task.status)}
          ${task.child_trace_id ? `<button type="button" class="btn btn-sm" data-child="${esc(task.child_trace_id)}">Open squad run</button>` : ''}</li>`).join('')}</ol>` : ''}
      <div class="prompt-rich-markdown om-answer" data-role="answer"></div>`;
    appendMarkdown(box.querySelector('[data-role="answer"]'), result.final_answer || '(No final answer returned.)');
  }

  $('run-result').addEventListener('click', event => {
    const child = event.target.closest('[data-child]');
    if (child) openSquadScratchpad(child.dataset.child, { view: 'context' });
  });

  const beforeUnload = event => {
    if (dirty()) { event.preventDefault(); event.returnValue = ''; }
  };
  window.addEventListener('beforeunload', beforeUnload);
  mounted = {
    dirty,
    dispose() {
      window.removeEventListener('beforeunload', beforeUnload);
      clearTimeout(state.run?.timer);
      state.run = null;
    },
  };

  load().catch(err => {
    squadList.innerHTML = `<p class="text-danger small">Could not load the Manager: ${esc(err.message)}</p>`;
  });
}

startPage({ page: 'orchestrator-manager', render: renderOrchestratorManager, leave: leaveOrchestratorManager });
