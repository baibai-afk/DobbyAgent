import { useEffect, useRef, useState } from "react";
import { ExternalLink } from "lucide-react";

export function WebPreview({ url }: { url: string }) {
  const webviewRef = useRef<HTMLElement>(null);
  const [failed, setFailed] = useState(false);
  const hasWebview = typeof window !== "undefined" && !!window.orionDesktop;

  useEffect(() => {
    setFailed(false);
    const el = webviewRef.current;
    if (!el || !hasWebview) return;

    const onFail = () => setFailed(true);
    el.addEventListener("did-fail-load", onFail);
    return () => el.removeEventListener("did-fail-load", onFail);
  }, [url, hasWebview]);

  const openExternal = () => {
    if (window.orionDesktop?.openExternalUrl) {
      void window.orionDesktop.openExternalUrl(url);
    } else {
      window.open(url, "_blank", "noopener,noreferrer");
    }
  };

  if (!hasWebview || failed) {
    return (
      <div className="h-full flex flex-col items-center justify-center p-6 text-center gap-4">
        <p className="text-sm text-muted leading-relaxed">
          {failed
            ? "该网页无法在应用内嵌入预览（可能被站点禁止 iframe）。"
            : "浏览器开发模式下无法内嵌网页预览。"}
        </p>
        <p className="text-xs font-mono text-foreground-muted break-all max-w-full">{url}</p>
        <button type="button" className="btn flex items-center gap-1" onClick={openExternal}>
          <ExternalLink className="w-4 h-4" />
          在系统浏览器打开
        </button>
      </div>
    );
  }

  return (
    <div className="h-full flex flex-col min-h-0">
      <webview
        ref={webviewRef as React.RefObject<HTMLElement>}
        src={url}
        className="flex-1 w-full min-h-0"
        style={{ display: "inline-flex" }}
        allowpopups="true"
      />
    </div>
  );
}
