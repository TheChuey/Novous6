/**
 * Project Starter: the app-tabs button that launches the Novous Project Manager desktop app.
 * Posts to /api/project-manager/start (Novous6 starts NPM on this host) and shows the outcome
 * briefly on the button itself. No dependencies.
 */
function wire(button) {
  const original = button.textContent;
  button.addEventListener('click', async () => {
    button.disabled = true;
    button.textContent = 'Starting…';
    let message;
    try {
      const res = await fetch('/api/project-manager/start', { method: 'POST' });
      let data = {};
      try { data = await res.json(); } catch { /* non-JSON error body */ }
      if (!res.ok) {
        message = data.detail || `Failed (HTTP ${res.status})`;
      } else if (data.already_running) {
        message = 'Already open';
      } else {
        message = 'Starting…';
      }
    } catch (err) {
      message = `Could not reach server: ${err.message}`;
    }
    button.textContent = message;
    button.title = message;
    setTimeout(() => {
      button.textContent = original;
      button.title = 'Open the Novous Project Manager desktop app';
      button.disabled = false;
    }, 2500);
  });
}

function init() {
  document.querySelectorAll('[data-role="project-starter"]').forEach(wire);
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', init);
} else {
  init();
}
