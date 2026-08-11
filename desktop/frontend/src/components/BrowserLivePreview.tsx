import { useCallback, useEffect, useRef, useState } from "react";
import { MousePointer2 } from "lucide-react";
import {
  BrowserLiveState,
  browserClick,
  browserNavigate,
  browserTypeText,
  getBrowserState,
} from "../api/client";

type Props = {
  sessionId: string;
  refreshKey?: number;
};

export function BrowserLivePreview({ sessionId, refreshKey = 0 }: Props) {
  const [state, setState] = useState<BrowserLiveState | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [urlInput, setUrlInput] = useState("");
  const [typeInput, setTypeInput] = useState("");
  const [busy, setBusy] = useState(false);
  const imgRef = useRef<HTMLImageElement>(null);

  const applyState = useCallback((next: BrowserLiveState) => {
    setState(next);
    if (next.url) setUrlInput(next.url);
    setError("");
  }, []);

  const load = useCallback(
    async (refresh = false) => {
      try {
        const data = await getBrowserState(sessionId, refresh);
        applyState(data);
        if (!data.active) {
          setError("Agent 尚未打开浏览器会话。请先让 Agent 执行 browser_navigate。");
        }
      } catch (e) {
        setError(String(e));
      } finally {
        setLoading(false);
      }
    },
    [applyState, sessionId]
  );

  useEffect(() => {
    setLoading(true);
    void load(true);
  }, [sessionId, refreshKey, load]);

  useEffect(() => {
    const id = window.setInterval(() => void load(false), 2000);
    return () => window.clearInterval(id);
  }, [load]);

  const runAction = async (fn: () => Promise<BrowserLiveState>) => {
    setBusy(true);
    setError("");
    try {
      applyState(await fn());
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(false);
    }
  };

  const onImageClick = (ev: React.MouseEvent<HTMLImageElement>) => {
    if (!state?.active || busy) return;
    const img = imgRef.current;
    if (!img) return;
    const rect = img.getBoundingClientRect();
    const x = (ev.clientX - rect.left) / rect.width;
    const y = (ev.clientY - rect.top) / rect.height;
    if (x < 0 || x > 1 || y < 0 || y > 1) return;
    void runAction(() => browserClick(sessionId, x, y, true));
  };

  const screenshotSrc = state?.screenshot
    ? `data:image/png;base64,${state.screenshot}`
    : null;

  return (
    <div className="h-full flex flex-col min-h-0">
      <div className="px-3 py-2 border-b border-border space-y-2 shrink-0">
        <form
          className="flex gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            const url = urlInput.trim();
            if (!url) return;
            void runAction(() => browserNavigate(sessionId, url));
          }}
        >
          <input
            className="input flex-1 text-xs font-mono"
            value={urlInput}
            onChange={(e) => setUrlInput(e.target.value)}
            placeholder="https://..."
            disabled={busy}
          />
          <button type="submit" className="btn text-xs shrink-0" disabled={busy || !urlInput.trim()}>
            前往
          </button>
        </form>
        <form
          className="flex gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            const text = typeInput.trim();
            if (!text) return;
            void runAction(() => browserTypeText(sessionId, text));
            setTypeInput("");
          }}
        >
          <input
            className="input flex-1 text-xs"
            value={typeInput}
            onChange={(e) => setTypeInput(e.target.value)}
            placeholder="输入文字到当前焦点元素"
            disabled={busy}
          />
          <button type="submit" className="btn text-xs shrink-0" disabled={busy || !typeInput.trim()}>
            输入
          </button>
        </form>
        <p className="text-[11px] text-muted flex items-center gap-1">
          <MousePointer2 className="w-3 h-3" />
          点击截图可在 Agent 浏览器中操作；与 Agent 共用同一会话
        </p>
      </div>

      <div className="flex-1 min-h-0 overflow-auto bg-background p-2">
        {loading && !screenshotSrc && <p className="text-sm text-muted p-2">加载浏览器画面…</p>}
        {error && <p className="text-sm text-red-600 whitespace-pre-wrap p-2">{error}</p>}
        {screenshotSrc ? (
          <img
            ref={imgRef}
            src={screenshotSrc}
            alt={state?.title || "Browser preview"}
            className="w-full h-auto border border-border rounded cursor-crosshair select-none"
            onClick={onImageClick}
            title="点击此处在 Agent 浏览器中点击"
          />
        ) : (
          !loading &&
          !error && (
            <p className="text-sm text-muted p-4 text-center">等待 Agent 打开网页…</p>
          )
        )}
      </div>

      {state?.title && (
        <div className="px-3 py-1.5 border-t border-border text-[11px] text-muted truncate shrink-0">
          {state.title}
        </div>
      )}
    </div>
  );
}
