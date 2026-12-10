# Artifacts capability

Persistent storage for what agents retrieve and produce during a run: full page and PDF text, database
lookups, each task's result and output, saved reports and the Manager's handoffs. Large content lives here,
not in prompts or the scratchpad; a prompt that cuts a text can point to its artifact instead.

| File | Holds |
| --- | --- |
| `interface_artifacts.py` | The doorway: `artifact_manager`, `ArtifactManager`, `KINDS`, `READ_LIMIT`, `router` |
| `artifacts.py` | `ArtifactManager`, the primary class |
| `data/` | The store (gitignored): `blobs/<sha[:2]>/<sha256>` and `runs/<run_id>/index.jsonl` (+ `links.jsonl`) |

## Public methods (`artifact_manager`)

| Method | Does |
| --- | --- |
| `store(content, *, run_id, kind, title, mime_type, agent, task_id, parent_id, source_url, tags)` | Stores content and returns its metadata. The same content under the same kind and source (or title) returns the existing artifact; new content for that source becomes the next `version`. Returns `None` without a valid run id or with empty content. |
| `get(artifact_id, run_id=None)` | Metadata, or `None` |
| `read(artifact_id, *, run_id, offset, limit)` | One page: `{artifact, content, offset, total_chars, next_offset}` |
| `text(artifact_id, run_id=None)` | The whole content, for code (agents and the API read pages) |
| `query(run_id, *, kind, tag, task_id, agent, after_seq)` | A run's artifacts, oldest first |
| `last_seq(run_id)` | The run's newest sequence number (0 when it has none) |
| `children(artifact_id)`, `lineage(artifact_id)` | Derived artifacts; `{artifact, ancestors, children}` across runs |
| `resolve(artifact_id, run_id)`, `short_id(artifact_id)` | Id helpers |

## Contracts

- **Ids** are `<run_id>.A<seq>` (for example `tr_3f2a….A7`). Inside a run the short form `A7` resolves, which
  small models copy more reliably. Run ids must match `^[A-Za-z0-9_-]{1,80}$`, so no id can reach outside
  `data/`.
- **Metadata:** `artifact_id`, `run_id`, `seq`, `kind`, `title`, `mime_type`, `created_by_agent`, `task_id`,
  `parent_artifact_id`, `source_url`, `tags`, `content_hash` (sha256), `byte_size`, `char_count`, `version`,
  `created_at`.
- **Kinds:** `web_page`, `pdf_text`, `lookup_result`, `task_result` (what the Lead was shown),
  `task_output` (the member's own work), `report` (a saved file), `manager_handoff` (a squad's deliverable
  handed to the next squad), `input_copy` (the Manager's input copied into a squad run).
- **Nothing is rewritten:** the index is append-only and content is written once per hash.

## Integration

Imports no other Novous component and no other capability. Callers:

- `tools/web_tools.py` stores pages, PDFs and lookups; `tools/logic_tools.py` offers `read_artifact`.
- `orchestration/` stores task results and outputs, reports and Manager handoffs.
- The Run Inspector reads the routes in the browser.
