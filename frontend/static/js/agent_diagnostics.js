import { Api } from './api.js';

const root = document.getElementById('diagnostics');
root.innerHTML = `
  <div class="diag-page">
    <h2>Agent Diagnostics &amp; Stability Control</h2>
    <p>Test one agent with a simulated assignment. Simulated tools never run the real tool.
       Results and cases are stored locally and may contain private data.</p>
    <div class="diag-grid">
      <section class="card diag-card">
        <h3>Test case</h3>
        <form id="case-form" class="diag-form">
          <label>Saved cases <select class="form-select" id="cases"><option value="">Select a saved case…</option></select></label>
          <label>Squad <select class="form-select" name="squad_id" id="squad"><option value="">Shared / no squad</option></select></label>
          <label>Agent type <select class="form-select" name="kind" id="kind">
            <option value="subagent">Subagent</option><option value="micro">Micro agent</option></select></label>
          <label>Agent <select class="form-select" name="agent_id" id="agent" required><option value="">Select an agent…</option></select></label>
          <label>Definition <select class="form-select" name="definition_source" id="definition">
            <option value="saved">Saved definition</option><option value="draft">Draft snapshot from Squad Developer</option></select></label>
          <div class="diag-full diag-agent" id="agent-info">Select an agent to see its job and available tools.</div>
          <div class="diag-full diag-actions">
            <button type="button" class="btn" id="suggest">Suggest test cases</button>
            <button type="button" class="btn" id="model-check">Check model and tools</button>
          </div>
          <div class="diag-full" id="assistance" aria-live="polite"></div>
          <label class="diag-full">Task for the agent <textarea class="form-input" name="task" rows="3" required></textarea></label>
          <label class="diag-full">Input / work to examine <textarea class="form-input" name="work" rows="3"></textarea></label>
          <label class="diag-full">Expected output guidance (shown to the agent; not an automatic check)
            <textarea class="form-input" name="expected_output" rows="2"></textarea></label>
          <details class="diag-full" id="advanced">
            <summary>Advanced settings and simulated tools</summary>
            <div class="diag-form diag-advanced">
              <label>Name <input class="form-input" name="name" value="Untitled case" required maxlength="120"></label>
              <label>Model (blank uses agent default) <input class="form-input" name="model" list="models"><datalist id="models"></datalist></label>
              <label>Timeout per run (seconds) <input class="form-input" name="timeout_s" type="number" min="10" max="1800" value="120" required></label>
              <label>Repeats <input class="form-input" name="repeats" type="number" min="1" max="20" value="1" required></label>
              <label>Tool mode <select class="form-select" name="mode" id="mode">
                <option value="simulated">Simulated fixtures</option><option value="live">Live tools and skills</option></select></label>
              <label>Expected execution status (optional) <input class="form-input" name="expected_status" placeholder="success, pass, fail…"></label>
              <label>Output contains (optional automatic check) <input class="form-input" name="output_contains"></label>
              <label class="diag-full">Squad objective (optional, included in the agent input)
                <textarea class="form-input" name="objective" rows="2"></textarea></label>
              <label class="diag-full">Additional simulated squad context (included in the agent input)
                <textarea class="form-input" name="context" rows="3"></textarea></label>
              <label class="diag-full">Tool fixtures (JSON array: tool, args, result)
                <textarea class="form-input" name="fixtures" rows="4" spellcheck="false">[]</textarea></label>
              <label class="diag-full">Micro-agent evidence (JSON array: tool, content, args, agent, scope)
                <textarea class="form-input" name="evidence" rows="4" spellcheck="false">[]</textarea></label>
              <p class="diag-full">Simulated external tool calls need an exact fixture. A simulated check result is not proof of real validation.</p>
            </div>
          </details>
          <div class="diag-full diag-actions">
            <button type="submit" class="btn btn-primary">Run diagnostic</button>
            <button type="button" class="btn" id="save">Save case</button>
            <button type="button" class="btn" id="cancel" disabled>Cancel run</button>
          </div>
          <p class="diag-full diag-status" id="status" role="status" aria-live="polite"></p>
        </form>
      </section>
      <section class="card diag-card diag-results">
        <h3>Results</h3>
        <p>Fixture results and supplied evidence are simulated, not evidence from a squad run.</p>
        <label>Saved runs <select class="form-select" id="saved-runs"><option value="">Select a saved run…</option></select></label>
        <div id="results"><p>No diagnostic run yet.</p></div>
      </section>
    </div>
  </div>`;

const form = document.getElementById('case-form');
const field = name => form.elements.namedItem(name);
const status = document.getElementById('status');
const results = document.getElementById('results');
const agent = document.getElementById('agent');
const squad = document.getElementById('squad');
const kind = document.getElementById('kind');
const definition = document.getElementById('definition');
squad.disabled = true;
kind.disabled = true;
agent.disabled = true;
const agentInfo = document.getElementById('agent-info');
const assistance = document.getElementById('assistance');
let draft = null;
let running = '';
let timer = null;
let agentLoad = 0;
let descriptionLoad = 0;
let currentInfo = null;
let suggested = null;

function message(text, isError = false) {
  status.textContent = text;
  status.className = `diag-full diag-status ${isError ? 'text-danger' : ''}`;
}

function option(select, value, label) {
  const item = document.createElement('option');
  item.value = value;
  item.textContent = label;
  select.append(item);
}

async function request(path, method = 'GET', body) {
  const response = await fetch(`/api/agent-diagnostics${path}`, {
    method, headers: body === undefined ? {} : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data = await response.json();
  if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail));
  return data;
}

function readSelection() {
  if (!agent.value) throw new Error('Select an agent first.');
  const selectedDraft = definition.value === 'draft';
  if (selectedDraft && (!draft || draft.agent_id !== agent.value || draft.kind !== kind.value || draft.squad_id !== squad.value)) {
    throw new Error('No matching draft snapshot. Open diagnostics from that agent in Squad Developer.');
  }
  return { kind: kind.value, agent_id: agent.value, squad_id: squad.value, definition_source: definition.value,
           draft: selectedDraft ? draft.definition : null, model: field('model').value };
}

function textBlock(parent, title, value) {
  const section = document.createElement('section');
  const heading = document.createElement('strong');
  heading.textContent = title;
  const body = document.createElement('pre');
  body.textContent = typeof value === 'string' ? value : JSON.stringify(value, null, 2);
  section.append(heading, body);
  parent.append(section);
}

async function loadDescription() {
  const load = ++descriptionLoad;
  suggested = null;
  currentInfo = null;
  assistance.replaceChildren();
  if (!agent.value) {
    agentInfo.textContent = 'Select an agent to see its job and available tools.';
    return;
  }
  agentInfo.textContent = 'Loading agent definition…';
  try {
    const info = await request('/describe', 'POST', readSelection());
    if (load !== descriptionLoad) return;
    currentInfo = info;
    agentInfo.replaceChildren();
    const heading = document.createElement('strong');
    heading.textContent = info.name;
    const job = document.createElement('p');
    job.textContent = `Job: ${info.job || 'Not specified in the definition; review the prompt.'}`;
    const tools = document.createElement('p');
    tools.textContent = `Available tools (not calls): ${info.tools.join(', ') || 'None'}. Model: ${info.model}`;
    const detail = document.createElement('details');
    const summary = document.createElement('summary');
    summary.textContent = 'Agent prompt';
    const prompt = document.createElement('pre');
    prompt.textContent = info.prompt;
    detail.append(summary, prompt);
    agentInfo.append(heading, job, tools, detail);
  } catch (error) {
    if (load === descriptionLoad) agentInfo.textContent = `Could not load agent: ${error.message}`;
  }
}

async function loadAgents(selected = '') {
  const load = ++agentLoad;
  const selectedKind = kind.value;
  const selectedSquad = squad.value;
  agent.disabled = true;
  try {
    let agents = [];
    if (selectedKind === 'micro') {
      const data = await Api.listMicroAgents(selectedSquad);
      agents = data.micro_agents.map(item => [item.id, `${item.name} (${item.id})`]);
    } else if (selectedSquad) {
      const data = await Api.getSquadFolder(selectedSquad);
      agents = (data.squad?.members || []).map(id => [id, `${data.nodes?.[id]?.name || id} (${id})`]);
    } else {
      const data = await Api.getOrchestrationCatalog();
      agents = data.subagents.map(item => [item.id, `${item.name} (${item.id})`]);
    }
    if (load !== agentLoad) return;
    agent.replaceChildren();
    option(agent, '', 'Select an agent…');
    for (const [id, label] of agents) option(agent, id, label);
    if (selected && ![...agent.options].some(item => item.value === selected)) option(agent, selected, `${selected} (snapshot)`);
    agent.value = selected;
  } finally {
    if (load === agentLoad) agent.disabled = false;
  }
}

async function loadCases() {
  const select = document.getElementById('cases');
  select.replaceChildren();
  option(select, '', 'Select a saved case…');
  const data = await request('/cases');
  for (const item of data.cases) option(select, item.id, `${item.name} (${item.agent_id})`);
}

async function loadRuns() {
  const select = document.getElementById('saved-runs');
  select.replaceChildren();
  option(select, '', 'Select a saved run…');
  const data = await request('/runs');
  for (const item of data.runs) option(select, item.id, `${item.name} · ${item.agent_id} (${item.status})`);
}

function readCase() {
  const selection = readSelection();
  let fixtures, evidence;
  try { fixtures = JSON.parse(field('fixtures').value); evidence = JSON.parse(field('evidence').value); }
  catch (error) { throw new Error(`Fixtures or evidence are not valid JSON: ${error.message}`); }
  if (!Array.isArray(fixtures) || !Array.isArray(evidence)) throw new Error('Fixtures and evidence must be JSON arrays.');
  return {
    ...selection, name: field('name').value, objective: field('objective').value, task: field('task').value,
    expected_output: field('expected_output').value, previous: field('work').value, work: field('work').value,
    context: field('context').value, fixtures, evidence, expected_status: field('expected_status').value,
    output_contains: field('output_contains').value, mode: field('mode').value,
    allow_live: false, timeout_s: Number(field('timeout_s').value), repeats: Number(field('repeats').value),
  };
}

function renderRun(job) {
  results.replaceChildren();
  const title = document.createElement('p');
  const counts = {};
  for (const run of job.runs) counts[run.status] = (counts[run.status] || 0) + 1;
  title.textContent = `Run ${job.id}: ${job.status} · ${job.runs.length} completed · ${
    Object.entries(counts).map(([name, count]) => `${name}: ${count}`).join(', ')}`;
  results.append(title);
  for (const [index, run] of job.runs.entries()) {
    const detail = document.createElement('details');
    detail.open = index === 0;
    const summary = document.createElement('summary');
    summary.textContent = `Attempt ${index + 1}: ${run.status} · ${run.expectation.status} · ${run.seconds}s`;
    detail.append(summary);
    const metrics = document.createElement('p');
    const calls = run.tool_events?.length ? run.tool_events : (run.calls || []);
    metrics.textContent = `Model requests: ${(run.requests || []).length} · Tool calls: ${calls.length} · ` +
      `Check corrections: ${run.stats?.failures?.check_not_accepted || 0}`;
    detail.append(metrics);
    if (run.error) textBlock(detail, 'Error', run.error);
    if (run.last_required_check && !run.last_required_check.accepted) {
      textBlock(detail, 'Required check refused the result', run.last_required_check.tool);
    }
    if (run.expectation.problems?.length) textBlock(detail, 'Expectation problems', run.expectation.problems);
    if (run.failure_details?.length) {
      textBlock(detail, 'Recorded runtime problems', run.failure_details.map(item =>
        `${item.kind}${item.tool ? ` (${item.tool})` : ''}: ${item.message}`).join('\n'));
    } else if (Object.keys(run.stats?.failures || {}).length) {
      textBlock(detail, 'Recorded runtime problems', run.stats.failures);
    }
    const microProblems = (run.items || []).filter(item => item.reason || item.problems?.length);
    if (microProblems.length) textBlock(detail, 'Micro-agent checks', microProblems);
    const input = run.input && typeof run.input === 'object'
      ? `Task:\n${run.input.task || '(None)'}\n\nWork:\n${run.input.work || '(None)'}` : run.input;
    textBlock(detail, 'Input received', input ?? 'The run stopped before the agent input was prepared.');
    textBlock(detail, run.status === 'timeout' || run.status === 'cancelled' ? 'Partial output' : 'Output returned',
      run.output || '(No output)');
    const source = job.case?.mode === 'live' ? 'Live calls' : 'Simulated calls or checks on supplied evidence';
    const tools = document.createElement('section');
    const toolsHeading = document.createElement('strong');
    toolsHeading.textContent = `Tools used — ${source}`;
    tools.append(toolsHeading);
    if (!calls.length) {
      const empty = document.createElement('p');
      empty.textContent = 'No tool calls recorded.';
      tools.append(empty);
    }
    for (const call of calls) {
      const entry = document.createElement('details');
      entry.open = true;
      const label = document.createElement('summary');
      label.textContent = `${call.tool || 'Unknown tool'} · ${call.status || (call.error ? 'error' : 'completed')}` +
        ` · ${call.source || (job.case?.mode === 'live' ? 'live' : 'fixture')}`;
      entry.append(label);
      textBlock(entry, 'Arguments', call.args ?? {});
      textBlock(entry, call.error ? 'Error' : 'Result', call.error || call.result || '(Empty result)');
      if (call.result_truncated) {
        const note = document.createElement('p');
        note.textContent = 'Tool event result was truncated; see the full trace for available details.';
        entry.append(note);
      }
      tools.append(entry);
    }
    detail.append(tools);
    if (job.case?.mode !== 'live') {
      const notice = document.createElement('p');
      notice.textContent = 'Fixture results, including check results, are simulated; they do not prove real evidence was verified.';
      detail.append(notice);
    }
    const raw = document.createElement('details');
    const rawSummary = document.createElement('summary');
    rawSummary.textContent = 'Full trace and model requests';
    const pre = document.createElement('pre');
    pre.textContent = JSON.stringify(run, null, 2);
    raw.append(rawSummary, pre);
    detail.append(raw);
    results.append(detail);
  }
  if (job.error) {
    const error = document.createElement('p');
    error.className = 'text-danger';
    error.textContent = job.error;
    results.append(error);
  }
}

async function poll() {
  if (!running) return;
  try {
    const job = await request(`/runs/${encodeURIComponent(running)}`);
    renderRun(job);
    if (job.status === 'running') { timer = setTimeout(poll, 1200); return; }
    running = '';
    document.getElementById('cancel').disabled = true;
    await loadRuns();
    message(`Run ${job.status}.`);
  } catch (error) {
    message(`Could not read run: ${error.message}`, true);
    timer = setTimeout(poll, 3000);
  }
}

function showSuggestion() {
  const index = Number(document.getElementById('suggestion-choice').value);
  const item = suggested.cases[index];
  const preview = document.getElementById('suggestion-preview');
  preview.replaceChildren();
  textBlock(preview, 'Suggested task', item.task);
  textBlock(preview, 'Suggested input', item.work || '(No input)');
  textBlock(preview, 'Suggested output', item.expected_output);
  textBlock(preview, 'Suggested tools (not calls)', item.expected_tools.join(', ') || 'None');
  textBlock(preview, 'Setup to review', item.setup || 'None specified.');
}

function renderSuggestions(result, selection) {
  suggested = result.suggestions;
  assistance.replaceChildren();
  const note = document.createElement('p');
  note.textContent = `Suggestions from ${result.model} are fictional, unverified examples and may not match the agent's input contract. ` +
    'Review and edit them before use. A suggested output is guidance, not an automatic assertion.';
  assistance.append(note);
  const contracts = document.createElement('details');
  const contractSummary = document.createElement('summary');
  contractSummary.textContent = 'Review or correct inferred contracts';
  contracts.append(contractSummary);
  const contractNote = document.createElement('p');
  contractNote.textContent = 'If you change a contract, regenerate the examples before using one.';
  contracts.append(contractNote);
  const contractInputs = {};
  for (const [key, title] of [['input_contract', 'Inferred input contract'], ['output_contract', 'Inferred output contract']]) {
    const label = document.createElement('label');
    label.textContent = title;
    const input = document.createElement('textarea');
    input.className = 'form-input';
    input.rows = 3;
    input.value = result.contract[key];
    label.append(input);
    contracts.append(label);
    contractInputs[key] = input;
  }
  textBlock(contracts, 'Tentative one-job review', result.contract.one_job_review);
  const regenerate = document.createElement('button');
  regenerate.type = 'button';
  regenerate.className = 'btn';
  regenerate.textContent = 'Regenerate using these contracts';
  regenerate.addEventListener('click', async () => {
    const fingerprint = JSON.stringify(selection);
    try {
      regenerate.disabled = true;
      const contract = { ...result.contract, input_contract: contractInputs.input_contract.value,
                         output_contract: contractInputs.output_contract.value };
      message('Regenerating examples from the reviewed contracts…');
      const revised = await request('/suggestions/refine', 'POST', { selection, contract });
      if (JSON.stringify(readSelection()) !== fingerprint) return;
      renderSuggestions(revised, selection);
      message('Suggestions regenerated. Review them before use.');
    } catch (error) {
      message(`Could not regenerate suggestions: ${error.message}`, true);
    } finally { regenerate.disabled = false; }
  });
  contracts.append(regenerate);
  assistance.append(contracts);
  if (result.warnings.length) textBlock(assistance, 'Review warning', result.warnings);
  const label = document.createElement('label');
  label.textContent = 'Choose a suggested scenario';
  const select = document.createElement('select');
  select.id = 'suggestion-choice';
  select.className = 'form-select';
  const labels = { normal: 'Normal input', missing_input: 'Missing input', tool_error: 'Tool problem',
                   misleading_evidence: 'Misleading evidence' };
  suggested.cases.forEach((item, index) => option(select, String(index), labels[item.scenario]));
  select.addEventListener('change', showSuggestion);
  label.append(select);
  const preview = document.createElement('div');
  preview.id = 'suggestion-preview';
  const apply = document.createElement('button');
  apply.type = 'button';
  apply.className = 'btn';
  apply.textContent = 'Use this suggestion';
  for (const input of Object.values(contractInputs)) {
    input.addEventListener('input', () => {
      apply.disabled = Object.entries(contractInputs).some(([name, value]) => value.value !== result.contract[name]);
    });
  }
  apply.addEventListener('click', () => {
    if ((field('task').value || field('work').value || field('expected_output').value ||
         field('expected_status').value || field('output_contains').value) &&
        !confirm('Replace the task, input and output guidance and clear automatic assertions? Existing fixtures will be kept.')) return;
    const item = suggested.cases[Number(select.value)];
    field('task').value = item.task;
    field('work').value = item.work;
    field('expected_output').value = item.expected_output;
    field('expected_status').value = '';
    field('output_contains').value = '';
    message('Suggestion copied. Review the input, setup and fixtures before running.');
  });
  assistance.append(label, preview, apply);
  showSuggestion();
}

document.getElementById('suggest').addEventListener('click', async event => {
  const button = event.currentTarget;
  try {
    const selection = readSelection();
    const fingerprint = JSON.stringify(selection);
    button.disabled = true;
    assistance.textContent = 'Generating suggestions with the selected model; this does not run the agent or its tools…';
    const result = await request('/suggestions', 'POST', selection);
    if (JSON.stringify(readSelection()) !== fingerprint) return;
    renderSuggestions(result, selection);
  } catch (error) {
    assistance.textContent = `Could not suggest cases: ${error.message}`;
  } finally { button.disabled = false; }
});

document.getElementById('model-check').addEventListener('click', async event => {
  const button = event.currentTarget;
  try {
    const selection = readSelection();
    const fingerprint = JSON.stringify(selection);
    const model = selection.model || currentInfo?.model;
    if (!model) throw new Error('Wait for the agent definition to load.');
    button.disabled = true;
    assistance.textContent = 'Checking a harmless in-memory tool call and result read-back…';
    const result = await request('/model-check', 'POST', { model });
    if (JSON.stringify(readSelection()) !== fingerprint) return;
    assistance.replaceChildren();
    textBlock(assistance, `Model check: ${result.status}`, result.message);
    const limitation = document.createElement('p');
    limitation.textContent = 'This tests the core tool-call path, not the selected agent, its skill commands or micro-agent JSON handling.';
    assistance.append(limitation);
    textBlock(assistance, 'Observed tool mode', result.tool_mode || 'Not determined');
    textBlock(assistance, 'Reported capabilities', result.capabilities.length ? result.capabilities : 'Not reported');
    if (result.capability_error) textBlock(assistance, 'Capability lookup problem', result.capability_error);
    textBlock(assistance, 'Tool calls', result.tool_events.length ? result.tool_events : 'No tool call recorded.');
  } catch (error) {
    assistance.textContent = `Could not check the model: ${error.message}`;
  } finally { button.disabled = false; }
});

form.addEventListener('submit', async event => {
  event.preventDefault();
  try {
    if (running) throw new Error('A diagnostic is already running.');
    const data = readCase();
    if (data.mode === 'live') {
      if (!confirm('Live tools and skill commands can access the network, modify files, or run code. Continue?')) return;
      data.allow_live = true;
    }
    const job = await request('/runs', 'POST', data);
    running = job.id;
    document.getElementById('cancel').disabled = false;
    message('Running. Cancellation takes effect between model or tool calls.');
    await poll();
  } catch (error) { message(error.message, true); }
});

document.getElementById('save').addEventListener('click', async () => {
  try {
    const data = readCase();
    await request('/cases', 'POST', data);
    await loadCases();
    message('Case saved locally.');
  } catch (error) { message(error.message, true); }
});

document.getElementById('cancel').addEventListener('click', async () => {
  try { await request(`/runs/${encodeURIComponent(running)}/cancel`, 'POST'); message('Cancellation requested.'); }
  catch (error) { message(error.message, true); }
});

document.getElementById('cases').addEventListener('change', async event => {
  if (!event.target.value) return;
  try {
    const { case: saved } = await request(`/cases/${encodeURIComponent(event.target.value)}`);
    for (const name of ['name', 'squad_id', 'kind', 'model', 'objective', 'task', 'expected_output', 'context',
                        'expected_status', 'output_contains', 'mode', 'timeout_s', 'repeats']) field(name).value = saved[name] ?? '';
    field('work').value = saved.work || saved.previous || '';
    field('fixtures').value = JSON.stringify(saved.fixtures, null, 2);
    field('evidence').value = JSON.stringify(saved.evidence, null, 2);
    draft = saved.draft ? { agent_id: saved.agent_id, kind: saved.kind, squad_id: saved.squad_id, definition: saved.draft } : null;
    definition.value = saved.definition_source;
    await loadAgents(saved.agent_id);
    await loadDescription();
    if (field('objective').value || field('context').value) document.getElementById('advanced').open = true;
    message('Saved case loaded.');
  } catch (error) { message(error.message, true); }
});

document.getElementById('saved-runs').addEventListener('change', async event => {
  if (!event.target.value) return;
  try { renderRun(await request(`/runs/${encodeURIComponent(event.target.value)}`)); }
  catch (error) { message(error.message, true); }
});

for (const select of [squad, kind]) select.addEventListener('change', async () => {
  try { await loadAgents(); await loadDescription(); }
  catch (error) { message(error.message, true); }
});
for (const select of [agent, definition, field('model')]) select.addEventListener('change', loadDescription);

async function init() {
  try {
    const [squads, models] = await Promise.all([Api.getSquads(), Api.getModels()]);
    for (const item of squads.squads || []) option(squad, item.id, item.name || item.id);
    for (const model of models.models || []) option(document.getElementById('models'), model, model);
    await Promise.all([loadCases(), loadRuns()]);
    const raw = sessionStorage.getItem('novous.agentDiagnostics.handoff');
    if (raw) {
      sessionStorage.removeItem('novous.agentDiagnostics.handoff');
      const handoff = JSON.parse(raw);
      if (handoff.squad_id && ![...squad.options].some(item => item.value === handoff.squad_id)) {
        option(squad, handoff.squad_id, handoff.squad_id);
      }
      squad.value = handoff.squad_id;
      kind.value = handoff.kind;
      draft = handoff.definition ? handoff : null;
      definition.value = draft ? 'draft' : 'saved';
      await loadAgents(handoff.agent_id);
      await loadDescription();
      // The Parts panel owns the sub-tabs and shows first; a sub-agent/micro/agent handoff fills the
      // legacy "Simulated testing" form, so switch to its tab or the user lands on the empty Parts view.
      document.querySelector('.diag-subtab[data-view="legacy"]')?.click();
      message(draft ? 'Testing the unsaved draft snapshot; the squad was not saved.' : 'Testing the saved definition.');
    } else { await loadAgents(); await loadDescription(); }
  } catch (error) { message(`Could not load diagnostics: ${error.message}`, true); }
  finally { squad.disabled = false; kind.disabled = false; agent.disabled = false; }
}

window.addEventListener('beforeunload', () => clearTimeout(timer));
init();
