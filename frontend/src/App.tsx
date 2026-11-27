import { BrowserRouter, HashRouter, Routes, Route } from "react-router-dom";
import { AppShell } from "./layout/AppShell";
import { ThemeProvider } from "./context/ThemeContext";
import { LocaleProvider } from "./context/LocaleContext";
import { ChatProvider } from "./context/ChatContext";
import { LayoutProvider } from "./context/LayoutContext";
import { ChatStreamProvider } from "./context/ChatStreamContext";
import { PreviewProvider } from "./context/PreviewContext";
import { TerminalProvider } from "./context/TerminalContext";
import { ChatPage } from "./pages/ChatPage";
import { SkillsPage } from "./pages/SkillsPage";
import { MemoryPage } from "./pages/MemoryPage";
import { KnowledgePage } from "./pages/KnowledgePage";
import { SchedulePage } from "./pages/SchedulePage";
import { PluginsPage } from "./pages/PluginsPage";
import { RunsPage } from "./pages/RunsPage";
import { SettingsPage } from "./pages/SettingsPage";
import { ErrorBoundary } from "./components/ErrorBoundary";
import type { ReactNode } from "react";
import { readStoredLocale, translate } from "./i18n";

function AppRoutes() {
  return (
    <Routes>
      <Route element={<AppShell />}>
        <Route path="/" element={<ChatPage />} />
        <Route path="/skills" element={<SkillsPage />} />
        <Route path="/memory" element={<MemoryPage />} />
        <Route path="/kb" element={<KnowledgePage />} />
        <Route path="/schedule" element={<SchedulePage />} />
        <Route path="/plugins" element={<PluginsPage />} />
        <Route path="/runs" element={<RunsPage />} />
        <Route path="/settings" element={<SettingsPage />} />
      </Route>
    </Routes>
  );
}

function AppRouter({ children }: { children: ReactNode }) {
  const isDesktop = typeof window !== "undefined" && !!window.orionDesktop;
  if (isDesktop) {
    return <HashRouter>{children}</HashRouter>;
  }
  return <BrowserRouter>{children}</BrowserRouter>;
}

export default function App() {
  return (
    <ErrorBoundary
      fullScreen
      title={translate("errors.uiLoadFailed", readStoredLocale())}
    >
      <ThemeProvider>
        <LocaleProvider>
        <ChatProvider>
        <LayoutProvider>
          <PreviewProvider>
            <TerminalProvider>
              <ChatStreamProvider>
                <AppRouter>
                  <AppRoutes />
                </AppRouter>
              </ChatStreamProvider>
            </TerminalProvider>
          </PreviewProvider>
        </LayoutProvider>
        </ChatProvider>
        </LocaleProvider>
      </ThemeProvider>
    </ErrorBoundary>
  );
}
