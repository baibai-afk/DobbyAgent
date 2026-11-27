import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { AgentEvent, runTerminalCommand } from "../api/client";

export type TerminalLine = {
  id: string;
  source: "agent" | "user";
  tool?: string;
  command?: string;
  text: string;
  exitCode?: number;
  success?: boolean;
  timestamp: number;
};

type TerminalContextValue = {
  open: boolean;
  setOpen: (open: boolean) => void;
  toggleOpen: () => void;
  lines: TerminalLine[];
  clear: () => void;
  appendAgentEvent: (ev: AgentEvent) => void;
  runCommand: (command: string) => Promise<TerminalLine>;
  lastFailed: TerminalLine | null;
};

const STORAGE_KEY = "orion_terminal_open_v1";
const MAX_LINES = 400;
const SHELL_TOOLS = new Set(["run_command", "run_python"]);

const TerminalContext = createContext<TerminalContextValue | null>(null);

function nextId(): string {
  return `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
}

function parseArguments(raw: unknown): Record<string, unknown> {
  if (typeof raw === "string") {
    try {
      const parsed = JSON.parse(raw) as unknown;
      return typeof parsed === "object" && parsed !== null ? (parsed as Record<string, unknown>) : {};
    } catch {
      return {};
    }
  }
  if (typeof raw === "object" && raw !== null) {
    return raw as Record<string, unknown>;
  }
  return {};
}

function shellToolFromEvent(ev: AgentEvent): string | null {
  if (ev.type === "tool_call" && SHELL_TOOLS.has(ev.content)) {
    return ev.content;
  }
  const tool = String(ev.metadata?.tool || "");
  return SHELL_TOOLS.has(tool) ? tool : null;
}

function describeShellInvocation(tool: string, args: Record<string, unknown>): string {
  if (tool === "run_command") {
    return typeof args.command === "string" ? args.command.trim() : "";
  }
  if (tool === "run_python") {
    const path = typeof args.path === "string" ? args.path.trim() : "";
    if (path) return `python ${path}`;
    const code = typeof args.code === "string" ? args.code.trim() : "";
    if (code) {
      const compact = code.replace(/\s+/g, " ");
      return compact.length > 96 ? `python -c ${compact.slice(0, 93)}...` : `python -c ${compact}`;
    }
  }
  return "";
}

export function TerminalProvider({ children }: { children: ReactNode }) {
  const [open, setOpenState] = useState(() => {
    try {
      return localStorage.getItem(STORAGE_KEY) === "1";
    } catch {
      return false;
    }
  });
  const [lines, setLines] = useState<TerminalLine[]>([]);
  const agentToolRef = useRef<string | null>(null);
  const agentCommandRef = useRef<string | null>(null);
  const agentBufferRef = useRef<string>("");

  useEffect(() => {
    try {
      localStorage.setItem(STORAGE_KEY, open ? "1" : "0");
    } catch {
      /* ignore */
    }
  }, [open]);

  const pushLine = useCallback((line: TerminalLine) => {
    setLines((prev) => [...prev.slice(-(MAX_LINES - 1)), line]);
  }, []);

  const upsertAgentOutput = useCallback((text: string, finalize?: { exitCode: number; success: boolean }) => {
    setLines((prev) => {
      const last = prev[prev.length - 1];
      if (last && last.source === "agent" && last.exitCode === undefined) {
        const updated: TerminalLine = {
          ...last,
          text,
          ...(finalize
            ? { exitCode: finalize.exitCode, success: finalize.success }
            : {}),
        };
        return [...prev.slice(0, -1), updated];
      }
      return [
        ...prev.slice(-(MAX_LINES - 1)),
        {
          id: nextId(),
          source: "agent",
          tool: agentToolRef.current || undefined,
          command: agentCommandRef.current || undefined,
          text,
          ...(finalize
            ? { exitCode: finalize.exitCode, success: finalize.success }
            : {}),
          timestamp: Date.now(),
        },
      ];
    });
  }, []);

  const setOpen = useCallback((value: boolean) => {
    setOpenState(value);
  }, []);

  const toggleOpen = useCallback(() => {
    setOpenState((v) => !v);
  }, []);

  const clear = useCallback(() => {
    setLines([]);
    agentToolRef.current = null;
    agentCommandRef.current = null;
    agentBufferRef.current = "";
  }, []);

  const appendAgentEvent = useCallback(
    (ev: AgentEvent) => {
      const tool = shellToolFromEvent(ev);
      if (!tool) return;

      const meta = ev.metadata || {};

      if (ev.type === "tool_call") {
        const args = parseArguments(meta.arguments);
        const command = describeShellInvocation(tool, args);
        agentToolRef.current = tool;
        agentCommandRef.current = command || tool;
        agentBufferRef.current = "";
        if (command) {
          pushLine({
            id: nextId(),
            source: "agent",
            tool,
            command,
            text: `$ ${command}\n`,
            timestamp: Date.now(),
          });
        }
        return;
      }

      if (ev.type === "tool_output") {
        agentBufferRef.current += ev.content;
        upsertAgentOutput(agentBufferRef.current);
        return;
      }

      if (ev.type === "tool_result") {
        const success = meta.success !== false;
        const exitMatch = ev.content.match(/\[exit_code\]\s*(-?\d+)/);
        const exitCode = exitMatch ? Number(exitMatch[1]) : success ? 0 : 1;
        const body = (agentBufferRef.current || ev.content).trim();
        upsertAgentOutput(body, { exitCode, success });
        agentToolRef.current = null;
        agentCommandRef.current = null;
        agentBufferRef.current = "";
      }
    },
    [pushLine, upsertAgentOutput]
  );

  const runCommand = useCallback(
    async (command: string) => {
      const trimmed = command.trim();
      if (!trimmed) {
        throw new Error("Enter a command");
      }
      pushLine({
        id: nextId(),
        source: "user",
        tool: "run_command",
        command: trimmed,
        text: `$ ${trimmed}\n`,
        timestamp: Date.now(),
      });
      const result = await runTerminalCommand(trimmed);
      const line: TerminalLine = {
        id: nextId(),
        source: "user",
        tool: "run_command",
        command: trimmed,
        text: result.output || "(no output)",
        exitCode: result.exit_code,
        success: result.success,
        timestamp: Date.now(),
      };
      pushLine(line);
      return line;
    },
    [pushLine]
  );

  const lastFailed = useMemo(() => {
    for (let i = lines.length - 1; i >= 0; i -= 1) {
      const line = lines[i];
      if (line.exitCode !== undefined && line.success === false) {
        return line;
      }
    }
    return null;
  }, [lines]);

  return (
    <TerminalContext.Provider
      value={{
        open,
        setOpen,
        toggleOpen,
        lines,
        clear,
        appendAgentEvent,
        runCommand,
        lastFailed,
      }}
    >
      {children}
    </TerminalContext.Provider>
  );
}

export function useTerminal() {
  const ctx = useContext(TerminalContext);
  if (!ctx) throw new Error("useTerminal must be used within TerminalProvider");
  return ctx;
}
