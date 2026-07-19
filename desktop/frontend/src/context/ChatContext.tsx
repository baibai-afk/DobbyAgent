import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useState,
  type Dispatch,
  type ReactNode,
  type SetStateAction,
} from "react";
import type { ChatItem } from "../lib/chatTypes";

export type ChatMode = "auto" | "goal";

export const PENDING_SESSION = "__pending__";

function sessionKey(sessionId: string | null): string {
  return sessionId ?? PENDING_SESSION;
}

function planModeStorageKey(sessionId: string | null): string {
  return `orion_plan_mode_${sessionId ?? PENDING_SESSION}`;
}

type ChatContextValue = {
  sessionId: string | null;
  setSessionId: (id: string | null) => void;
  model: string;
  setModel: (m: string) => void;
  chatMode: ChatMode;
  setChatMode: (mode: ChatMode) => void;
  planMode: boolean;
  setPlanMode: (enabled: boolean) => void;
  messages: ChatItem[];
  setMessages: Dispatch<SetStateAction<ChatItem[]>>;
  setMessagesForSession: (
    targetSessionId: string | null,
    updater: SetStateAction<ChatItem[]>
  ) => void;
  migratePendingMessages: (toSessionId: string) => void;
  clearSessionMessages: (id: string | null) => void;
  sessionsEpoch: number;
  bumpSessions: () => void;
};

const ChatContext = createContext<ChatContextValue | null>(null);

export function ChatProvider({ children }: { children: ReactNode }) {
  const [sessionId, setSessionIdState] = useState<string | null>(() => {
    try {
      return localStorage.getItem("orion_session_id");
    } catch {
      return null;
    }
  });
  const [model, setModel] = useState("");
  const [chatMode, setChatMode] = useState<ChatMode>("auto");
  const [planMode, setPlanModeState] = useState(false);
  const [messagesBySession, setMessagesBySession] = useState<Record<string, ChatItem[]>>({});
  const [sessionsEpoch, setSessionsEpoch] = useState(0);

  useEffect(() => {
    const stored = sessionId;
    if (!stored) return;
    let cancelled = false;
    import("../api/client")
      .then(({ getSessionDetail }) => getSessionDetail(stored))
      .then(() => {
        /* valid */
      })
      .catch(() => {
        if (cancelled) return;
        setSessionIdState(null);
        try {
          localStorage.removeItem("orion_session_id");
        } catch {
          /* ignore */
        }
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const setPlanMode = useCallback(
    (enabled: boolean) => {
      setPlanModeState(enabled);
      sessionStorage.setItem(planModeStorageKey(sessionId), enabled ? "1" : "0");
    },
    [sessionId]
  );

  useEffect(() => {
    const stored = sessionStorage.getItem(planModeStorageKey(sessionId));
    setPlanModeState(stored === "1");
  }, [sessionId]);

  const setSessionId = (id: string | null) => {
    setSessionIdState(id);
    if (id) localStorage.setItem("orion_session_id", id);
    else localStorage.removeItem("orion_session_id");
  };

  const messages = messagesBySession[sessionKey(sessionId)] ?? [];

  const setMessages = useCallback(
    (updater: SetStateAction<ChatItem[]>) => {
      const key = sessionKey(sessionId);
      setMessagesBySession((prev) => {
        const current = prev[key] ?? [];
        const next = typeof updater === "function" ? updater(current) : updater;
        return { ...prev, [key]: next };
      });
    },
    [sessionId]
  );

  const setMessagesForSession = useCallback(
    (targetSessionId: string | null, updater: SetStateAction<ChatItem[]>) => {
      const key = sessionKey(targetSessionId);
      setMessagesBySession((prev) => {
        const current = prev[key] ?? [];
        const next = typeof updater === "function" ? updater(current) : updater;
        return { ...prev, [key]: next };
      });
    },
    []
  );

  const migratePendingMessages = useCallback((toSessionId: string) => {
    setMessagesBySession((prev) => {
      const pending = prev[PENDING_SESSION];
      if (!pending?.length) return prev;
      const existing = prev[toSessionId] ?? [];
      const { [PENDING_SESSION]: _removed, ...rest } = prev;
      return {
        ...rest,
        [toSessionId]: existing.length ? existing : pending,
      };
    });
  }, []);

  const clearSessionMessages = useCallback((id: string | null) => {
    const key = sessionKey(id);
    setMessagesBySession((prev) => {
      if (!(key in prev)) return prev;
      const next = { ...prev };
      delete next[key];
      return next;
    });
  }, []);

  const bumpSessions = useCallback(() => {
    setSessionsEpoch((n) => n + 1);
  }, []);

  return (
    <ChatContext.Provider
      value={{
        sessionId,
        setSessionId,
        model,
        setModel,
        chatMode,
        setChatMode,
        planMode,
        setPlanMode,
        messages,
        setMessages,
        setMessagesForSession,
        migratePendingMessages,
        clearSessionMessages,
        sessionsEpoch,
        bumpSessions,
      }}
    >
      {children}
    </ChatContext.Provider>
  );
}

export function useChatContext() {
  const ctx = useContext(ChatContext);
  if (!ctx) throw new Error("ChatProvider required");
  return ctx;
}
