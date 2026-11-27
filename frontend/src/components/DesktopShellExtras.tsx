import { useCallback, useState } from "react";
import { QuickInputOverlay } from "../components/QuickInputOverlay";
import { useGlobalShortcuts } from "../hooks/useGlobalShortcuts";

export function DesktopShellExtras() {
  const [quickOpen, setQuickOpen] = useState(false);
  const [quickInitial, setQuickInitial] = useState("");

  const openQuickInput = useCallback((initial?: string) => {
    setQuickInitial(initial || "");
    setQuickOpen(true);
  }, []);

  const { banner } = useGlobalShortcuts({ onQuickInput: openQuickInput });

  if (!window.orionDesktop) return null;

  return (
    <>
      <QuickInputOverlay
        open={quickOpen}
        initialValue={quickInitial}
        onClose={() => setQuickOpen(false)}
      />
      {banner && <div className="global-shortcut-banner">{banner}</div>}
    </>
  );
}
