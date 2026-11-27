import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { attachToSession, createDraftSession, kbCollections } from "../api/client";
import { useChatContext } from "../context/ChatContext";
import {
  buildContextPrompt,
  contextSessionTitle,
  splitContextPaths,
  type ContextLaunchPayload,
} from "../lib/contextLaunch";

type UseContextLaunchOptions = {
  setInput: (value: string) => void;
  setAttachMsg: (msg: string, tone?: "neutral" | "success" | "error") => void;
};

export function useContextLaunch({ setInput, setAttachMsg }: UseContextLaunchOptions) {
  const navigate = useNavigate();
  const { setSessionId, bumpSessions, clearSessionMessages, setPlanMode } = useChatContext();
  const [kbPick, setKbPick] = useState<ContextLaunchPayload | null>(null);
  const [kbOptions, setKbOptions] = useState<string[]>([]);
  const handlingRef = useRef(false);

  const applyPayload = useCallback(
    async (payload: ContextLaunchPayload, kbCollection?: string) => {
      if (handlingRef.current) return;
      handlingRef.current = true;
      try {
        navigate("/");
        clearSessionMessages(null);
        setPlanMode(false);

        const merged: ContextLaunchPayload = {
          ...payload,
          kbCollection: kbCollection || payload.kbCollection,
        };
        if (merged.action === "kb_pick" && !merged.kbCollection) {
          setKbPick(merged);
          try {
            const rows = await kbCollections();
            setKbOptions(rows.map((r) => r.collection));
          } catch {
            setKbOptions(["default"]);
          }
          return;
        }

        const title = contextSessionTitle(merged);
        const row = await createDraftSession(title);
        setSessionId(row.session_id);
        bumpSessions();

        const { filePaths } = splitContextPaths(merged.paths);
        if (filePaths.length) {
          try {
            await attachToSession(row.session_id, filePaths);
            setAttachMsg(`Attached ${filePaths.length} file(s)`, "success");
          } catch (e) {
            setAttachMsg(String(e), "error");
          }
        }

        setInput(buildContextPrompt(merged));
      } finally {
        handlingRef.current = false;
      }
    },
    [
      bumpSessions,
      clearSessionMessages,
      navigate,
      setAttachMsg,
      setInput,
      setPlanMode,
      setSessionId,
    ]
  );

  const confirmKbPick = useCallback(
    (collection: string) => {
      if (!kbPick) return;
      const next = { ...kbPick, action: "kb", kbCollection: collection };
      setKbPick(null);
      void applyPayload(next, collection);
    },
    [applyPayload, kbPick]
  );

  const cancelKbPick = useCallback(() => setKbPick(null), []);

  useEffect(() => {
    if (!window.orionDesktop?.onContextLaunch) return;
    const off = window.orionDesktop.onContextLaunch((payload) => {
      void applyPayload(payload);
    });
    void window.orionDesktop.getPendingContextLaunch?.().then(async (items) => {
      for (const item of items) {
        await applyPayload(item);
      }
    });
    return off;
  }, [applyPayload]);

  return { kbPick, kbOptions, confirmKbPick, cancelKbPick };
}
