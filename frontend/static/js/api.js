/**
 * Novous Unified API Client Wrapper
 */
async function jsonOrThrow(res) {
  let data = null;
  try { data = await res.json(); } catch (_) { /* empty body */ }
  if (!res.ok) {
    const detail = (data && (data.detail || data.message)) || res.statusText;
    throw new Error(typeof detail === 'string' ? detail : JSON.stringify(detail));
  }
  return data;
}

function get(url) { return fetch(url).then(jsonOrThrow); }
function send(method, url, body) {
  return fetch(url, {
    method,
    headers: body !== undefined ? { 'Content-Type': 'application/json' } : {},
    body: body !== undefined ? JSON.stringify(body) : undefined
  }).then(jsonOrThrow);
}

/** Like send, but a refusal's error keeps the server's list of problems (``error.problems``). */
async function sendForProblems(method, url, body) {
  const res = await fetch(url, {
    method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  });
  let data = null;
  try { data = await res.json(); } catch (_) { /* empty body */ }
  if (!res.ok) {
    const detail = data?.detail;
    const error = new Error(typeof detail === 'string' ? detail : detail?.message || res.statusText);
    error.problems = Array.isArray(detail?.problems) ? detail.problems : [];
    throw error;
  }
  return data;
}

/** A skill's name (library/skills/<name>.md) as a URL path segment. */
function skillPath(skillId) {
  return encodeURIComponent(String(skillId || '').split('/').pop());
}

function libraryBase(kind) {
  return kind === 'subagent' ? '/api/subagent-library' : '/api/library';
}

const SAVE_TYPES = {
  md: { description: 'Markdown file', mime: 'text/markdown' },
  html: { description: 'Web page', mime: 'text/html' },
};

export const Api = {
  async saveMarkdown(content, filename) {
    return this.saveTextFile(content, filename, 'md');
  },

  /** Save text through the browser's save dialog, or download it where that is unavailable. */
  async saveTextFile(content, filename, kind = 'md') {
    const { description, mime } = SAVE_TYPES[kind] || SAVE_TYPES.md;
    if (typeof window.showSaveFilePicker === 'function') {
      const handle = await window.showSaveFilePicker({
        suggestedName: filename,
        types: [{ description, accept: { [mime]: [`.${kind}`] } }]
      });
      const writable = await handle.createWritable();
      await writable.write(new Blob([content], { type: `${mime};charset=utf-8` }));
      await writable.close();
      return { filename, locationChosen: true };
    }

    const objectUrl = URL.createObjectURL(
      new Blob([content], { type: `${mime};charset=utf-8` })
    );
    const link = document.createElement('a');
    link.href = objectUrl;
    link.download = filename;
    link.click();
    setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
    return { filename, locationChosen: false };
  },

  // --- System ---
  async getHealth() {
    return get('/api/health');
  },

  // --- Agents & Chat (Core Engine) ---
  async getAgents(environment = 'workspace') {
    return get(`/api/agents?environment=${encodeURIComponent(environment)}`);
  },

  async setAgentTools(kind, agentId, tools, mode = null, subagents = null) {
    return send('PUT', `/api/agent-tools/${encodeURIComponent(kind)}/${encodeURIComponent(agentId)}`, { tools, mode, subagents });
  },

  async setAgentReminder(kind, agentId, remindEveryTurn, toolReminder = '', requireToolCall = null) {
    // requireToolCall null leaves the agent's require_tool_call setting as it is.
    return send('PUT', `/api/agent-reminder/${encodeURIComponent(kind)}/${encodeURIComponent(agentId)}`,
      { remind_every_turn: remindEveryTurn, tool_reminder: toolReminder,
        ...(requireToolCall === null ? {} : { require_tool_call: Boolean(requireToolCall) }) });
  },

  async getAgentScratchpad() {
    return get('/api/agent-memory/scratchpad');
  },

  async clearAgentScratchpad() {
    return send('DELETE', '/api/agent-memory/scratchpad');
  },

  async getCodeScratchpad(filters = {}) {
    const params = new URLSearchParams(
      Object.entries(filters).filter(([, value]) => value !== undefined && value !== '')
    );
    const query = params.toString();
    return get(`/api/agent-memory/code-scratchpad${query ? `?${query}` : ''}`);
  },

  async clearCodeScratchpad() {
    return send('DELETE', '/api/agent-memory/code-scratchpad');
  },

  async getChatScratchpad(sessionId = '') {
    const query = sessionId ? `?session_id=${encodeURIComponent(sessionId)}` : '';
    return get(`/api/agent-memory/chat-scratchpad${query}`);
  },

  async listChatScratchpadSessions() {
    return get('/api/agent-memory/chat-scratchpad/sessions');
  },

  async clearChatScratchpad(sessionId = '') {
    const query = sessionId ? `?session_id=${encodeURIComponent(sessionId)}` : '';
    return send('DELETE', `/api/agent-memory/chat-scratchpad${query}`);
  },

  async getSquadScratchpadRuns() {
    return get('/api/agent-memory/squad-scratchpads');
  },

  async getSquadScratchpadRun(runId) {
    return get(`/api/agent-memory/squad-scratchpads/${encodeURIComponent(runId)}`);
  },

  async getRagDocuments(baseId) {
    const query = baseId ? `?base_id=${encodeURIComponent(baseId)}` : '';
    return get(`/api/rag/documents${query}`);
  },

  /** Every file in a source's folder beside its index: indexed, or not indexed and why. */
  async getRagCoverage(baseId) {
    const query = baseId ? `?base_id=${encodeURIComponent(baseId)}` : '';
    return get(`/api/rag/coverage${query}`);
  },

  async addRagText(title, text, baseId) {
    return send('POST', '/api/rag/documents', { title, text, base_id: baseId });
  },

  async deleteRagDocument(path, baseId) {
    return send('POST', '/api/rag/documents/delete', { path, base_id: baseId });
  },

  async getRagBases() {
    return get('/api/rag/bases');
  },

  async openRagBaseFolder(baseId) {
    return send('POST', `/api/rag/bases/${encodeURIComponent(baseId)}/open-folder`);
  },

  async addRagBase(name, path) {
    return send('POST', '/api/rag/bases', { name, path });
  },

  async renameRagBase(baseId, name) {
    return send('PUT', `/api/rag/bases/${encodeURIComponent(baseId)}`, { name });
  },

  async deleteRagBase(baseId) {
    return send('DELETE', `/api/rag/bases/${encodeURIComponent(baseId)}`);
  },

  async selectRagBase(baseId) {
    return send('PUT', `/api/rag/bases/${encodeURIComponent(baseId)}/select`);
  },

  async archiveRagBase(baseId) {
    return send('POST', `/api/rag/bases/${encodeURIComponent(baseId)}/archive`);
  },

  async restoreRagBase(baseId) {
    return send('POST', `/api/rag/bases/${encodeURIComponent(baseId)}/restore`);
  },

  async getRagConfig() {
    return get('/api/rag/config');
  },

  async setRagConfig(path) {
    return send('PUT', '/api/rag/config', { path });
  },

  async reindexRag(baseId) {
    const query = baseId ? `?base_id=${encodeURIComponent(baseId)}` : '';
    return send('POST', `/api/rag/reindex${query}`);
  },

  async getRagScan() {
    return get('/api/rag/scan');
  },

  async pauseRagScan() {
    return send('POST', '/api/rag/scan/pause');
  },

  async stopRagScan() {
    return send('POST', '/api/rag/scan/stop');
  },

  async resumeRagScan() {
    return send('POST', '/api/rag/scan/resume');
  },

  async decideRagScanError(decision) {
    return send('POST', '/api/rag/scan/decision', { decision });
  },

  async scheduleRagResume(resumeAt) {
    return send('POST', '/api/rag/scan/schedule', { resume_at: resumeAt });
  },

  async clearRagIndex(baseId) {
    const query = baseId ? `?base_id=${encodeURIComponent(baseId)}` : '';
    return send('DELETE', `/api/rag/index${query}`);
  },

  async getTools() {
    return get('/api/tools');
  },

  async getToolLibrary() {
    return get('/api/tools/library');
  },

  // --- Agent library (kind: 'library' = agents *.md, 'subagent' = sub-agents *.yaml, both in library/) ---
  async getLibraryScan(kind) {
    return get(libraryBase(kind));
  },

  async syncLibrary(kind) {
    return send('POST', `${libraryBase(kind)}/sync`);
  },

  /** Built-in folders plus the extra sources from both JSON files. */
  async getLibrarySources() {
    return get('/api/library/sources');
  },

  /** library/ subfolders ({path, agents, subagents}) a new prompt can be saved in. */
  async getLibraryFolders() {
    return get('/api/library/folders');
  },

  async getLibraryPaths(kind) {
    return get(`${libraryBase(kind)}/paths`);
  },

  /** Replace the extra source list; entries are path strings or { path, name }. */
  async setLibraryPaths(kind, paths) {
    return send('PUT', `${libraryBase(kind)}/paths`, { paths });
  },

  async getToolDetails(toolName) {
    return get(`/api/tools/${encodeURIComponent(toolName)}/details`);
  },

  async updateTool(toolName, source) {
    return send('PUT', `/api/tools/${encodeURIComponent(toolName)}`, { source });
  },

  async saveToolPrompt(toolName, promptDescription) {
    return send('PUT', `/api/tools/${encodeURIComponent(toolName)}/prompt`, { prompt_description: promptDescription });
  },

  async getWorkbenchTool(toolName) {
    return get(`/api/testing/tool-workbench/tools/${encodeURIComponent(toolName)}`);
  },

  async deleteWorkbenchTool(toolName) {
    return send('DELETE', `/api/testing/tool-workbench/tools/${encodeURIComponent(toolName)}`);
  },

  async getModels() {
    return get('/api/models');
  },

  async getModelProfiles() {
    return get('/api/model-profiles');
  },

  async readFile(path) {
    return get(`/api/file/read?path=${encodeURIComponent(path)}`);
  },

  async readManagedFile(path) {
    return get(`/api/file-manager/read?path=${encodeURIComponent(path)}`);
  },

  async getManagedFileTree(path = '') {
    return get(`/api/file-manager/tree?path=${encodeURIComponent(path)}`);
  },

  async getFileManagerRoots() {
    return get('/api/file-manager/roots');
  },

  async selectFileManagerRoot(path) {
    return send('POST', '/api/file-manager/roots/select', { path });
  },

  async manageFileManagerRoots(action, paths) {
    return send('POST', '/api/file-manager/roots/manage', { action, paths });
  },

  async createManagedPath(path, kind = 'file') {
    return send('POST', '/api/file-manager/create', { path, kind });
  },

  async deleteManagedPath(path) {
    return send('POST', '/api/file-manager/delete', { path });
  },

  // --- Squads ---
  async getSquads() { return get('/api/squads'); },

  async getOrchestrationSquads() {
    return get('/api/orchestration/squads');
  },

  async getOrchestrationCatalog() {
    return get('/api/orchestration/catalog');
  },

  async createOrchestrationSquad(squad) {
    return send('POST', '/api/orchestration/squads', squad);
  },

  async deleteOrchestrationSquad(squadId) {
    return send('DELETE', `/api/orchestration/squads/${encodeURIComponent(squadId)}`);
  },

  async startOrchestrationRun(squadId, userQuery, workflowAction = 'all', parameters = {}, pattern = null) {
    return send('POST', '/api/orchestration/run/start', {
      squad_id: squadId,
      user_query: userQuery,
      workflow_action: workflowAction,
      parameters,
      ...(pattern ? { pattern } : {})
    });
  },

  async updateSquad(squadId, fields) {
    return send('PATCH', `/api/orchestration/squads/${encodeURIComponent(squadId)}`, fields);
  },

  // --- The Manager (Orchestrator Manager) ---
  async getManager() {
    return get('/api/orchestration/manager');
  },

  async saveManager(body) {
    return sendForProblems('PUT', '/api/orchestration/manager', body);
  },

  async getManagerTemplate() {
    return get('/api/orchestration/manager/template');
  },

  /** Successful Topic Explorer runs whose TOPIC PLAN can be read, newest first: { plans: [...] }. */
  async listTopicPlans() {
    return get('/api/orchestration/topic-plans');
  },

  async startManagerRun(userQuery, parameters = {}) {
    return sendForProblems('POST', '/api/orchestration/manager/run/start', { user_query: userQuery, parameters });
  },

  async cancelOrchestrationRun(traceId) {
    return send('POST', `/api/orchestration/runs/${encodeURIComponent(traceId)}/cancel`);
  },

  // --- Squad Architect ---
  async getSquadsOverview() {
    return get('/api/squads-architect/overview');
  },

  async getSquadAgent(agentId) {
    return get(`/api/squads-architect/agents/${encodeURIComponent(agentId)}`);
  },

  async setAgentPrompt(agentId, prompt) {
    return send('PUT', `/api/squads-architect/agents/${encodeURIComponent(agentId)}/prompt`, { prompt });
  },

  async getSquadBlueprint(squadId) {
    return get(`/api/squads-architect/blueprints/${encodeURIComponent(squadId)}`);
  },

  async validateSquadBlueprint(blueprint) {
    return send('POST', '/api/squads-architect/blueprints/validate', blueprint);
  },

  async saveSquadBlueprint(blueprint) {
    return send('POST', '/api/squads-architect/blueprints', blueprint);
  },

  async createSquadMember(kind, agentId, name, description = '', folder = '') {
    return send('POST', '/api/squads-architect/members', { kind, agent_id: agentId, name, description, folder });
  },

  async attachAgentTool(agentId, tool) {
    return send('POST', '/api/squads-architect/tools/attach', { agent_id: agentId, tool });
  },

  async detachAgentTool(agentId, tool) {
    return send('POST', '/api/squads-architect/tools/detach', { agent_id: agentId, tool });
  },

  async getOrchestrationRunResult(traceId) {
    return get(`/api/orchestration/runs/${encodeURIComponent(traceId)}`);
  },

  async getOrchestrationRunScratchpad(traceId) {
    return get(`/api/orchestration/runs/${encodeURIComponent(traceId)}/scratchpad`);
  },
  async createSquad(name, description = '') {
    return send('POST', '/api/squads/create', { name, description });
  },
  async deleteSquad(name) {
    return send('POST', '/api/squads/delete', { name });
  },
  // A squad folder (library/squads/<id>/) for the builder, and its one-call save.
  async getSquadFolder(squadId) {
    return get(`/api/squads/${encodeURIComponent(squadId)}`);
  },
  async saveSquadFolder(squadId, body) {
    return send('PUT', `/api/squads/${encodeURIComponent(squadId)}`, body);
  },
  // The builder's unsaved work for a squad, restored when the squad is opened again. `keepalive`
  // lets the last save finish while the page is being left.
  async saveSquadDraft(squadId, data, base = '', { keepalive = false } = {}) {
    const body = JSON.stringify({ data, base });
    return fetch(`/api/squads/${encodeURIComponent(squadId)}/draft`, {
      method: 'PUT', headers: { 'Content-Type': 'application/json' },
      keepalive: keepalive && body.length < 60_000,  // browsers refuse larger keepalive bodies
      body,
    }).then(jsonOrThrow);
  },
  async deleteSquadDraft(squadId) {
    return send('DELETE', `/api/squads/${encodeURIComponent(squadId)}/draft`);
  },
  // The Python a Novous step runs: { id, name, standalone, note, files: [{ path, code }] }.
  async getNovousStepCode(stepId) {
    return get(`/api/novous-steps/${encodeURIComponent(stepId)}/code`);
  },
  // The Novous7 parts (library/agents/): { parts: [{ id, name, description, version, mode, model,
  //   input_contract, output_contract, reliability_bar, tools, cases }] }.
  async getParts() {
    return get('/api/agent-diagnostics/parts');
  },
  // A part's agent.yaml and Python modules for "View Python code": { id, name, note, files: [{ path, code }] }.
  async getPartCode(id) {
    return get(`/api/agent-diagnostics/parts/${encodeURIComponent(id)}/code`);
  },
  // --- Skills (squad_skills component): library/skills/<name>.md + scripts-skills/<section>/<name>/ ---
  // { sections: [{ id, name, description, skills: [{ id, name, section, roles, description, ok, problems,
  //   file, folder, commands }] }], root, toc }   toc: TOC.md, the table of contents
  async listSkills() {
    return get('/api/skills');
  },
  // One skill: the summary plus how, for_agent, markdown, prompt_section and has_cases.
  async getSkill(skillId) {
    return get(`/api/skills/${skillPath(skillId)}`);
  },
  // The skill's .md, tests/cases.json and the scripts for "View skill": { id, name, note, files: [{ path, code }] }.
  async getSkillCode(skillId) {
    return get(`/api/skills/${skillPath(skillId)}/code`);
  },
  // Run tests/cases.json in throwaway folders: { cases: [{ name, ok, status, line, problems }], passed, total }.
  async testSkill(skillId) {
    return send('POST', `/api/skills/${skillPath(skillId)}/test`);
  },
  // The folders a squad's last run used: { output, assets, assets_exists, files: [{ path, bytes }] }.
  async getSkillPaths(squadId) {
    return get(`/api/skill-paths/${encodeURIComponent(squadId)}`);
  },
  // One micro agent tool check: { task, tools, model? } -> { status, problems, answer, quotes, call, trace, ... }.
  async runMicroToolCheck(body) {
    return send('POST', '/api/orchestration/micro/tool-check', body);
  },
  // A tool's real docstring and signature next to what Python reads from them.
  async getMicroToolSpec(tool) {
    return get(`/api/orchestration/micro/tool-spec/${encodeURIComponent(tool)}`);
  },
  // Saved test conditions of a tool: { tool, cases: [{ name, task, tools, expect }] }.
  async getMicroTests(tool) {
    return get(`/api/orchestration/micro/tests/${encodeURIComponent(tool)}`);
  },
  async saveMicroTests(tool, cases) {
    return send('PUT', `/api/orchestration/micro/tests/${encodeURIComponent(tool)}`, { cases });
  },
  // --- Micro agents (micro_agents component): YAML definitions ---
  async listMicroAgents(squadId = '') {
    return get(`/api/orchestration/micro/agents${squadId ? `?squad_id=${encodeURIComponent(squadId)}` : ''}`);
  },
  async getMicroAgent(microId, squadId = '') {
    return get(`/api/orchestration/micro/agents/${encodeURIComponent(microId)}${squadId ? `?squad_id=${encodeURIComponent(squadId)}` : ''}`);
  },
  // The Inventory's Micro agents section: { micro_agents: [...with tools and used_in], micro_tools: [...] }.
  async getMicroInventory() {
    return get('/api/orchestration/micro/inventory');
  },
  // A micro tool's Python for "View Python code": { name, category, note, files: [{ path, code }] }.
  async getMicroToolCode(name) {
    return get(`/api/orchestration/micro/tools/${encodeURIComponent(name)}/code`);
  },
  async getMicroTemplate() {
    return get('/api/orchestration/micro/template');
  },
  async validateMicroAgent(yaml) {
    return send('POST', '/api/orchestration/micro/agents/validate', { yaml });
  },
  async saveMicroAgent(microId, yaml, squadId = null) {
    return send('PUT', `/api/orchestration/micro/agents/${encodeURIComponent(microId)}`, { yaml, squad_id: squadId });
  },
  async testMicroAgent(body) {
    return send('POST', '/api/orchestration/micro/agents/test', body);
  },

  // --- Testing & Prompt Builder ---

  async executeToolTest(toolCode, functionInput = {}, timeoutSeconds = 5, internalModules = []) {
    return send('POST', '/api/testing/tool-workbench/execute', {
      tool_code: toolCode, function_input: functionInput, timeout_seconds: timeoutSeconds,
      internal_modules: internalModules,
    });
  },

  async generateToolFunction(model, description, expectedParameters = []) {
    return send('POST', '/api/testing/tool-workbench/generate-function', {
      model, description, expected_parameters: expectedParameters,
    });
  },

  async getToolTestHarness(toolCode) {
    return send('POST', '/api/testing/tool-workbench/test-harness', { tool_code: toolCode });
  },

  async testToolWithLlm(model, toolCode, userPrompt, timeoutSeconds = 5, options = {}) {
    return send('POST', '/api/testing/tool-workbench/test-with-llm', {
      model, tool_code: toolCode, user_prompt: userPrompt, timeout_seconds: timeoutSeconds,
      execute: options.execute ?? true, description: options.description ?? null,
      internal_modules: options.internalModules ?? [],
    });
  },

  async promoteTestedTool(toolCode, functionInput = {}, timeoutSeconds = 5, internalModules = []) {
    return send('POST', '/api/testing/tool-workbench/promote', {
      tool_code: toolCode, function_input: functionInput, timeout_seconds: timeoutSeconds,
      internal_modules: internalModules,
    });
  },

  async listInternalModules() {
    return get('/api/testing/tool-workbench/internal-modules');
  },

  async setToolTitle(name, title) {
    return send('PUT', `/api/tools/${encodeURIComponent(name)}/title`, { title });
  },

  // --- Tool Creation Wizard drafts ---

  async listToolDrafts() {
    return get('/api/testing/tool-workbench/drafts');
  },
  async getToolDraft(draftId) {
    return get(`/api/testing/tool-workbench/drafts/${encodeURIComponent(draftId)}`);
  },
  async saveToolDraft(draftId, data) {
    return send('PUT', `/api/testing/tool-workbench/drafts/${encodeURIComponent(draftId)}`, data);
  },
  async deleteToolDraft(draftId) {
    return send('DELETE', `/api/testing/tool-workbench/drafts/${encodeURIComponent(draftId)}`);
  },

  // --- Prompt Starter Templates ---
  async getStarterDefaults() {
    return get('/api/prompt-starter/defaults');
  },
  async parseStarterAgentDefinition(content) {
    return send('POST', '/api/prompt-starter/parse-agent', { content });
  },
  async getStarterTemplates() {
    return get('/api/prompt-starter/templates');
  },
  /** The "## Available Tools" section a save writes into a prompt for these tools ('' for none). */
  async getToolsSection(names) {
    return (await get(`/api/prompt-starter/tools-section?names=${encodeURIComponent(names.join(','))}`)).content || '';
  },
  async getStarterToolInstructions(tool) {
    return get(`/api/prompt-starter/tools/${encodeURIComponent(tool)}/instructions`);
  },
  async saveStarterTemplate(name, body) {
    return send('POST', '/api/prompt-starter/templates', { name, body });
  },
  async deleteStarterTemplate(name) {
    return send('DELETE', `/api/prompt-starter/templates/${encodeURIComponent(name)}`);
  },
  async generateStarterText(model, prompt) {
    return send('POST', '/api/prompt-starter/generate', { model, prompt });
  },
  // Saved Prompt Starter choices ({ VARIABLE: [values] }): pre-prompts, saved squad sections, ...
  async getStarterChoices() {
    return (await get('/api/prompt-starter/choices')).choices || {};
  },
  async addStarterChoice(variable, value) {
    return (await send('POST', '/api/prompt-starter/choices', { variable, value })).choices || {};
  },
  async removeStarterChoice(variable, value) {
    return (await send('POST', '/api/prompt-starter/choices/delete', { variable, value })).choices || {};
  },

  // --- MCP servers (mcpServers component) ---
  async getMcpServers() {
    return get('/api/mcp/servers');
  },
  async addMcpServer(server) {
    return send('POST', '/api/mcp/servers', server);
  },
  async updateMcpServer(id, changes) {
    return send('PUT', `/api/mcp/servers/${encodeURIComponent(id)}`, changes);
  },
  async removeMcpServer(id) {
    return send('DELETE', `/api/mcp/servers/${encodeURIComponent(id)}`);
  },
  async setMcpServerEnabled(id, enabled) {
    return send('POST', `/api/mcp/servers/${encodeURIComponent(id)}/${enabled ? 'enable' : 'disable'}`);
  },
  async refreshMcpServer(id) {
    return send('POST', `/api/mcp/servers/${encodeURIComponent(id)}/refresh`);
  },
  async getMcpTools(serverId) {
    return get(`/api/mcp/tools${serverId ? `?server_id=${encodeURIComponent(serverId)}` : ''}`);
  },
  async callMcpTool(serverId, tool, args) {
    return send('POST', `/api/mcp/servers/${encodeURIComponent(serverId)}/tools/${encodeURIComponent(tool)}/call`,
      { arguments: args });
  },
  async getRagConnection() {
    return get('/api/rag/connection');
  },
  async openRagManager() {
    return send('POST', '/api/rag/manager/open');
  },
  async stopRagService() {
    return send('POST', '/api/rag/service/stop');
  },
  async startRagService() {
    return send('POST', '/api/rag/service/start');
  },

};
