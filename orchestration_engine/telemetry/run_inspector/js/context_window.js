/**
 * Run Inspector: the Context Window tab. For one model call, what Novous prepared (the scratchpad's context
 * entry: named prompt sections with estimated token counts) next to what was really sent (the archived request:
 * the exact messages, options and tool list).
 */
import { gaugeSegments } from '/static/js/squad_context_model.js';
import { MISSING, RECORDED, requestMessages, stepsOfAgent } from './model.js';
import { button, el, facts, fmt, heading, note, pre, provenance, table } from './dom.js';

export function renderContextWindow(target, ctx) {
  target.replaceChildren();
  const step = ctx.steps.find(item => item.id === ctx.selection.step);
  if (!step) {
    const choices = stepsOfAgent(ctx.steps, ctx.selection.agent).filter(item => item.call?.context || item.requests.length);
    target.append(heading(2, 'Context window'), note(choices.length
      ? 'Pick a model call: each Lead cycle, member task and the final answer had its own context window.'
      : 'This run recorded no model-call contexts (only Lead squad runs record them).'));
    const list = el('div', 'ri-button-list');
    choices.forEach(item => list.append(button(item.label, () => ctx.select({ agent: item.agent, step: item.id }))));
    target.append(list);
    return;
  }
  if (step.kind === 'squad') {
    target.append(heading(2, step.label), note('A Manager task is a whole squad run: its model calls are in that run.'),
      step.childRun ? button(`Inspect ${step.childRun}`, () => ctx.openRun(step.childRun)) : '');
    return;
  }
  if (step.kind === 'step') {
    target.append(heading(2, step.label), note(step.note));
    return;
  }
  const helper = ctx.selection.agent && ctx.selection.agent !== step.agent && step.helpers.includes(ctx.selection.agent);
  target.append(heading(2, `${step.label} · context window`));
  if (helper) {
    target.append(note(`${ctx.selection.agent} worked inside this step. Its own model calls are ${MISSING}: `
      + 'the archive keeps member, Lead and final-answer calls only. Shown below: the step\'s main call.', 'ri-note ri-warn'));
  }
  const columns = el('div', 'ri-columns');
  columns.append(prepared(step), submitted(step, ctx));
  target.append(columns, usageTable(step));
}

function prepared(step) {
  const box = el('section', 'ri-card ri-col');
  const context = step.call?.context;
  box.append(heading(3, 'Framework-prepared', provenance(context ? RECORDED : MISSING,
    'Recorded by Novous before the call. The sections are how Novous assembled the prompt; token counts are estimates.')));
  if (!context) {
    box.append(note('No context entry was recorded for this call.'));
    return box;
  }
  box.append(facts([['Model', context.model], ['Window', `${fmt(context.num_ctx)} tokens`],
    ['Estimated', `${fmt(context.estimated_tokens)} tokens (${context.percent ?? 0}% with the reply reserve)`],
    ['Measured', step.call.measured ? `${fmt(step.call.measured)} prompt tokens (the model's count)` : '']]));
  box.append(gauge(context));
  const system = el('details', 'ri-details');
  system.append(el('summary', '', `System prompt · ${fmt(context.segments?.system)} tokens`), pre(context.system_prompt || '(not recorded)'));
  box.append(system);
  for (const section of context.sections || []) {
    const item = el('details', `ri-details${section.changed ? ' is-changed' : ''}`);
    item.open = step.kind !== 'lead' || Boolean(section.changed);
    item.append(el('summary', '', `${String(section.name || '').replace(/:$/, '')} · ${fmt(section.tokens)} tokens`
      + `${'changed' in section ? (section.changed ? ' · changed' : ' · unchanged') : ''}`), pre(section.text));
    box.append(item);
  }
  if (context.truncated) box.append(note('Long sections were shortened to fit the scratchpad.', 'ri-note ri-warn'));
  return box;
}

function gauge(context) {
  const wrap = el('div', 'ri-gauge');
  const bar = el('div', 'ri-gauge-bar');
  bar.setAttribute('role', 'img');
  bar.setAttribute('aria-label', `Context window about ${context.percent ?? 0}% used, including the reply reserve`);
  const keys = el('p', 'ri-gauge-keys');
  for (const segment of gaugeSegments(context)) {
    const label = segment.name.replace('_', ' ');
    const part = el('span', `ri-seg ri-seg-${segment.name}`);
    part.style.width = `${segment.percent}%`;
    part.title = `${label}: ${fmt(segment.tokens)} tokens`;
    bar.append(part);
    const key = el('span', 'ri-gauge-key');
    key.append(el('span', `ri-swatch ri-seg-${segment.name}`), ` ${label} ${fmt(segment.tokens)}`);
    keys.append(key);
  }
  wrap.append(bar, keys);
  return wrap;
}

function submitted(step, ctx) {
  const box = el('section', 'ri-card ri-col');
  box.append(heading(3, 'Exact submitted', provenance(step.requests.length ? RECORDED : MISSING,
    'The request as it went to the model: every message, the options and the tools, rebuilt from the run archive.')));
  if (!step.requests.length) {
    box.append(note(ctx.data.requests.length ? 'No archived request matches this call.'
      : 'Exact requests were not recorded for this run (the archive starts with Novous5-v1).'));
    return box;
  }
  const picker = el('div', 'ri-button-list');
  const body = el('div', 'ri-stack');
  const show = async rid => {
    picker.querySelectorAll('button').forEach(node => node.classList.toggle('is-selected', node.dataset.request === rid));
    body.replaceChildren(note('Loading…'));
    try {
      body.replaceChildren(requestView(await ctx.api.request(rid)));
    } catch (error) {
      body.replaceChildren(note(`Could not load ${rid}: ${error.message}`, 'ri-note ri-bad'));
    }
  };
  for (const item of step.requests) {
    picker.append(button(`${item.request_id} · round ${item.round}`, () => show(item.request_id), {
      data: { request: item.request_id }, title: `${item.message_count} messages · ${item.recorded_at}`,
    }));
  }
  box.append(note('One request per model round; later rounds repeat the earlier messages and add the replies and tool results.'),
    picker, body);
  show(step.requests.at(-1).request_id);
  return box;
}

function requestView(request) {
  const box = el('div', 'ri-stack');
  const messages = requestMessages(request);
  const tools = (request.tools || []).map(tool => tool?.function?.name || tool?.name || '').filter(Boolean);
  box.append(facts([['Request', `${request.request_id} · ${request.agent}${request.task_id ? ` · ${request.task_id}` : ''}`],
    ['Model', request.model], ['Options', request.options ? JSON.stringify(request.options) : ''],
    ['Format', request.format ? 'JSON schema (structured reply)' : ''],
    ['Tools offered', tools.length ? `${tools.length}: ${tools.join(', ')}` : 'none'],
    ['Messages', `${messages.length} · ${fmt(messages.reduce((sum, item) => sum + item.chars, 0))} characters`],
    ['Rebuilt from', (request.chain || []).join(' → ')]]));
  messages.forEach((message, index) => {
    const item = el('details', `ri-details ri-msg ri-msg-${message.role}`);
    item.open = index === 0 || index === messages.length - 1;
    item.append(el('summary', '', `${index + 1}. ${message.role} · ${fmt(message.chars)} chars`
      + `${message.toolCalls.length ? ` · ${message.toolCalls.length} tool call${message.toolCalls.length === 1 ? '' : 's'}` : ''}`));
    if (message.content) item.append(pre(message.content));
    for (const call of message.toolCalls) item.append(pre(`${call.name}(${JSON.stringify(call.args, null, 1)})`, 'ri-pre ri-pre-tool'));
    box.append(item);
  });
  if (request.format) {
    const format = el('details', 'ri-details');
    format.append(el('summary', '', 'Reply format (JSON schema)'), pre(JSON.stringify(request.format, null, 2)));
    box.append(format);
  }
  return box;
}

function usageTable(step) {
  const box = el('section', 'ri-card');
  box.append(heading(3, 'Prompt tokens per round', provenance(step.usage.length ? RECORDED : MISSING)));
  if (!step.usage.length) {
    box.append(note('No CONTEXT_USAGE events were archived for this call.'));
    return box;
  }
  box.append(table(['Round', 'Tokens', 'Window', 'Used', 'Request'], step.usage.map(item => [
    String(item.round ?? ''), fmt(item.estimated_tokens), fmt(item.num_ctx), `${item.percent ?? 0}%`, item.request_id || '',
  ])), note('The model\'s own prompt count when it reported one, otherwise Novous\'s estimate; the event does not say which.'));
  return box;
}
