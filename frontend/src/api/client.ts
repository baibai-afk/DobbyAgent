export function apiBase(): string {
  if (typeof window !== "undefined" && window.orionDesktop?.apiBase) {
    return window.orionDesktop.apiBase;
  }
  return "";
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${apiBase()}${path}`, {
      headers: { "Content-Type": "application/json", ...(init?.headers || {}) },
      ...init,
    });
  } catch (e) {
    const base = apiBase() || "(API URL not configured)";
    throw new Error(
      `Cannot connect to Desktop API (${base}). Make sure agent desktop serve or npm run dev is running.${e instanceof Error ? ` ${e.message}` : ""}`
    );
  }
  if (!res.ok) {
    const text = await res.text();
    let message = text || res.statusText;
    try {
      const data = JSON.parse(text) as { detail?: string | Array<{ msg?: string }> };
      if (typeof data.detail === "string") message = data.detail;
      else if (Array.isArray(data.detail)) {
        message = data.detail.map((item) => item.msg || JSON.stringify(item)).join("; ");
      }
    } catch {
      /* use raw text */
    }
    throw new Error(message);
  }
  return res.json() as Promise<T>;
}

export const SKILL_ID_PATTERN = /^[a-z0-9][a-z0-9_-]*$/;

export function validateSkillId(name: string): string | null {
  const trimmed = name.trim();
  if (!trimmed) return "Enter a skill-id";
  if (!SKILL_ID_PATTERN.test(trimmed)) {
    return "skill-id may only contain lowercase letters, numbers, hyphens, and underscores, and must start with a letter or number";
  }
  return null;
}

export type AgentEvent = {
  type: string;
  content: string;
  metadata?: Record<string, unknown>;
};

export type PausedPayload = {
  type: "paused";
  kind: "approval" | "ask_user" | "skill_proposal" | "step_limit";
  tool?: string;
  arguments?: Record<string, unknown>;
  question?: string;
  warning?: string | null;
  /** Machine-readable reason code, e.g. "command_not_whitelisted" | "dangerous_tool". */
  reason?: string | null;
  /** "high" | "medium" | "low" */
  risk?: string | null;
  /** "tool" -> remember this tool for the session; "commands" -> trust all shell commands. */
  trust_scope?: string | null;
};

export type ClientContextPayload = {
  window_title: string;
  process_name: string;
  exe_path?: string;
  pid?: number;
  open_file_hint?: string;
  page_title_hint?: string;
  app_label?: string;
};

export type CustomModelEntry = {
  model: string;
  label?: string;
  api_base?: string;
  api_key_configured?: boolean;
  api_key_masked?: string | null;
};

export type SettingsResponse = Record<string, unknown> & {
  models?: string[];
  custom_models?: CustomModelEntry[];
  default_model?: string;
  api_keys?: Record<string, { configured?: boolean; masked?: string }>;
};

export async function getHealth() {
  return request<{ status: string; app: string }>("/api/health");
}

export async function getSettings() {
  return request<SettingsResponse>("/api/settings");
}

export async function patchSettings(body: Record<string, unknown>) {
  return request<SettingsResponse>("/api/settings", {
    method: "PATCH",
    body: JSON.stringify(body),
  });
}

export type EnvConfigField = {
  id: string;
  env_key: string | null;
  type: "bool" | "int" | "float" | "str";
  source: "env" | "stored";
  value: boolean | number | string;
};

export type EnvConfigCategory = {
  id: string;
  fields: EnvConfigField[];
};

export type EnvConfigResponse = {
  env_path: string;
  env_exists: boolean;
  categories: EnvConfigCategory[];
};

export async function getEnvConfig() {
  return request<EnvConfigResponse>("/api/settings/env-config");
}

export async function patchEnvConfig(values: Record<string, boolean | number | string>) {
  return request<EnvConfigResponse>("/api/settings/env-config", {
    method: "PATCH",
    body: JSON.stringify({ values }),
  });
}

export type TestModelResult = {
  ok: boolean;
  model: string;
  reply?: string;
  error?: string;
  elapsed_ms?: number;
};

export async function testModel(body: {
  model: string;
  api_base?: string;
  api_key?: string;
  locale?: string;
}) {
  return request<TestModelResult>("/api/settings/test-model", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export async function listSessions(limit = 20, offset = 0) {
  return request<Array<{ id: string; title: string; updated_at: number }>>(
    `/api/sessions?limit=${limit}&offset=${offset}`
  );
}

export type SessionSearchHit = {
  id: string;
  title: string;
  updated_at: number;
  snippet?: string;
};

/** Search session titles and message text (Cmd/Ctrl+K palette). */
export async function searchSessions(query: string, limit = 20) {
  return request<SessionSearchHit[]>(
    `/api/sessions/search?q=${encodeURIComponent(query)}&limit=${limit}`
  );
}

export type RunSummary = {
  run_id: string;
  session_id?: string | null;
  goal?: string;
  model?: string;
  status?: string;
  kind?: string;
  role?: string;
  started_at?: number;
  finished_at?: number;
  parent_run_id?: string;
};

export type RunEvent = {
  type: string;
  content: string;
  metadata?: Record<string, unknown>;
};

/** List recorded agent runs (requires trace_enabled). */
export async function listRuns(limit = 50) {
  return request<{ enabled: boolean; runs: RunSummary[] }>(`/api/runs?limit=${limit}`);
}

/** Full event log for one run, for replay. */
export async function getRunDetail(runId: string) {
  return request<{ meta: RunSummary; events: RunEvent[]; children: RunSummary[] }>(
    `/api/runs/${encodeURIComponent(runId)}`
  );
}

export type SessionAttachment = {
  path: string;
  kind: string;
  original_name: string;
  ingested_at?: number;
};

export async function getSessionDetail(sessionId: string) {
  return request<{
    session_id: string;
    title: string;
    turns: Array<{
      role: "user" | "agent";
      content: string;
      events?: AgentEvent[];
    }>;
    events: AgentEvent[];
    attachments?: SessionAttachment[];
    meta?: { user_turns?: number; agent_groups?: number; event_count?: number };
    pending?: PausedPayload | null;
    running?: boolean;
  }>(`/api/sessions/${sessionId}`);
}

export type SessionSyncPayload = {
  session_id: string;
  title: string;
  running: boolean;
  pending?: PausedPayload | null;
  event_count: number;
  events: AgentEvent[];
};

export async function syncSession(sessionId: string, after = 0) {
  return request<SessionSyncPayload>(
    `/api/sessions/${sessionId}/sync?after=${Math.max(0, after)}`
  );
}

export async function createDraftSession(title: string) {
  return request<{ session_id: string; title: string }>("/api/sessions/draft", {
    method: "POST",
    body: JSON.stringify({ title }),
  });
}

export async function patchSessionTitle(sessionId: string, title: string) {
  return request<{ session_id: string; title: string }>(`/api/sessions/${sessionId}`, {
    method: "PATCH",
    body: JSON.stringify({ title }),
  });
}

/** @deprecated use createDraftSession; kept for compatibility */
export async function createSession(title: string) {
  return createDraftSession(title);
}

export async function deleteSession(id: string) {
  return request<{ ok: boolean }>(`/api/sessions/${id}`, { method: "DELETE" });
}

export type SessionGoal = {
  session_id: string;
  description: string;
  state: string;
  tokens_used: number;
  token_budget: number;
  budget_pct?: number;
  resume_count?: number;
  max_auto_resumes?: number;
};

export async function getSessionGoal(sessionId: string) {
  return request<{ goal: SessionGoal | null; status_text: string }>(`/api/sessions/${sessionId}/goal`);
}

export async function goalAction(
  sessionId: string,
  action: "start" | "pause" | "resume" | "cancel" | "status",
  description?: string
) {
  return request<{ message: string; goal: SessionGoal | null; status_text: string }>(
    `/api/sessions/${sessionId}/goal`,
    {
      method: "POST",
      body: JSON.stringify({ action, description: description || "" }),
    }
  );
}

export type BrowserLiveState = {
  active: boolean;
  session_id?: string;
  url?: string;
  title?: string;
  screenshot?: string;
  viewport_width?: number;
  viewport_height?: number;
};

export async function getBrowserState(sessionId: string, refresh = false) {
  const q = refresh ? "?refresh=true" : "";
  return request<BrowserLiveState>(`/api/sessions/${sessionId}/browser${q}`);
}

export async function postBrowserNavigate(sessionId: string, url: string) {
  return request<BrowserLiveState>(`/api/sessions/${sessionId}/browser/navigate`, {
    method: "POST",
    body: JSON.stringify({ url }),
  });
}

export async function postBrowserClick(
  sessionId: string,
  x: number,
  y: number,
  normalized = true
) {
  return request<BrowserLiveState>(`/api/sessions/${sessionId}/browser/click`, {
    method: "POST",
    body: JSON.stringify({ x, y, normalized }),
  });
}

export async function postBrowserType(
  sessionId: string,
  text: string,
  selector?: string,
  clear = true
) {
  return request<BrowserLiveState>(`/api/sessions/${sessionId}/browser/type`, {
    method: "POST",
    body: JSON.stringify({ text, selector: selector || null, clear }),
  });
}

export async function attachToSession(sessionId: string, paths: string[]) {
  return request<{
    count: number;
    attached: Array<Record<string, unknown>>;
    attachments: SessionAttachment[];
  }>(`/api/sessions/${sessionId}/attach`, {
    method: "POST",
    body: JSON.stringify({ paths }),
  });
}

export async function attachFilesToSession(sessionId: string, files: File[]) {
  const form = new FormData();
  for (const file of files) form.append("files", file);
  const res = await fetch(`${apiBase()}/api/sessions/${sessionId}/attach-files`, {
    method: "POST",
    body: form,
  });
  if (!res.ok) throw new Error(await res.text());
  return res.json() as Promise<{
    count: number;
    attached: Array<Record<string, unknown>>;
    attachments: SessionAttachment[];
  }>;
}

export async function detachSessionAttachment(sessionId: string, path: string) {
  return request<{ ok: boolean; attachments: SessionAttachment[] }>(
    `/api/sessions/${sessionId}/attachments`,
    {
      method: "DELETE",
      body: JSON.stringify({ path }),
    }
  );
}

export async function listSkills() {
  return request<Array<{ name: string; description: string; path: string; source: string }>>(
    "/api/skills"
  );
}

export async function initSkill(name: string, description: string) {
  return request<{ path: string; name: string }>("/api/skills/init", {
    method: "POST",
    body: JSON.stringify({ name, description }),
  });
}

export async function getSkill(name: string) {
  return request<{
    name: string;
    description: string;
    body: string;
    keywords?: string;
    path: string;
  }>(`/api/skills/${encodeURIComponent(name)}`);
}

export async function updateSkill(
  name: string,
  body: { description: string; body: string; keywords?: string }
) {
  return request<{ path: string; name: string }>(`/api/skills/${encodeURIComponent(name)}`, {
    method: "PUT",
    body: JSON.stringify(body),
  });
}

export async function deleteSkill(name: string) {
  return request<{ status: string; name: string }>(`/api/skills/${encodeURIComponent(name)}`, {
    method: "DELETE",
  });
}

export async function getMemory() {
  return request<Record<string, unknown>>("/api/memory");
}

export async function patchMemoryContent(content: string) {
  return request<Record<string, unknown>>("/api/memory/content", {
    method: "PATCH",
    body: JSON.stringify({ content }),
  });
}

export async function memoryAction(action: "index" | "export" | "cluster" | "decay") {
  return request<Record<string, unknown>>(`/api/memory/${action}`, { method: "POST", body: "{}" });
}

export async function listProposals(status = "draft") {
  const q = status ? `?status=${encodeURIComponent(status)}` : "";
  return request<Array<Record<string, unknown>>>(`/api/memory/proposals${q}`);
}

export async function applyProposal(proposalId: string) {
  return request<Record<string, unknown>>(`/api/memory/proposals/${proposalId}/apply`, {
    method: "POST",
    body: "{}",
  });
}

export async function dismissProposal(proposalId: string) {
  return request<Record<string, unknown>>(`/api/memory/proposals/${proposalId}/dismiss`, {
    method: "POST",
    body: "{}",
  });
}

export type KbDocument = {
  path: string;
  filename: string;
  collection: string;
  indexed_at?: number;
  mtime?: number;
  size_bytes?: number | null;
  stale?: boolean;
};

export async function kbCollections() {
  return request<Array<{ collection: string; doc_count: number }>>("/api/kb/collections?scope=kb");
}

export async function kbDocuments(collection?: string) {
  const params = new URLSearchParams({ scope: "kb" });
  if (collection) params.set("collection", collection);
  return request<KbDocument[]>(`/api/kb/documents?${params}`);
}

export async function kbUpload(paths: string[], collection: string) {
  return request<{ uploaded: string[]; errors: string[] }>("/api/kb/upload", {
    method: "POST",
    body: JSON.stringify({ paths, collection }),
  });
}

export async function kbUploadFiles(files: File[], collection: string) {
  const form = new FormData();
  form.append("collection", collection);
  for (const file of files) form.append("files", file);
  const res = await fetch(`${apiBase()}/api/kb/upload-files`, {
    method: "POST",
    body: form,
  });
  if (!res.ok) throw new Error(await res.text());
  return res.json() as Promise<{ uploaded: string[]; errors: string[] }>;
}

export async function kbRemove(relPath: string) {
  return request<{ ok: boolean }>(
    `/api/kb/documents?rel_path=${encodeURIComponent(relPath)}`,
    { method: "DELETE" }
  );
}

export async function listSchedules() {
  return request<Array<Record<string, unknown>>>("/api/schedules");
}

export async function createSchedule(body: Record<string, unknown>) {
  return request<Record<string, unknown>>("/api/schedules", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export async function deleteSchedule(id: string) {
  return request<{ ok: boolean }>(`/api/schedules/${id}`, { method: "DELETE" });
}

export async function runSchedule(id: string) {
  return request<Record<string, unknown>>(`/api/schedules/${id}/run`, { method: "POST" });
}

export async function listPlugins() {
  return request<Array<Record<string, unknown>>>("/api/plugins");
}

export async function togglePlugin(name: string, enabled: boolean) {
  return request<{ ok: boolean }>("/api/plugins/toggle", {
    method: "POST",
    body: JSON.stringify({ name, enabled }),
  });
}

export async function installPlugin(source: string) {
  return request<{ name: string }>("/api/plugins/install", {
    method: "POST",
    body: JSON.stringify({ source }),
  });
}

export type FilePreviewData = {
  kind: "text" | "binary";
  path: string;
  filename: string;
  size: number;
  modified_at: number;
  previewable?: boolean;
  content?: string;
  truncated?: boolean;
  mime?: string;
  data_url?: string;
};

export type UrlPreviewData = {
  kind: "url";
  url: string;
};

export type WorkspaceEntry = {
  name: string;
  path: string;
  kind: "file" | "dir";
  size?: number;
};

export type WorkspaceListData = {
  path: string;
  entries: WorkspaceEntry[];
};

export async function listWorkspaceFiles(path = "", showHidden = false) {
  const q = new URLSearchParams();
  if (path) q.set("path", path);
  if (showHidden) q.set("show_hidden", "true");
  const suffix = q.toString() ? `?${q}` : "";
  return request<WorkspaceListData>(`/api/workspace/list${suffix}`);
}

export async function resolveWorkspacePath(path: string) {
  const q = new URLSearchParams({ path });
  return request<{ path: string; absolute_path: string; is_file: boolean; is_dir: boolean }>(
    `/api/workspace/resolve?${q}`
  );
}

export async function previewWorkspaceFile(path: string) {
  const q = new URLSearchParams({ path });
  return request<FilePreviewData>(`/api/workspace/preview?${q}`);
}

export async function previewUrl(url: string) {
  const q = new URLSearchParams({ url });
  return request<UrlPreviewData>(`/api/workspace/preview?${q}`);
}

function syncSessionFromResponse(res: Response): string | null {
  const sessionHeader = res.headers.get("X-Session-Id");
  if (sessionHeader) {
    localStorage.setItem("orion_session_id", sessionHeader);
    return sessionHeader;
  }
  localStorage.removeItem("orion_session_id");
  return null;
}

export async function cancelChat(sessionId: string) {
  return request<{ status: string }>("/api/chat/cancel", {
    method: "POST",
    body: JSON.stringify({ session_id: sessionId }),
  });
}

export async function cancelAllSessions() {
  return request<{ status: string; count: number }>("/api/sessions/cancel-all", {
    method: "POST",
    body: JSON.stringify({}),
  });
}

export async function runTerminalCommand(command: string) {
  return request<{ success: boolean; output: string; exit_code: number }>("/api/terminal/run", {
    method: "POST",
    body: JSON.stringify({ command }),
  });
}

export async function* streamChat(
  body: {
    message: string;
    session_id?: string | null;
    model?: string | null;
    prompt_profile?: string | null;
    resume?: boolean;
    goal_mode?: boolean;
    plan_mode?: boolean;
    client_context?: ClientContextPayload | null;
    locale?: "en" | "zh";
  },
  signal?: AbortSignal
): AsyncGenerator<{ event: string; data: unknown }> {
  const res = await fetch(`${apiBase()}/api/chat/stream`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal,
  });
  if (!res.ok || !res.body) throw new Error(await res.text());

  const sessionId = syncSessionFromResponse(res);
  if (sessionId) {
    yield { event: "session", data: { session_id: sessionId } };
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const parts = buffer.split("\n\n");
    buffer = parts.pop() || "";
    for (const part of parts) {
      if (!part.trim()) continue;
      let event = "message";
      let dataStr = "";
      for (const line of part.split("\n")) {
        if (line.startsWith("event:")) event = line.slice(6).trim();
        if (line.startsWith("data:")) dataStr += line.slice(5).trim();
      }
      if (!dataStr) continue;
      try {
        yield { event, data: JSON.parse(dataStr) };
      } catch {
        yield { event, data: dataStr };
      }
    }
  }
}

export async function* streamResume(
  body: {
    session_id: string;
    approved?: boolean;
    answer?: string;
    trust_tool?: boolean;
    trust_all_commands?: boolean;
    extra_steps?: number;
  },
  signal?: AbortSignal
): AsyncGenerator<{ event: string; data: unknown }> {
  const res = await fetch(`${apiBase()}/api/chat/resume`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal,
  });
  if (!res.ok || !res.body) throw new Error(await res.text());

  const sessionId = syncSessionFromResponse(res);
  if (sessionId) {
    yield { event: "session", data: { session_id: sessionId } };
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const parts = buffer.split("\n\n");
    buffer = parts.pop() || "";
    for (const part of parts) {
      if (!part.trim()) continue;
      let event = "message";
      let dataStr = "";
      for (const line of part.split("\n")) {
        if (line.startsWith("event:")) event = line.slice(6).trim();
        if (line.startsWith("data:")) dataStr += line.slice(5).trim();
      }
      if (!dataStr) continue;
      try {
        yield { event, data: JSON.parse(dataStr) };
      } catch {
        yield { event, data: dataStr };
      }
    }
  }
}
