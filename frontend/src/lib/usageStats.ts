import type { AgentEvent } from "../api/client";
import type { ChatItem } from "./chatTypes";

export type UsageTotals = {
  promptTokens: number;
  completionTokens: number;
  totalTokens: number;
  cost: number;
  calls: number;
};

export type UsageStats = {
  /** Whole-session totals. */
  total: UsageTotals;
  /** Totals for the current turn (everything after the last user message). */
  currentTurn: UsageTotals;
  hasData: boolean;
};

function emptyTotals(): UsageTotals {
  return { promptTokens: 0, completionTokens: 0, totalTokens: 0, cost: 0, calls: 0 };
}

function num(value: unknown): number {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : 0;
}

function addUsage(acc: UsageTotals, ev: AgentEvent): void {
  const meta = ev.metadata ?? {};
  const prompt = num(meta.prompt_tokens);
  const completion = num(meta.completion_tokens);
  const total = num(meta.total_tokens) || prompt + completion;
  acc.promptTokens += prompt;
  acc.completionTokens += completion;
  acc.totalTokens += total;
  acc.cost += num(meta.cost);
  acc.calls += 1;
}

/** Compact token display: 932 / 12.4k / 3.21M */
export function formatTokens(count: number): string {
  if (!count) return "0";
  if (count < 1000) return String(Math.round(count));
  if (count < 10_000) return `${(count / 1000).toFixed(1)}k`;
  if (count < 1_000_000) return `${Math.round(count / 1000)}k`;
  return `${(count / 1_000_000).toFixed(2)}M`;
}

/** Cost is reported by the provider in USD. */
export function formatCost(cost: number): string {
  if (!cost) return "$0";
  if (cost < 0.0001) return "<$0.0001";
  if (cost < 0.01) return `$${cost.toFixed(4)}`;
  if (cost < 1) return `$${cost.toFixed(3)}`;
  return `$${cost.toFixed(2)}`;
}

export function deriveUsageStats(items: ChatItem[]): UsageStats {
  const total = emptyTotals();
  const turn = emptyTotals();

  let lastUserIdx = -1;
  for (let i = items.length - 1; i >= 0; i -= 1) {
    if (items[i].kind === "user") {
      lastUserIdx = i;
      break;
    }
  }

  for (let i = 0; i < items.length; i += 1) {
    const item = items[i];
    if (item.kind !== "agent" || item.event.type !== "usage") continue;
    addUsage(total, item.event);
    if (i > lastUserIdx) addUsage(turn, item.event);
  }

  return { total, currentTurn: turn, hasData: total.calls > 0 };
}
