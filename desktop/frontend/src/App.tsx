import { BrowserRouter, Routes, Route } from "react-router-dom";
import { AppShell } from "./layout/AppShell";
import { ChatProvider } from "./context/ChatContext";
import { ChatStreamProvider } from "./context/ChatStreamContext";
import { PreviewProvider } from "./context/PreviewContext";
import { ChatPage } from "./pages/ChatPage";
import { SkillsPage } from "./pages/SkillsPage";
import { MemoryPage } from "./pages/MemoryPage";
import { KnowledgePage } from "./pages/KnowledgePage";
import { SchedulePage } from "./pages/SchedulePage";
import { PluginsPage } from "./pages/PluginsPage";
import { SettingsPage } from "./pages/SettingsPage";

export default function App() {
  return (
    <ChatProvider>
      <PreviewProvider>
        <ChatStreamProvider>
        <BrowserRouter>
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
      </BrowserRouter>
        </ChatStreamProvider>
      </PreviewProvider>
    </ChatProvider>
  );
}
