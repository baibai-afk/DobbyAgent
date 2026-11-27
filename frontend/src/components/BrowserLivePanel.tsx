import { useCallback, useEffect, useRef, useState } from "react";
import { BrowserLiveState, getBrowserState } from "../api/client";
import { useI18n } from "../context/LocaleContext";

type BrowserLivePanelProps = {
  sessionId: string;
  polling: boolean;
  refreshKey: number;
};

export function BrowserLivePanel({ sessionId, polling, refreshKey }: BrowserLivePanelProps) {
  const { t } = useI18n();
  const [state, setState] = useState<BrowserLiveState | null>(null);
  const [error, setError] = useState("");
  const imgRef = useRef<HTMLImageElement>(null);

  const load = useCallback(
    async (refresh = false) => {
      try {
        const next = await getBrowserState(sessionId, refresh);
        setState(next);
        if (!next.active) {
          setError("Browser session is not active. Live screenshots appear after Agent calls browser_navigate.");
        } else {
          setError("");
        }
      } catch (e) {
        setError(String(e));
      }
    },
    [sessionId]
  );

  useEffect(() => {
    void load(true);
  }, [sessionId, refreshKey, load]);

  useEffect(() => {
    if (!sessionId) return;
    const intervalMs = polling ? 1500 : 3000;
    const id = window.setInterval(() => void load(polling), intervalMs);
    return () => window.clearInterval(id);
  }, [sessionId, polling, load]);

  if (error && !state?.active) {
    return (
      <div className="h-full flex flex-col items-center justify-center p-6 text-center gap-3">
        <p className="text-sm text-muted leading-relaxed">{error}</p>
        {state?.url && (
          <p className="text-xs font-mono text-foreground-muted break-all max-w-full">{state.url}</p>
        )}
      </div>
    );
  }

  const screenshot = state?.screenshot;
  const title = state?.title || "Live Browser";
  const url = state?.url || "";

  return (
    <div className="h-full flex flex-col min-h-0">
      <div className="shrink-0 px-3 py-2 border-b border-border text-[11px] text-muted truncate">
        <div className="font-medium text-foreground-muted truncate" title={title}>
          {title}
        </div>
        {url && (
          <div className="font-mono truncate mt-0.5" title={url}>
            {url}
          </div>
        )}
      </div>
      <div className="flex-1 min-h-0 overflow-hidden bg-card-elevated flex flex-col">
        {screenshot ? (
          <img
            ref={imgRef}
            src={`data:image/png;base64,${screenshot}`}
            alt={title}
            className="w-full h-full min-h-[240px] object-contain object-top rounded-none"
          />
        ) : (
          <p className="text-sm text-muted p-4 m-auto">{t("preview.browserWaiting")}</p>
        )}
      </div>
    </div>
  );
}
