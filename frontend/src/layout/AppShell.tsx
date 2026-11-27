import { Outlet, useLocation } from "react-router-dom";
import { Sidebar } from "./Sidebar";
import { ClipboardCaptureProvider } from "../context/ClipboardCaptureContext";
import { ClipboardCaptureToast } from "../components/ClipboardCaptureToast";
import { ClipboardCaptureQueue } from "../components/ClipboardCaptureQueue";
import { DesktopShellExtras } from "../components/DesktopShellExtras";
import { TerminalPanel } from "../components/TerminalPanel";
import { ErrorBoundary } from "../components/ErrorBoundary";
import { GlobalSearch } from "../components/GlobalSearch";

function DesktopCaptureUi() {
  if (!window.orionDesktop) return null;
  return (
    <>
      <ClipboardCaptureToast />
      <ClipboardCaptureQueue />
    </>
  );
}

export function AppShell() {
  const location = useLocation();
  return (
    <ClipboardCaptureProvider>
      <div className="app-shell">
        <Sidebar />
        <main className="app-main">
          {/* A crashing page must not take the sidebar (or the whole app) down.
              resetKey clears the error automatically when the route changes. */}
          <ErrorBoundary resetKey={location.pathname}>
            <Outlet />
          </ErrorBoundary>
          {window.orionDesktop ? <TerminalPanel /> : null}
        </main>
        <DesktopCaptureUi />
        <DesktopShellExtras />
        <GlobalSearch />
      </div>
    </ClipboardCaptureProvider>
  );
}
