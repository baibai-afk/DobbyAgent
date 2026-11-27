import { useCallback, useEffect, useState } from "react";
import { cancelAllSessions } from "../api/client";
import { useChatStream } from "../context/ChatStreamContext";
import { useClipboardCapture } from "../context/ClipboardCaptureContext";

type GlobalShortcutPayload = {
  action: string;
  payload?: {
    text?: string | null;
    paused?: boolean;
  };
};

type UseGlobalShortcutsOptions = {
  onQuickInput: (initial?: string) => void;
};

export function useGlobalShortcuts({ onQuickInput }: UseGlobalShortcutsOptions) {
  const { cancelActive } = useChatStream();
  const { refreshConfig } = useClipboardCapture();
  const [banner, setBanner] = useState<string | null>(null);

  const showBanner = useCallback((msg: string) => {
    setBanner(msg);
    window.setTimeout(() => setBanner(null), 2500);
  }, []);

  useEffect(() => {
    const desktop = window.orionDesktop;
    if (!desktop?.onGlobalShortcut) return;
    return desktop.onGlobalShortcut((event: GlobalShortcutPayload) => {
      if (event.action === "quick_input") {
        onQuickInput();
        return;
      }
      if (event.action === "capture_selection") {
        const text = event.payload?.text?.trim();
        if (!text) {
          showBanner("No selected text captured");
          return;
        }
        onQuickInput(`Please analyze the following:\n\n${text.slice(0, 8000)}`);
        return;
      }
      if (event.action === "pause_all") {
        void (async () => {
          try {
            await cancelAllSessions();
            await cancelActive(null);
            showBanner("All automation tasks paused");
          } catch (e) {
            showBanner(String(e));
          }
        })();
        return;
      }
      if (event.action === "toggle_clipboard") {
        void (async () => {
          await refreshConfig();
          const paused = event.payload?.paused;
          showBanner(
            typeof paused === "boolean" && paused
              ? "Clipboard monitoring disabled"
              : "Clipboard monitoring enabled"
          );
        })();
      }
    });
  }, [cancelActive, onQuickInput, refreshConfig, showBanner]);

  return { banner };
}
