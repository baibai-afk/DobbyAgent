/** Normalize session titles for display (sidebar + chat header). */
export function displaySessionTitle(title: string | undefined): string {
  const raw = (title || "").trim();
  if (!raw || raw.toLowerCase() === "new task" || raw.toLowerCase() === "new chat") {
    return "新建任务";
  }
  return raw;
}
