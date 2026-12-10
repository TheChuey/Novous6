/**
 * The shell shared by Novous6's two main pages, Orchestrator Manager (/orchestrator-manager) and Squad
 * Developer (/squad-developer). Each page's own script calls startPage() with its view. This module wires
 * the header (the two page tabs and the Support menu), shows the support sections (Tools, Inventory, Runs,
 * File Manager, Knowledge, MCP Servers) inside the current page, and reaches the other main page through
 * its URL.
 */
import { Api } from './api.js';
import { AppState, esc, refreshAgents, refreshSquads, updateHealthBadge } from './shell.js';
import { renderFileManagerView } from './views/file_manager_view.js';
import { renderKnowledgeView } from './views/knowledge_view.js';
import { renderMcpServersView } from './views/mcp_servers_view.js';
import { renderToolsView } from './squads/tools_view.js';
import { renderRunsView, stopRunStream } from './squads/runs_view.js';
import { renderInventoryView } from './views/inventory_view.js';
import { openFileView } from './micro/code_view.js';

export { AppState };

// The two main pages, each its own HTML page.
const PAGES = { 'orchestrator-manager': '/orchestrator-manager', 'squad-developer': '/squad-developer' };

// The support sections: shown inside whichever main page is open, from the Support menu.
const SUPPORT = {
  tools: renderToolsView,
  inventory: renderInventoryView,
  runs: renderRunsView,
  files: renderFileManagerView,
  knowledge: renderKnowledgeView,
  mcp: renderMcpServersView,
};

// Old tab names (links from the one-page app and the former Prompt Testing page) land on their new place.
const TAB_ALIASES = { testing: 'tools', squads: 'orchestrator-manager', dashboard: 'squad-developer' };

const has = (map, key) => Object.prototype.hasOwnProperty.call(map, key);

let current = null;  // the open page: { page, render, leave }

/** The other main page's address, carrying what it should open: ?squad=<id>, ?create=1. */
function pageUrl(page, payload = null) {
  const params = new URLSearchParams();
  if (payload?.squadId) params.set('squad', payload.squadId);
  if (payload?.create) params.set('create', '1');
  const query = params.toString();
  return PAGES[page] + (query ? `?${query}` : '');
}

/** Keep ?tab= in step with the open section, so a reload shows it again. */
function rememberTab(tab) {
  const url = new URL(window.location.href);
  if (tab) url.searchParams.set('tab', tab);
  else url.searchParams.delete('tab');
  history.replaceState(null, '', url);
}

function markActive(tab) {
  document.querySelectorAll('.app-tabs [data-page]').forEach(link => {
    const on = link.dataset.page === tab;
    link.classList.toggle('active', on);
    if (on) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
  });
  document.querySelector('[data-role="support-toggle"]')?.classList.toggle('active', has(SUPPORT, tab));
  document.querySelectorAll('[data-role="support-menu"] [data-tab]').forEach(item => {
    if (item.dataset.tab === tab) item.setAttribute('aria-current', 'true');
    else item.removeAttribute('aria-current');
  });
}

/** Open a section: this page's main view, a support section here, or the other main page (a page load). */
export function switchTab(tab, payload = null) {
  tab = TAB_ALIASES[tab] || tab;
  if (!has(PAGES, tab) && !has(SUPPORT, tab)) tab = current.page;
  // The main view may keep the user here (Squad Developer: unsaved changes that could not be kept).
  if (AppState.activeTab === current.page && current.leave && !current.leave()) return;
  if (has(PAGES, tab) && tab !== current.page) {
    window.location.href = pageUrl(tab, payload);
    return;
  }
  if (tab !== 'runs') stopRunStream();
  AppState.activeTab = tab;
  markActive(tab);
  rememberTab(tab === current.page ? '' : tab);
  const container = document.getElementById('view-container');
  if (!container) return;
  container.replaceChildren();
  (tab === current.page ? current.render : SUPPORT[tab])(container, payload);
}

function wireHeader() {
  document.querySelectorAll('.app-tabs [data-page]').forEach(link => {
    link.addEventListener('click', event => {
      // Ctrl/Shift/middle clicks open the page in a new tab or window as usual.
      if (event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      switchTab(link.dataset.page);
    });
  });

  const toggle = document.querySelector('[data-role="support-toggle"]');
  const menu = document.querySelector('[data-role="support-menu"]');
  if (!toggle || !menu) return;
  const close = () => { menu.hidden = true; toggle.setAttribute('aria-expanded', 'false'); };
  toggle.addEventListener('click', () => {
    menu.hidden = !menu.hidden;
    toggle.setAttribute('aria-expanded', String(!menu.hidden));
    if (!menu.hidden) menu.querySelector('[data-tab]')?.focus();
  });
  menu.addEventListener('click', event => {
    const item = event.target.closest('[data-tab]');
    if (!item) {
      if (event.target.closest('a')) close();  // a link (Run Inspector) opens in its own tab
      return;
    }
    close();
    switchTab(item.dataset.tab);
  });
  document.addEventListener('click', event => {
    if (!menu.hidden && !event.target.closest('[data-role="support"]')) close();
  });
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && !menu.hidden) { close(); toggle.focus(); }
  });
}

window.addEventListener('novous:navigate', event => {
  if (current) switchTab(event.detail.tab, event.detail.payload);
});

// Novous6 has no Editor page: a request to open a file shows it read-only.
window.addEventListener('novous:open-editor', event => {
  const file = event.detail;
  if (file && typeof file.path === 'string') openFileView(file.path, { managed: file.managedFile === true });
});

/**
 * Start a main page. page: its id ('orchestrator-manager' or 'squad-developer'); render(container, payload):
 * its view; leave(): optional, called before the view is left, false keeps the user on it.
 */
export async function startPage({ page, render, leave = null }) {
  current = { page, render, leave };
  wireHeader();

  try {
    await Promise.all([refreshAgents(), refreshSquads()]);
  } catch (err) {
    document.getElementById('view-container').innerHTML =
      `<div class="error-panel">Failed to load workspace: ${esc(err.message)}</div>`;
    return;
  }

  try {
    const h = await Api.getHealth();
    AppState.health = h;
    updateHealthBadge(h);
  } catch (_) { /* badge stays default */ }

  const params = new URLSearchParams(window.location.search);
  const requested = TAB_ALIASES[params.get('tab')] || params.get('tab') || page;
  const payload = {};
  if (params.get('squad')) payload.squadId = params.get('squad');
  if (params.get('create') === '1') payload.create = true;
  if (has(PAGES, requested) && requested !== page) {
    window.location.replace(pageUrl(requested, payload));
    return;
  }
  if (params.has('squad') || params.has('create')) {
    // The hand-off from the other page opens the view once; a reload starts clean.
    const url = new URL(window.location.href);
    url.searchParams.delete('squad');
    url.searchParams.delete('create');
    history.replaceState(null, '', url);
  }
  switchTab(has(SUPPORT, requested) ? requested : page, Object.keys(payload).length ? payload : null);
}
