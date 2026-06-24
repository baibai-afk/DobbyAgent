import { createContext, useContext, useState, ReactNode } from "react";

export type ChatMode = "auto" | "goal";

type ChatContextValue = {
  sessionId: string | null;
  setSessionId: (id: string | null) => void;
  model: string;
  setModel: (m: string) => void;
  chatMode: ChatMode;
  setChatMode: (mode: ChatMode) => void;
};

const ChatContext = createContext<ChatContextValue | null>(null);

function loadChatMode(): ChatMode {
  const stored = localStorage.getItem("orion_chat_mode");
  return stored === "goal" ? "goal" : "auto";
}

export function ChatProvider({ children }: { children: ReactNode }) {
  const [sessionId, setSessionIdState] = useState<string | null>(
    () => localStorage.getItem("orion_session_id")
  );
  const [model, setModel] = useState("");
  const [chatMode, setChatModeState] = useState<ChatMode>(loadChatMode);

  const setSessionId = (id: string | null) => {
    setSessionIdState(id);
    if (id) localStorage.setItem("orion_session_id", id);
    else localStorage.removeItem("orion_session_id");
  };

  const setChatMode = (mode: ChatMode) => {
    setChatModeState(mode);
    localStorage.setItem("orion_chat_mode", mode);
  };

  return (
    <ChatContext.Provider value={{ sessionId, setSessionId, model, setModel, chatMode, setChatMode }}>
      {children}
    </ChatContext.Provider>
  );
}

export function useChatContext() {
  const ctx = useContext(ChatContext);
  if (!ctx) throw new Error("ChatProvider required");
  return ctx;
}
