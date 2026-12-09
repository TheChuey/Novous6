# Model profiles

Each installed Ollama model runs with a **context window** (`num_ctx`), a **reply reserve**
and a **tool limit** (`max_tools`). Suggested values follow the model's size (from its tag, or
Ollama's parameter size) and are capped at the model's native context. A saved profile
overrides them.

Novous5 has no Models page: edit saved profiles by hand in
`modelProfiles/data/model_profiles.json` (gitignored), one entry per model:

```json
{"qwen2.5-coder:7b": {"num_ctx": 8192, "reply_reserve": 1024, "max_tools": 6}}
```

- `schemas_modelProfiles.py` holds the shapes: `SavedProfile` (an entry in that file) and
  `EffectiveProfile` (what `model_profiles.effective(model)` returns, with its `source`).
- Facts about a model come from `ollama.show` and are cached per process. Failures are retried.
- Embedding-only models are left off the list.
- The tool limit keeps the first tools in an agent's own list, plus the tools it pins.
- Changes apply to the next model call.

Route: `GET /api/model-profiles` (every installed model with its effective profile).
Context-window accounting is in `core_engine/logic_context_window.py`.

## Tool limits and tool checks

- A profile's tool limit can cut tools from an agent. The cut is applied in every squad run
  (`apply_model_limits` in `core_engine/logic_core_engine.py`), so it applies to any installed model.
- An agent can keep specific tools with `pinned_tools` in its frontmatter:

  ```yaml
  pinned_tools:
    - ask_user_window
  ```

  Pinned tools are always kept. The rest fill the remaining places in the tool list's order.
- A run reports tools the cap cut as the flag `tools_dropped`, and listed tools that are
  not registered as `tools_missing`. Either flag puts the run at the warning level.
- The check reports only. It does not change the tool list or the cap.
