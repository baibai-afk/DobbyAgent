import type { ChatItem } from "./chatTypes";

const THIN_FINAL_MAX = 160;

/** Collect thought/thought_delta text in the current turn (after last user, before index). */
export function turnThoughtBeforeIndex(items: ChatItem[], beforeIndex: number): string {
  let lastUserIdx = -1;
  for (let i = beforeIndex - 1; i >= 0; i -= 1) {
    if (items[i].kind === "user") {
      lastUserIdx = i;
      break;
    }
  }
  const parts: string[] = [];
  for (let i = lastUserIdx + 1; i < beforeIndex; i += 1) {
    const item = items[i];
    if (item.kind !== "agent") continue;
    const t = item.event.type;
    if (t === "thought" || t === "thought_delta") {
      parts.push(String(item.event.content ?? ""));
    }
  }
  return parts.join("").trim();
}

export function shouldPromoteThoughtToFinal(finalContent: string, thoughtContent: string): boolean {
  const f = finalContent.trim();
  const t = thoughtContent.trim();
  if (!t || t.length < 40) return false;
  if (f.length >= THIN_FINAL_MAX && f.length >= t.length * 0.55) return false;
  if (f && t.includes(f) && t.length > f.length + 24) return true;
  if (f.length < 80 && t.length > f.length * 2) return true;
  if (!f && t.length >= 40) return true;
  return false;
}

export function mergeFinalWithTurnThought(finalContent: string, thoughtContent: string): string {
  if (!shouldPromoteThoughtToFinal(finalContent, thoughtContent)) {
    return finalContent.trim();
  }
  return thoughtContent.trim();
}

export function turnHasFinal(items: ChatItem[], fromIndex: number): boolean {
  for (let i = fromIndex + 1; i < items.length; i += 1) {
    const item = items[i];
    if (item.kind === "user") break;
    if (item.kind === "agent" && item.event.type === "final") return true;
  }
  return false;
}
