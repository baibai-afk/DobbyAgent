import { BrowserRouter, HashRouter, Routes, Route } from "react-router-dom";
import { AppShell } from "./layout/AppShell";
import { ChatProvider } from "./context/ChatContext";
import { LayoutProvider } from "./context/LayoutContext";
import { ChatStreamProvider } from "./context/ChatStreamContext";
import { PreviewProvider } from "./context/PreviewContext";
import { ChatPage } from "./pages/ChatPage";
import { SkillsPage } from "./pages/SkillsPage";
import { MemoryPage } from "./pages/MemoryPage";
import { KnowledgePage } from "./pages/KnowledgePage";
import { SchedulePage } from "./pages/SchedulePage";
import { PluginsPage } from "./pages/PluginsPage";
import { SettingsPage } from "./pages/SettingsPage";
import { Component, type ErrorInfo, type ReactNode } from "react";

class AppErrorBoundary extends Component<{ children: ReactNode }, { error: Error | null }> {
  state = { error: null as Error | null };

  static getDerivedStateFromError(error: Error) {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error("UI render failed:", error, info.componentStack);
  }

  render() {
    if (this.state.error) {
      return (
        <div className="min-h-screen bg-surface p-8 text-foreground">
          <h1 className="text-lg font-semibold">界面加载失败</h1>
          <pre className="mt-4 whitespace-pre-wrap text-sm text-muted">{this.state.error.message}</pre>
        </div>
      );
    }
    return this.props.children;
  }
}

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
    <AppErrorBoundary>
      <ChatProvider>
        <LayoutProvider>
          <PreviewProvider>
            <ChatStreamProvider>
              <AppRouter>
                <AppRoutes />
              </AppRouter>
            </ChatStreamProvider>
          </PreviewProvider>
        </LayoutProvider>
      </ChatProvider>
    </AppErrorBoundary>
  );
}
