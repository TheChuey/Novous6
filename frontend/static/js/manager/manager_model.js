/**
 * The Manager's draft (orchestration/MANAGER_ORCHESTRATION.md): its agent and its graph of squads,
 * START -> squad -> ... -> FINISH. The draft has the shape squads/pipeline_model.js works on, with the
 * Manager in the lead slot and squads as members, so its graph helpers (edges, order, layout) apply as
 * they are. These pure functions load a draft from GET /api/orchestration/manager, edit it, check it the
 * way the server will, and build the PUT body. No DOM, so they can be tested with node.
 */
import {
  CANVAS, FINISH, LIMIT_RANGES, NODE_RANGES, START, applyOrder, executionOrder, takeOut,
} from '../squads/pipeline_model.js';

export const MANAGER_ID = 'orchestrator-manager';
/** The run limits the inspector offers (max_invalid_retries keeps its default). */
export const MANAGER_LIMITS = {
  max_cycles: 'Max cycles', run_timeout_s: 'Run timeout (s)', lead_timeout_s: 'Decision timeout (s)',
};
const UNSAFE_LABEL = /["\\\r\n]/;
const MODEL_PATTERN = /^[A-Za-z0-9._:/-]{1,100}$/;

/** A draft from GET /api/orchestration/manager. */
export function draftFromDescribe(described) {
  const definition = described?.definition || {};
  const agent = described?.agent || {};
  const pipeline = definition.pipeline || {};
  const nodes = {};
  const members = [];
  for (const node of pipeline.nodes || []) {
    if (!node?.agent || nodes[node.agent]) continue;
    members.push({ agent_id: node.agent });
    nodes[node.agent] = Object.fromEntries(Object.keys(NODE_RANGES).filter(key => node[key] != null)
      .map(key => [key, node[key]]));
  }
  return {
    name: definition.name || agent.name || 'Manager',
    description: definition.description || agent.description || '',
    objective: definition.objective || '',
    model: agent.model || '',
    prompt: agent.prompt || '',
    lead: { agent_id: MANAGER_ID, name: definition.name || 'Manager' },
    members,
    nodes,
    edges: (pipeline.edges || []).map(([from, to]) => [from, to]),
    limits: { ...(pipeline.limits || {}) },
    layout: JSON.parse(JSON.stringify(pipeline.layout || {})),
  };
}

export function hasSquad(draft, squadId) {
  return draft.members.some(member => member.agent_id === squadId);
}

/** Add a squad to the graph as the last step of the order ('' when added, else why not). */
export function addSquad(draft, squadId) {
  if (!squadId) return 'Choose a squad.';
  if (squadId === MANAGER_ID) return 'The Manager cannot be one of its own squads.';
  if (hasSquad(draft, squadId)) return 'That squad is already in the graph.';
  draft.members.push({ agent_id: squadId });
  draft.nodes[squadId] = {};
  applyOrder(draft, [...executionOrder(draft).order, squadId]);
  delete draft.layout[FINISH];  // FINISH moves past the new last step
  return '';
}

// The Manager graph's layout. Unlike a squad's canvas (a fixed width, so its columns narrow as the
// pipeline grows), the steps keep a fixed distance and the canvas grows wider: squad boxes stay readable.
const STEP = 200;
const EDGE_X = 60;
const MID_Y = 290;
const SQUAD_BOX = { w: 176, h: 56 };

/** Each step's column along the arrows from START (START is 0; FINISH is not counted). */
function columnsOf(draft) {
  const depth = new Map([[START, 0]]);
  const queue = [START];
  while (queue.length) {
    const current = queue.shift();
    for (const [from, to] of draft.edges) {
      if (from === current && to !== FINISH && !depth.has(to)) { depth.set(to, depth.get(current) + 1); queue.push(to); }
    }
  }
  return depth;
}

/** The size of the Manager's canvas: the squad canvas's size, wider when the steps or nodes need it. */
export function managerCanvasSize(draft) {
  if (!draft) return { width: CANVAS.width, height: CANVAS.height };  // before the Manager has loaded
  const columns = Math.max(0, ...columnsOf(draft).values()) + 1;
  const furthest = Math.max(0, ...Object.values(draft.layout || {}).map(point => Number(point?.x) || 0));
  return {
    width: Math.max(CANVAS.width, 2 * EDGE_X + columns * STEP, furthest + SQUAD_BOX.w / 2 + 20),
    height: CANVAS.height,
  };
}

/**
 * Positions for the nodes without one (all of them when force): START at the left, each squad in its
 * column along the arrows, FINISH after the last column, the Manager centred on top. FINISH also moves
 * when it would sit on a squad. Squads no arrow reaches go along the bottom.
 */
export function layoutManager(draft, force = false) {
  const layout = force ? {} : { ...draft.layout };
  const depth = columnsOf(draft);
  const columns = Math.max(0, ...depth.values()) + 1;
  const place = (id, x, y) => { if (!layout[id]) layout[id] = { x, y }; };
  place(START, EDGE_X, MID_Y);
  const byColumn = new Map();
  draft.members.forEach(member => {
    const column = depth.get(member.agent_id) ?? -1;
    byColumn.set(column, [...(byColumn.get(column) || []), member.agent_id]);
  });
  let unreached = 0;
  for (const [column, ids] of byColumn) {
    ids.forEach((id, index) => {
      if (column < 0) place(id, EDGE_X + 100 + (unreached++) * STEP, CANVAS.height - 60);
      else place(id, EDGE_X + column * STEP, MID_Y + (index - (ids.length - 1) / 2) * 90);
    });
  }
  const finish = layout[FINISH];
  const covered = finish && draft.members.some(({ agent_id: id }) => layout[id]
    && Math.abs(layout[id].x - finish.x) < SQUAD_BOX.w && Math.abs(layout[id].y - finish.y) < SQUAD_BOX.h);
  if (covered) delete layout[FINISH];
  place(FINISH, EDGE_X + columns * STEP, MID_Y);
  place(draft.lead.agent_id, Math.max(CANVAS.width, 2 * EDGE_X + columns * STEP) / 2, 60);  // centred above
  draft.layout = layout;
  return draft;
}

/** Take a squad out of the graph: the steps before it now lead to the steps after it. */
export function removeSquad(draft, squadId) {
  if (!hasSquad(draft, squadId)) return;
  takeOut(draft, squadId);
  draft.members = draft.members.filter(member => member.agent_id !== squadId);
  delete draft.nodes[squadId];
  delete draft.layout[squadId];
}

/** Set a squad node's max_calls or timeout_s; an empty value goes back to the default. */
export function setNodeSetting(draft, squadId, key, value) {
  const node = draft.nodes[squadId] || (draft.nodes[squadId] = {});
  if (value === '' || value === null || value === undefined) delete node[key];
  else node[key] = Number(value);
}

/** Set a run limit; an empty value goes back to the default. */
export function setLimit(draft, key, value) {
  if (value === '' || value === null || value === undefined) delete draft.limits[key];
  else draft.limits[key] = Number(value);
}

function reachable(edges) {
  const seen = new Set();
  const todo = [START];
  while (todo.length) {
    const current = todo.pop();
    for (const [from, to] of edges) {
      if (from === current && !seen.has(to)) { seen.add(to); todo.push(to); }
    }
  }
  return seen;
}

/**
 * What the server would refuse, as messages for the page. ``squads`` maps squad id to the squad from
 * GET /api/orchestration/manager (its ``runnable`` and ``problem``).
 */
export function checkManager(draft, squads = {}) {
  const errors = [];
  if (!String(draft.name || '').trim()) errors.push('The Manager needs a name.');
  for (const label of ['name', 'description']) {
    if (UNSAFE_LABEL.test(draft[label] || '')) {
      errors.push(`The Manager's ${label} cannot contain double quotes, backslashes or line breaks.`);
    }
  }
  if (draft.model && !MODEL_PATTERN.test(draft.model)) errors.push(`'${draft.model}' is not a valid model name.`);
  if (!String(draft.prompt || '').trim()) errors.push('The Manager needs a prompt: use Load template, then edit it.');
  if (!draft.members.length) {
    errors.push("Add at least one squad to the Manager's graph.");
    return errors;
  }
  for (const { agent_id: id } of draft.members) {
    const squad = squads[id];
    if (!squad) errors.push(`The squad '${id}' no longer exists; remove it from the graph.`);
    else if (!squad.runnable) errors.push(`The squad '${id}' cannot run: ${squad.problem}`);
  }
  if (!draft.edges.some(([from]) => from === START)) errors.push('START needs at least one outgoing edge.');
  const seen = reachable(draft.edges);
  const unreachable = draft.members.map(member => member.agent_id).filter(id => !seen.has(id));
  if (unreachable.length) errors.push(`Not reachable from START: ${unreachable.join(', ')}.`);
  if (!seen.has(FINISH)) errors.push('FINISH is not reachable from START.');
  for (const [key, value] of Object.entries(draft.limits || {})) {
    const [low, high] = LIMIT_RANGES[key] || [];
    if (low === undefined || !Number.isInteger(value) || value < low || value > high) {
      errors.push(`Limit ${key} must be a whole number from ${low} to ${high}.`);
    }
  }
  for (const [id, node] of Object.entries(draft.nodes || {})) {
    for (const [key, [low, high]] of Object.entries(NODE_RANGES)) {
      const value = node[key];
      if (value !== undefined && (!Number.isInteger(value) || value < low || value > high)) {
        errors.push(`Node '${id}': ${key} must be a whole number from ${low} to ${high}.`);
      }
    }
  }
  // Novus7: a squad's output contract must satisfy the next squad's input contract on each edge
  // (only when both squads have part-derived contracts). Mirrors the server's check.
  for (const [from, to] of draft.edges) {
    const producer = squads[from];
    const consumer = squads[to];
    if (!producer || !consumer) continue;
    const out = producer.output_contract || '';
    const inK = consumer.input_contract || '';
    if (out && inK && out !== inK && inK !== 'any') {
      errors.push(`Contract mismatch on ${from} -> ${to}: ${from} produces '${out}', but ${to} needs '${inK}'. `
        + 'Reorder the graph or insert a squad that converts between them.');
    }
  }
  return errors;
}

/** The body for PUT /api/orchestration/manager. */
export function savePayload(draft) {
  return {
    name: String(draft.name || '').trim(),
    description: String(draft.description || '').trim(),
    objective: String(draft.objective || '').trim(),
    model: String(draft.model || '').trim(),
    prompt: String(draft.prompt || ''),
    pipeline: {
      nodes: draft.members.map(({ agent_id: id }) => ({ agent: id, ...(draft.nodes[id] || {}) })),
      edges: draft.edges.map(([from, to]) => [from, to]),
      limits: { ...draft.limits },
      layout: JSON.parse(JSON.stringify(draft.layout || {})),
    },
  };
}

/** Whether two drafts would save the same thing (the page's Unsaved marker). */
export function sameDraft(a, b) {
  return JSON.stringify(savePayload(a)) === JSON.stringify(savePayload(b));
}

/** The Manager's [SQUADS] text: one line per squad in the graph, by name, with what it does and its Lead. */
export function squadListText(draft, squads = {}) {
  if (!draft.members.length) return '(No squads yet.)';
  return draft.members.map(({ agent_id: id }) => {
    const squad = squads[id] || {};
    const what = String(squad.objective || squad.description || '').trim().replace(/\.$/, '');
    const lead = squad.lead_name ? ` Lead: ${squad.lead_name}.` : '';
    return `- **${squad.name || id}** (\`${id}\`)${what ? `: ${what}.` : '.'}${lead}`;
  }).join('\n');
}

/** Keep the prompt's squad list current: fill [SQUADS], or rewrite its "## Squads" section. */
export function refreshSquadList(prompt, draft, squads = {}) {
  const text = String(prompt || '');
  const list = squadListText(draft, squads);
  if (text.includes('[SQUADS]')) return text.split('[SQUADS]').join(list);
  const match = /(^|\n)## Squads[^\n]*\n([\s\S]*?)(?=\n## |$)/.exec(text);
  if (!match) return text;
  const start = match.index + match[1].length;
  const heading = text.slice(start).split('\n', 1)[0];
  return `${text.slice(0, start)}${heading}\n${list}\n${text.slice(match.index + match[0].length)}`;
}

/** The template with the Manager's own values (GET /api/orchestration/manager/template). */
export function fillTemplate(template, draft, squads = {}) {
  const values = {
    'MANAGER NAME': draft.name || 'Manager',
    'MANAGER OBJECTIVE': String(draft.objective || '').trim() || '[MANAGER OBJECTIVE]',
    SQUADS: squadListText(draft, squads),
  };
  return String(template || '').replace(/\[([A-Z][A-Z0-9 _-]{0,63})\]/g, (match, name) => values[name] ?? match);
}
