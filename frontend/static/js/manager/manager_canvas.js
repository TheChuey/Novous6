/**
 * The Manager's graph on the Orchestrator Manager page: the Manager pinned on top, START and FINISH, one
 * node per squad, and the arrows of allowed moves (dashed when they go back for rework). Drag a node to
 * move it; drag from a node's ● handle onto the squad that may follow (or click the handle, then that
 * squad); select an arrow and press Delete to remove it. Connect mode does the same from the keyboard.
 * The drawing follows the Squad Developer canvas; the graph edits come from squads/pipeline_model.js.
 */
import { esc } from '../shell.js';
import {
  FINISH, START, addEdge, connectProblem, curveControl, edgeShape, executionOrder, pipelineDepths, removeEdge,
} from '../squads/pipeline_model.js';
import { layoutManager, managerCanvasSize } from './manager_model.js';

const BOX = { squad: { w: 176, h: 56 }, manager: { w: 200, h: 50 }, terminal: { w: 96, h: 38 } };

function clip(text, max) {
  const value = String(text || '');
  return value.length > max ? `${value.slice(0, max - 1)}…` : value;
}

/**
 * ``ctx``: draft() the Manager draft; squad(id) the squad from GET /api/orchestration/manager, or null when
 * it no longer exists; selection() / select(selection) the page's selection ({type: 'node', id} or
 * {type: 'edge', index}); changed() after an edit of the graph; remove(id) to take a squad out; say(text, tone).
 */
export function createManagerCanvas(svg, ctx) {
  const state = { drag: null, link: null, connectMode: false, connectFrom: null, suppressClick: false };
  // The canvas grows wider with the line of squads; the page scrolls it sideways (same scale as 900 wide).
  let size = managerCanvasSize(ctx.draft());
  function fitSize() {
    size = managerCanvasSize(ctx.draft());
    svg.setAttribute('viewBox', `0 0 ${size.width} ${size.height}`);
    svg.style.width = `${(size.width / 900) * 100}%`;
    svg.style.aspectRatio = `${size.width} / ${size.height}`;
  }

  const draft = () => ctx.draft();
  const managerId = () => draft().lead.agent_id;
  const kindOf = id => (id === START || id === FINISH ? 'terminal' : id === managerId() ? 'manager' : 'squad');
  const boxOf = id => BOX[kindOf(id)];
  const at = id => draft().layout[id] || { x: size.width / 2, y: size.height / 2 };
  const nameOf = id => (id === START || id === FINISH ? id : id === managerId() ? (draft().name || 'Manager')
    : ctx.squad(id)?.name || id);

  function border(from, to, box) {
    const dx = to.x - from.x;
    const dy = to.y - from.y;
    if (!dx && !dy) return { ...from };
    const scale = Math.min((box.w / 2) / Math.abs(dx || 1e-9), (box.h / 2) / Math.abs(dy || 1e-9));
    return { x: from.x + dx * scale, y: from.y + dy * scale };
  }

  function edgePath(from, to, shape) {
    const a = at(from);
    if (shape === 'loop') {
      const top = a.y - boxOf(from).h / 2;
      return `M${a.x - 18},${top} C${a.x - 46},${top - 58} ${a.x + 46},${top - 58} ${a.x + 18},${top}`;
    }
    const b = at(to);
    const control = curveControl(a, b, shape);
    const start = border(a, control || b, boxOf(from));
    const end = border(b, control || a, boxOf(to));
    return control ? `M${start.x},${start.y} Q${control.x},${control.y} ${end.x},${end.y}`
      : `M${start.x},${start.y} L${end.x},${end.y}`;
  }

  function nodeSvg(id, title, subtitle, kind, { step = 0, port = false, missing = false } = {}) {
    const box = BOX[kind];
    const c = at(id);
    const selection = ctx.selection();
    const selected = selection?.type === 'node' && selection.id === id;
    const classes = ['om-node', `om-node-${kind}`, missing ? 'is-missing' : '', selected ? 'is-selected' : '',
      state.connectFrom === id ? 'is-connecting' : ''].filter(Boolean).join(' ');
    const left = c.x - box.w / 2;
    const top = c.y - box.h / 2;
    return `<g class="${classes}" data-node="${esc(id)}" tabindex="0" role="button"
        aria-label="${step ? `Step ${step}: ` : ''}${esc(title)}${subtitle ? `, ${esc(subtitle)}` : ''}">
      <rect x="${left}" y="${top}" width="${box.w}" height="${box.h}" rx="${kind === 'terminal' ? 18 : 9}"></rect>
      <text x="${c.x}" y="${subtitle ? c.y - 3 : c.y + 4}" text-anchor="middle" class="om-node-title">${esc(clip(title, 24))}</text>
      ${subtitle ? `<text x="${c.x}" y="${c.y + 14}" text-anchor="middle" class="om-node-sub">${esc(clip(subtitle, 30))}</text>` : ''}
      ${step ? `<g class="om-step" aria-hidden="true"><circle cx="${left + 3}" cy="${top + 3}" r="10"></circle>
        <text x="${left + 3}" y="${top + 7}" text-anchor="middle">${step}</text></g>` : ''}
      ${port ? `<circle class="om-port" data-port="${esc(id)}" cx="${left + box.w}" cy="${c.y}" r="7"><title>Drag to the squad that may follow</title></circle>` : ''}
    </g>`;
  }

  function removeHandleSvg(id) {
    const box = boxOf(id);
    const c = at(id);
    const x = c.x + box.w / 2 - 2;
    const y = c.y - box.h / 2 + 2;
    return `<g class="om-node-remove" data-remove-node="${esc(id)}" aria-hidden="true">
      <title>Remove ${esc(nameOf(id))} from the graph</title>
      <circle cx="${x}" cy="${y}" r="10"></circle>
      <path d="M${x - 4},${y - 4} L${x + 4},${y + 4} M${x + 4},${y - 4} L${x - 4},${y + 4}"></path>
    </g>`;
  }

  function squadSubtitle(id) {
    const squad = ctx.squad(id);
    if (!squad) return 'no longer exists — remove it';
    if (!squad.runnable) return 'cannot run — see the inspector';
    const members = squad.members?.length || 0;
    return `Lead: ${squad.lead_name || squad.lead || '?'} · ${members} member${members === 1 ? '' : 's'}`;
  }

  function render() {
    const current = draft();
    layoutManager(current);
    fitSize();
    const depth = pipelineDepths(current.edges);
    const steps = new Map(executionOrder(current).order.map((id, index) => [id, index + 1]));
    const selection = ctx.selection();
    const managerAt = at(managerId());
    const edges = current.edges.map((edge, index) => {
      const [from, to] = edge;
      const shape = edgeShape(current, edge, depth);
      const selected = selection?.type === 'edge' && selection.index === index;
      const classes = ['om-edge', shape === 'rework' || shape === 'loop' ? 'is-rework' : '', selected ? 'is-selected' : '']
        .filter(Boolean).join(' ');
      const d = edgePath(from, to, shape);
      return `<path class="om-edge-hit" d="${d}" data-edge="${index}"><title>${esc(nameOf(from))} → ${esc(nameOf(to))}</title></path>
        <path class="${classes}" d="${d}" marker-end="url(#om-arrow${selected ? '-selected' : ''})"></path>`;
    }).join('');
    const selectedSquad = selection?.type === 'node' && current.members.some(m => m.agent_id === selection.id)
      ? selection.id : null;
    svg.innerHTML = `
      <defs>
        <marker id="om-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
          <path d="M0,0 L10,5 L0,10 z" class="om-arrow-head"></path></marker>
        <marker id="om-arrow-selected" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
          <path d="M0,0 L10,5 L0,10 z" class="om-arrow-head is-selected"></path></marker>
      </defs>
      <path class="om-manager-span" d="M40,${managerAt.y + BOX.manager.h / 2 + 14} H${size.width - 40}"></path>
      <text x="${size.width - 44}" y="${managerAt.y + BOX.manager.h / 2 + 30}" text-anchor="end" class="om-manager-note">The Manager picks each next squad along these arrows</text>
      ${edges}
      ${nodeSvg(START, 'START', '', 'terminal', { port: true })}
      ${nodeSvg(FINISH, 'FINISH', '', 'terminal')}
      ${current.members.map(({ agent_id: id }) => nodeSvg(id, nameOf(id), squadSubtitle(id), 'squad',
        { step: steps.get(id) || 0, port: true, missing: !ctx.squad(id)?.runnable })).join('')}
      ${nodeSvg(managerId(), current.name || 'Manager', 'Manager · controls the Leads', 'manager')}
      ${selectedSquad ? removeHandleSvg(selectedSquad) : ''}
      ${current.members.length ? '' : `<text x="${size.width / 2}" y="${size.height - 60}" text-anchor="middle" class="om-empty">Add squads from the list on the left.</text>`}
      <path class="om-link-preview" data-role="link-preview" d=""></path>`;
  }

  function toSvgPoint(event) {
    const point = svg.createSVGPoint();
    point.x = event.clientX;
    point.y = event.clientY;
    return point.matrixTransform(svg.getScreenCTM().inverse());
  }

  function connect(from, to) {
    const problem = addEdge(draft(), from, to);
    ctx.say(problem || `Connected ${nameOf(from)} → ${nameOf(to)}.`, problem ? 'warning' : '');
    if (!problem) ctx.changed();
  }

  function activate(id) {
    if (state.connectMode || state.connectFrom) {
      if (!state.connectFrom) {
        if (id === FINISH || id === managerId()) { ctx.say('Start an arrow at START or a squad.', 'warning'); return; }
        state.connectFrom = id;
        ctx.say(`Now click the squad that may follow ${nameOf(id)}. Esc cancels.`);
      } else {
        const from = state.connectFrom;
        state.connectFrom = null;
        connect(from, id);
      }
      render();
      return;
    }
    ctx.select({ type: 'node', id });
  }

  function moveLink(event) {
    const link = state.link;
    const point = toSvgPoint(event);
    if (!link.moved && Math.hypot(point.x - link.origin.x, point.y - link.origin.y) < 4) return;
    link.moved = true;
    const hit = document.elementFromPoint(event.clientX, event.clientY)?.closest?.('[data-node]');
    const target = hit && svg.contains(hit) && hit.dataset.node !== link.from ? hit.dataset.node : null;
    const problem = target ? connectProblem(draft(), link.from, target) : '';
    svg.querySelectorAll('.is-link-target, .is-link-refused').forEach(node => node.classList.remove('is-link-target', 'is-link-refused'));
    if (target) hit.classList.add(problem ? 'is-link-refused' : 'is-link-target');
    if (target !== link.target) {
      ctx.say(target ? (problem || `Release to connect ${nameOf(link.from)} → ${nameOf(target)}.`) : '', problem ? 'warning' : '');
    }
    link.target = target;
    const end = target && !problem ? border(at(target), link.start, boxOf(target)) : point;
    svg.querySelector('[data-role="link-preview"]')?.setAttribute('d', `M${link.start.x},${link.start.y} L${end.x},${end.y}`);
  }

  function finishLink() {
    const link = state.link;
    state.link = null;
    if (!link.moved) {
      state.connectFrom = link.from;
      svg.focus({ preventScroll: true });
      ctx.say(`Now click the squad that may follow ${nameOf(link.from)}. Esc cancels.`);
    } else if (link.target) {
      connect(link.from, link.target);
    } else {
      ctx.say('');
    }
    render();
  }

  function deleteSelected() {
    const selection = ctx.selection();
    if (selection?.type === 'edge' && draft().edges[selection.index]) {
      const [from, to] = draft().edges[selection.index];
      removeEdge(draft(), selection.index);
      ctx.select(null);
      ctx.say(`Removed the arrow ${nameOf(from)} → ${nameOf(to)}.`);
      ctx.changed();
    } else if (selection?.type === 'node' && draft().members.some(member => member.agent_id === selection.id)) {
      ctx.remove(selection.id);
    }
  }

  svg.addEventListener('pointerdown', event => {
    state.suppressClick = false;
    if (event.button !== 0 || event.target.closest('[data-remove-node]')) return;
    const port = event.target.closest('[data-port]');
    if (port) {
      event.preventDefault();
      state.link = {
        from: port.dataset.port, origin: toSvgPoint(event), moved: false, target: null,
        start: { x: Number(port.getAttribute('cx')), y: Number(port.getAttribute('cy')) },
      };
      svg.setPointerCapture(event.pointerId);
      return;
    }
    const node = event.target.closest('[data-node]');
    if (!node) return;
    event.preventDefault();
    state.drag = { id: node.dataset.node, start: toSvgPoint(event), origin: { ...at(node.dataset.node) }, moved: false };
    svg.setPointerCapture(event.pointerId);
  });
  svg.addEventListener('pointermove', event => {
    if (state.link) { moveLink(event); return; }
    const drag = state.drag;
    if (!drag) return;
    const point = toSvgPoint(event);
    const dx = point.x - drag.start.x;
    const dy = point.y - drag.start.y;
    if (!drag.moved && Math.hypot(dx, dy) < 4) return;
    drag.moved = true;
    const box = boxOf(drag.id);
    draft().layout[drag.id] = {
      x: Math.max(box.w / 2, Math.min(size.width - box.w / 2, drag.origin.x + dx)),
      y: Math.max(box.h / 2, Math.min(size.height - box.h / 2, drag.origin.y + dy)),
    };
    render();
  });
  svg.addEventListener('pointerup', event => {
    if (svg.hasPointerCapture(event.pointerId)) svg.releasePointerCapture(event.pointerId);
    if (state.link) {
      state.suppressClick = true;
      finishLink();
      return;
    }
    const drag = state.drag;
    if (!drag) return;
    state.drag = null;
    state.suppressClick = true;
    if (!drag.moved) { activate(drag.id); return; }
    ctx.changed();
  });
  svg.addEventListener('pointercancel', () => {
    state.drag = null;
    state.link = null;
    render();
  });
  svg.addEventListener('click', event => {
    if (state.suppressClick) { state.suppressClick = false; return; }
    const remove = event.target.closest('[data-remove-node]');
    if (remove) { ctx.remove(remove.dataset.removeNode); return; }
    const edge = event.target.closest('[data-edge]');
    if (edge) ctx.select({ type: 'edge', index: Number(edge.dataset.edge) });
    else if (!event.target.closest('[data-node]')) {
      state.connectFrom = null;
      ctx.select(null);
    }
  });
  svg.addEventListener('keydown', event => {
    const node = event.target.closest?.('[data-node]');
    if (node && (event.key === 'Enter' || event.key === ' ')) {
      event.preventDefault();
      activate(node.dataset.node);
    } else if (event.key === 'Escape') {
      state.connectFrom = null;
      ctx.say('');
      render();
    } else if (event.key === 'Delete' || event.key === 'Backspace') {
      event.preventDefault();
      deleteSelected();
    }
  });

  return {
    render,
    /** Connect mode: click (or Enter on) the source, then the target. Returns whether it is now on. */
    toggleConnect() {
      state.connectMode = !state.connectMode;
      state.connectFrom = null;
      ctx.say(state.connectMode ? 'Connect: click START or a squad, then the squad that may follow it.' : '');
      render();
      return state.connectMode;
    },
    deleteSelected,
  };
}
