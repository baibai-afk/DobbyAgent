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
    const base = apiBase() || "(未配置 API 地址)";
    throw new Error(
      `无法连接 Desktop API（${base}）。请确认已运行 agent desktop serve 或 npm run dev。${e instanceof Error ? ` ${e.message}` : ""}`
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
  if (!trimmed) return "请输入 skill-id";
  if (!SKILL_ID_PATTERN.test(trimmed)) {
    return "skill-id 仅支持小写字母、数字、连字符与下划线，且须以字母或数字开头";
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
  kind: "approval" | "ask_user" | "skill_proposal";
  tool?: string;
  arguments?: Record<string, unknown>;
  question?: string;
  warning?: string | null;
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

export type TestModelResult = {
  ok: boolean;
  model: string;
  reply?: string;
  error?: string;
};

export async function testModel(body: {
  model: string;
  api_base?: string;
  api_key?: string;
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

export async function* streamChat(
  body: {
    message: string;
    session_id?: string | null;
    model?: string | null;
    prompt_profile?: string | null;
    resume?: boolean;
    goal_mode?: boolean;
    plan_mode?: boolean;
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
