/**
 * A read-only code viewer: one tab per file, Monaco when it loads (plain text otherwise). Used for a
 * micro tool's "View Python code" (GET /api/orchestration/micro/tools/{name}/code): the tool's own
 * function first, then its whole category module; and for a skill's .md, test cases and scripts.
 */
import { Api } from '../api.js';
import { esc } from '../shell.js';

/** Open the viewer inside ``host`` for one micro tool. */
export function openMicroToolCode(host, name) {
  return openCodeView(host, `Python code: ${name}`, () => Api.getMicroToolCode(name),
    detail => `${detail.category} · ${detail.note || ''}`);
}

/** Open the viewer inside ``host`` for one skill (library/skills): its .md first, then its cases and scripts. */
export function openSkillCode(host, skillId, name = '') {
  return openCodeView(host, `Skill: ${name || skillId}`, () => Api.getSkillCode(skillId), detail => detail.note || '');
}

/** Open a workspace or library file read-only (managed: a File Manager path). Novous5 has no Editor page. */
export function openFileView(path, { managed = false } = {}) {
  const read = managed ? Api.readManagedFile(path) : Api.readFile(path);
  return openCodeView(document.body, `File: ${path}`, async () => {
    const file = await read;
    return { files: [{ path, code: file.content ?? '' }], note: 'Read-only' };
  });
}

const LANGUAGES = { md: 'markdown', py: 'python', json: 'json', yaml: 'yaml', yml: 'yaml', js: 'javascript',
  mjs: 'javascript', html: 'html', css: 'css', toml: 'ini', txt: 'plaintext' };

function languageOf(path) {
  return LANGUAGES[(String(path).split('.').pop() || '').toLowerCase()] || 'plaintext';
}

/** The viewer for any { files: [{ path, code }] } a loader returns; Markdown files are shown as Markdown. */
export async function openCodeView(host, title, load, noteOf = detail => detail.note || '') {
  if (host.querySelector('.mc-code-dialog')) return;
  const name = title;
  const dialog = document.createElement('dialog');
  dialog.className = 'sf-tool-dialog sf-code-dialog mc-code-dialog';  // sf-tool-dialog: the builder's click handler ignores it
  dialog.setAttribute('aria-label', name);
  dialog.innerHTML = `<header class="sf-tool-dialog-head"><h3>${esc(name)}</h3>
      <span class="small text-muted" data-role="note">Loading…</span><span class="sf-spacer"></span>
      <button class="btn btn-sm" type="button" data-role="copy" disabled title="Copy the shown file">Copy</button>
      <button class="btn btn-sm" type="button" data-role="close">Close</button></header>
    <div class="sf-code-tabs" role="tablist" data-role="tabs"></div>
    <div class="sf-code-body" data-role="body"></div>`;
  host.append(dialog);
  let editor = null;
  let monacoApi = null;
  let files = [];
  let shown = 0;
  const body = dialog.querySelector('[data-role="body"]');
  dialog.addEventListener('close', () => { editor?.dispose(); dialog.remove(); });
  dialog.querySelector('[data-role="close"]').addEventListener('click', () => dialog.open && dialog.close());
  dialog.showModal();

  const show = index => {
    shown = index;
    dialog.querySelectorAll('.sf-code-tab').forEach((tab, i) => tab.setAttribute('aria-selected', String(i === index)));
    const code = files[index]?.code || '';
    if (editor) {
      editor.setValue(code);
      const language = languageOf(files[index]?.path || '');
      if (monacoApi && editor.getModel()) monacoApi.editor.setModelLanguage(editor.getModel(), language);
    }
    else body.innerHTML = `<pre class="sf-code-pre"><code>${esc(code)}</code></pre>`;
  };
  dialog.querySelector('[data-role="tabs"]').addEventListener('click', event => {
    const tab = event.target.closest('.sf-code-tab');
    if (tab) show(Number(tab.dataset.index));
  });
  dialog.querySelector('[data-role="copy"]').addEventListener('click', async () => {
    try { await navigator.clipboard.writeText(files[shown]?.code || ''); } catch { /* clipboard unavailable */ }
  });

  try {
    const detail = await load();
    if (!dialog.isConnected) return;
    files = detail.files || [];
    dialog.querySelector('[data-role="note"]').textContent = noteOf(detail);
    dialog.querySelector('[data-role="tabs"]').innerHTML = files.map((file, index) =>
      `<button class="sf-code-tab" type="button" role="tab" data-index="${index}" aria-selected="false">${esc(file.path)}</button>`).join('');
    dialog.querySelector('[data-role="copy"]').disabled = !files.length;
    try {
      const { loadMonaco } = await import('../monaco.js');
      const monaco = await loadMonaco();
      if (!dialog.isConnected) return;
      monacoApi = monaco;
      body.replaceChildren();
      editor = monaco.editor.create(body, {
        value: '', language: 'python', readOnly: true, domReadOnly: true, theme: 'vs-dark', automaticLayout: true,
        minimap: { enabled: false }, scrollBeyondLastLine: false, fontSize: 13, wordWrap: 'off',
        fontFamily: "'Cascadia Code', 'Fira Code', Consolas, monospace", ariaLabel: name,
        occurrencesHighlight: 'off', selectionHighlight: false, quickSuggestions: false, hover: { enabled: false },
        links: false, codeLens: false, contextmenu: false, renderValidationDecorations: 'off',
      });
    } catch {
      editor = null;  // no Monaco: plain, read-only text
    }
    show(0);
  } catch (error) {
    if (!dialog.isConnected) return;
    dialog.querySelector('[data-role="note"]').textContent = '';
    body.innerHTML = `<p class="small text-danger">Could not load the code: ${esc(error.message)}</p>`;
  }
}
