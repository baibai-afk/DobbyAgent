import { useEffect, useRef, useState } from "react";
import { Send, X } from "lucide-react";
import { useChatContext } from "../context/ChatContext";
import { useChatStream } from "../context/ChatStreamContext";
import { useNavigate } from "react-router-dom";
import { useI18n } from "../context/LocaleContext";

type QuickInputOverlayProps = {
  open: boolean;
  initialValue?: string;
  onClose: () => void;
};

export function QuickInputOverlay({ open, initialValue = "", onClose }: QuickInputOverlayProps) {
  const { t } = useI18n();
  const [value, setValue] = useState(initialValue);
  const { sessionId, model, chatMode, planMode, setSessionId, migratePendingMessages, bumpSessions } =
    useChatContext();
  const { sendMessage, busy } = useChatStream();
  const navigate = useNavigate();
  const inputRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    if (!open) return;
    setValue(initialValue);
    window.setTimeout(() => inputRef.current?.focus(), 0);
  }, [open, initialValue]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;

  const submit = async () => {
    const message = value.trim();
    if (!message || busy) return;
    onClose();
    if (window.location.hash !== "#/") {
      navigate("/");
    }
    await sendMessage({
      message,
      sessionId,
      model,
      goalMode: chatMode === "goal",
      planMode,
      ensureSession: async () => {
        const { createDraftSession } = await import("../api/client");
        const created = await createDraftSession("Quick command");
        setSessionId(created.session_id);
        migratePendingMessages(created.session_id);
        bumpSessions();
        return created.session_id;
      },
    });
  };

  return (
    <div className="quick-input-overlay" onClick={onClose}>
      <div className="quick-input-card" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-center justify-between mb-3">
          <p className="text-sm font-medium">{t("quickInput.title")}</p>
          <button type="button" className="icon-btn" onClick={onClose} title={t("common.close")}>
            <X className="w-4 h-4" />
          </button>
        </div>
        <textarea
          ref={inputRef}
          className="quick-input-textarea"
          rows={4}
          placeholder={t("quickInput.placeholder")}
          value={value}
          onChange={(e) => setValue(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              void submit();
            }
          }}
        />
        <div className="flex justify-end mt-3">
          <button type="button" className="btn-sm btn-primary flex items-center gap-1" disabled={busy} onClick={() => void submit()}>
            <Send className="w-3 h-3" />
            Send
          </button>
        </div>
      </div>
    </div>
  );
}
