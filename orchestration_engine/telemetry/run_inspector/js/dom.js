/** Run Inspector: the small DOM helpers every view uses. */
import { appendMarkdown } from '/static/js/markdown.js';

export const fmt = value => Number(value || 0).toLocaleString();

export function el(tag, className = '', text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined && text !== null && text !== '') node.textContent = String(text);
  return node;
}

/** Where a value came from: recorded, reconstructed, or not recorded (model.js). */
export function provenance(label, title = '') {
  const tag = el('span', `ri-prov ri-prov-${label.replace(/\s+/g, '-')}`, label);
  if (title) tag.title = title;
  return tag;
}

export function statusChip(status) {
  const text = String(status || 'unknown').replace(/_/g, ' ');
  const tone = /done|success|completed|ok/i.test(text) ? 'ok'
    : /fail|error|rejected|blocked|timed/i.test(text) ? 'bad'
    : /running|started|live/i.test(text) ? 'live' : /cancel|interrupted|incomplete/i.test(text) ? 'warn' : '';
  return el('span', `ri-chip${tone ? ` ri-chip-${tone}` : ''}`, text);
}

export function note(text, className = 'ri-note') {
  return el('p', className, text);
}

export function markdownBlock(text) {
  const body = el('div', 'ri-md');
  appendMarkdown(body, text);
  return body;
}

/** A heading row: title, then any provenance tags or chips. */
export function heading(level, text, ...tags) {
  const row = el(`h${level}`, 'ri-heading', text);
  for (const tag of tags.filter(Boolean)) row.append(' ', tag);
  return row;
}

/** A definition list of [label, value] pairs; empty values are left out, nodes are kept as they are. */
export function facts(rows) {
  const list = el('dl', 'ri-facts');
  for (const [label, value] of rows) {
    if (value === undefined || value === null || value === '') continue;
    const dd = el('dd');
    if (value instanceof Node) dd.append(value); else dd.textContent = String(value);
    list.append(el('dt', '', label), dd);
  }
  return list;
}

export function pre(text, className = 'ri-pre') {
  return el('pre', className, text);
}

export function when(iso) {
  if (!iso) return '';
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? String(iso) : date.toLocaleString();
}

export function duration(ms) {
  if (ms === null || ms === undefined || ms === '') return '';
  const seconds = Number(ms) / 1000;
  return seconds < 60 ? `${seconds.toFixed(1)} s` : `${Math.floor(seconds / 60)} min ${Math.round(seconds % 60)} s`;
}

/** A button that runs `onClick`; `data` sets data-* attributes. */
export function button(text, onClick, { className = 'ri-btn', title = '', data = {} } = {}) {
  const node = el('button', className, text);
  node.type = 'button';
  if (title) node.title = title;
  Object.assign(node.dataset, data);
  node.addEventListener('click', onClick);
  return node;
}

/** A table from column names and rows of cells (strings or nodes). */
export function table(columns, rows, className = 'ri-table') {
  const node = el('table', className);
  const head = el('tr');
  for (const name of columns) head.append(el('th', '', name));
  node.append(el('thead'), el('tbody'));
  node.tHead.append(head);
  for (const cells of rows) {
    const row = el('tr');
    for (const cell of cells) {
      const td = el('td');
      if (cell instanceof Node) td.append(cell); else td.textContent = cell ?? '';
      row.append(td);
    }
    node.tBodies[0].append(row);
  }
  return node;
}
