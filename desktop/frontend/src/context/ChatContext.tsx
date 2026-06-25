import { createContext, useContext, useState, ReactNode } from "react";

export type ChatMode = "auto" | "goal";

type ChatContextValue = {
  sessionId: string | null;
  setSessionId: (id: string | null) => void;
  model: string;
  setModel: (m: string) => void;
  chatMode: ChatMode;
  setChatMode: (mode: ChatMode) => void;
  planMode: boolean;
  setPlanMode: (enabled: boolean) => void;
};

const ChatContext = createContext<ChatContextValue | null>(null);

export function ChatProvider({ children }: { children: ReactNode }) {
  const [sessionId, setSessionIdState] = useState<string | null>(
    () => localStorage.getItem("orion_session_id")
  );
  const [model, setModel] = useState("");
  const [chatMode, setChatMode] = useState<ChatMode>("auto");
  const [planMode, setPlanMode] = useState(false);

  const setSessionId = (id: string | null) => {
    setSessionIdState(id);
    if (id) localStorage.setItem("orion_session_id", id);
    else localStorage.removeItem("orion_session_id");
  };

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
