import type { ChatItem } from "../../lib/chatTypes";
import { shouldSkipAgentEvent } from "./timeline";

export const SCROLL_BOTTOM_THRESHOLD = 120;

/** Signature of visible timeline tail — ignores hidden events (plan_progress, plan, etc.). */
export function visibleStreamScrollKey(items: ChatItem[]): string {
  let key = "";
  for (const item of items) {
    if (item.kind === "user") {
      key = `u:${item.id}:${item.content.length}`;
      continue;
    }
    if (shouldSkipAgentEvent(item.event)) continue;
    key = `a:${item.id}:${item.event.type}:${String(item.event.content ?? "").length}`;
  }
  return key;
}

export function scrollToBottom(el: HTMLDivElement, behavior: ScrollBehavior = "auto") {
  if (behavior === "auto") {
    el.scrollTop = el.scrollHeight;
    return;
  }
  el.scrollTo({ top: el.scrollHeight, behavior });
}

export function lastVisibleAgentItem(items: ChatItem[]): ChatItem | null {
  for (let i = items.length - 1; i >= 0; i -= 1) {
    const item = items[i];
    if (item.kind === "agent" && !shouldSkipAgentEvent(item.event)) return item;
  }
  return null;
}

export function shouldShowActivityPulse(items: ChatItem[], streamBusy: boolean): boolean {
  if (!streamBusy || !items.length) return false;
  const last = lastVisibleAgentItem(items);
  if (last?.kind !== "agent") return true;
  if (last.event.type === "thought_delta" && String(last.event.content || "").trim()) {
    return false;
  }
  if (last.event.type === "thought" && String(last.event.content || "").trim()) {
    return false;
  }
  return true;
}

export function buildAgentTimestamps(items: ChatItem[]): Map<string, number> {
  const times = new Map<string, number>();
  for (const item of items) {
    if (item.kind === "agent") {
      times.set(item.id, item.at);
    }
  }
  return times;
}

export function agentDurationMs(
  id: string,
  items: ChatItem[],
  times: Map<string, number>,
  streamBusy: boolean
): number | undefined {
  const start = times.get(id);
  if (start === undefined) return undefined;
  let end: number | undefined;
  let seen = false;
  for (const item of items) {
    if (item.kind !== "agent" || shouldSkipAgentEvent(item.event)) continue;
    if (item.id === id) {
      seen = true;
      continue;
    }
    if (seen) {
      end = item.at;
      break;
    }
  }
  if (end === undefined) {
    if (streamBusy) return undefined;
    end = start;
  }
  return Math.max(0, end - start);
}
