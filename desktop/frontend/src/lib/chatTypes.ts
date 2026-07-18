import type { AgentEvent } from "../api/client";

export type ChatItem =
  | { kind: "user"; id: string; content: string; at: number }
  | { kind: "agent"; id: string; event: AgentEvent; at: number };
