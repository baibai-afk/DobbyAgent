const PLACEHOLDER_SESSION_TITLES = new Set([
  "",
  "new task",
  "new chat",
  "untitled",
  "新建任务",
  "新任务",
  "新对话",
  "未命名",
]);

/** Match backend `agent.memory.PLACEHOLDER_TITLES` for display and search. */
export function isPlaceholderSessionTitle(title: string | undefined): boolean {
  if (title == null) return true;
  return PLACEHOLDER_SESSION_TITLES.has(title.trim().toLowerCase());
}

/** Normalize session titles for display (sidebar + chat header). */
export function displaySessionTitle(title: string | undefined, fallback = "New Task"): string {
  const raw = (title || "").trim();
  if (!raw || isPlaceholderSessionTitle(raw)) return fallback;
  return raw;
}
