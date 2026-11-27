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
            ? "This page cannot be embedded in the app (the site may block iframes)."
            : "In-browser dev mode cannot embed web previews."}
        </p>
        <p className="text-xs font-mono text-foreground-muted break-all max-w-full">{url}</p>
        <button type="button" className="btn flex items-center gap-1" onClick={openExternal}>
          <ExternalLink className="w-4 h-4" />
          Open in system browser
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
