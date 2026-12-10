/** Run Inspector: the full-screen Final Answer view (Markdown, copy, save as .md or .html, print). */
import { Api } from '/static/js/api.js';
import { buildStandaloneHtml } from '/static/js/scratchpad_reader.js';
import { finalAnswerOf } from './model.js';
import { button, el, heading, markdownBlock, note, provenance } from './dom.js';

export function renderFinalAnswer(target, ctx) {
  target.replaceChildren();
  const answer = finalAnswerOf(ctx.data.entries, ctx.data.result);
  const title = `${ctx.run.squad_id || 'Run'} final answer`;
  const filename = `novous-${ctx.run.squad_id || 'run'}-${ctx.run.run_id}-final-answer`;
  const status = el('p', 'ri-muted ri-status');
  status.setAttribute('role', 'status');
  const bar = el('div', 'ri-toolbar ri-final-bar');
  bar.append(button('Back to Execution', () => ctx.closeFinal(), { className: 'ri-btn ri-btn-primary' }));
  const page = el('article', 'ri-final-page');
  const body = answer ? markdownBlock(answer.text) : null;
  if (answer) {
    bar.append(
      button('Copy', async () => {
        try {
          await navigator.clipboard.writeText(answer.text);
          status.textContent = 'Copied.';
        } catch (error) {
          status.textContent = `Could not copy: ${error.message}`;
        }
      }),
      button('Save .md', () => save(answer.text, `${filename}.md`, 'md')),
      button('Save .html', () => save(buildStandaloneHtml(title, body, 1), `${filename}.html`, 'html')),
      button('Print / PDF', () => window.print(), { title: 'The print view shows only the answer' }),
    );
  }
  bar.append(status);
  page.append(heading(1, title), el('p', 'ri-muted', `${ctx.run.run_id}${ctx.run.query ? ` · ${ctx.run.query}` : ''}`));
  if (answer) {
    page.append(el('p', 'ri-muted ri-final-source', `Source: ${answer.source}`), provenance(answer.provenance), body);
  } else {
    page.append(note(ctx.run.status === 'running' ? 'The run has not written its final answer yet.'
      : 'No final answer was recorded for this run.'));
  }
  target.append(bar, page);

  async function save(content, name, kind) {
    try {
      const saved = await Api.saveTextFile(content, name, kind);
      status.textContent = saved.locationChosen ? `Saved ${name}.` : `Downloaded ${name}.`;
    } catch (error) {
      if (error.name !== 'AbortError') status.textContent = `Could not save: ${error.message}`;
    }
  }
}
