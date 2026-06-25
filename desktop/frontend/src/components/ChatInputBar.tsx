import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  ChevronDown,
  FolderOpen,
  Hammer,
  Monitor,
  Paperclip,
  Send,
} from "lucide-react";
import {
  attachFilesToSession,
  attachToSession,
  patchSettings,
} from "../api/client";

import { useChatContext, type ChatMode } from "../context/ChatContext";

type ChatInputBarProps = {
  value: string;
  onChange: (value: string) => void;
  onSend: () => void;
  busy: boolean;
  model: string;
  models: string[];
  onModelChange: (model: string) => void;
  chatMode: ChatMode;
  onChatModeChange: (mode: ChatMode) => void;
  workspace: string;
  workspaceLabel: string;
  recentWorkspaces: string[];
  onWorkspaceChange: (path: string) => void;
  sessionId: string | null;
  onSessionNeeded: () => Promise<string>;
  onAttach?: (count: number) => void;
};

function basename(path: string): string {
  const parts = path.replace(/\\/g, "/").split("/").filter(Boolean);
  return parts[parts.length - 1] || path;
}

export function ChatInputBar({
  value,
  onChange,
  onSend,
  busy,
  model,
  models,
  onModelChange,
  chatMode,
  onChatModeChange,
  workspace,
  workspaceLabel,
  recentWorkspaces,
  onWorkspaceChange,
  sessionId,
  onSessionNeeded,
  onAttach,
}: ChatInputBarProps) {
  const navigate = useNavigate();
  const [wsOpen, setWsOpen] = useState(false);
  const [modelOpen, setModelOpen] = useState(false);
  const [customModelOpen, setCustomModelOpen] = useState(false);
  const [customModelInput, setCustomModelInput] = useState("");
  const fileInputRef = useRef<HTMLInputElement>(null);
  const wsRef = useRef<HTMLDivElement>(null);
  const modelRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const onDocClick = (e: MouseEvent) => {
      if (wsRef.current && !wsRef.current.contains(e.target as Node)) setWsOpen(false);
      if (modelRef.current && !modelRef.current.contains(e.target as Node)) setModelOpen(false);
    };
    document.addEventListener("mousedown", onDocClick);
    return () => document.removeEventListener("mousedown", onDocClick);
  }, []);

  const pickWorkspaceFolder = async () => {
    if (window.orionDesktop?.pickFolder) {
      const folder = await window.orionDesktop.pickFolder();
      if (folder) onWorkspaceChange(folder);
      return;
    }
    const manual = window.prompt("输入 workspace 文件夹路径", workspace);
    if (manual?.trim()) onWorkspaceChange(manual.trim());
  };

  const attachPaths = async (paths: string[]) => {
    if (!paths.length) return;
    const sid = sessionId || (await onSessionNeeded());
    const result = await attachToSession(sid, paths);
    onAttach?.(result.count);
  };

  const onPickAttach = async () => {
    if (window.orionDesktop?.pickFiles) {
      const paths = await window.orionDesktop.pickFiles();
      await attachPaths(paths);
      return;
    }
    fileInputRef.current?.click();
  };

  const onFileInput = async (files: FileList | null) => {
    if (!files?.length) return;
    const sid = sessionId || (await onSessionNeeded());
    const result = await attachFilesToSession(sid, Array.from(files));
    onAttach?.(result.count);
    if (fileInputRef.current) fileInputRef.current.value = "";
  };

  const modelOptions = Array.from(new Set([...models, model].filter(Boolean)));

  const applyCustomModel = async (persist: boolean) => {
    const name = customModelInput.trim();
    if (!name) return;
    onModelChange(name);
    setCustomModelOpen(false);
    setCustomModelInput("");
    setModelOpen(false);
    if (persist) {
      try {
        await patchSettings({ add_custom_model: name });
      } catch {
        /* use model for this session only */
      }
    }
  };

  return (
    <div className="p-4 border-t border-border bg-white">
      <div className="chat-input-shell max-w-4xl mx-auto">
        <div className="flex items-center gap-2 px-3 pt-3">
          <button
            type="button"
            className="icon-btn"
            title="附加文件"
            disabled={busy}
            onClick={() => void onPickAttach()}
          >
            <Paperclip className="w-4 h-4" />
          </button>
          <input
            ref={fileInputRef}
            type="file"
            multiple
            className="hidden"
            onChange={(e) => void onFileInput(e.target.files)}
          />
        </div>

        <textarea
          className="chat-textarea"
          placeholder={chatMode === "goal" ? "描述本次任务目标…" : "输入消息..."}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              onSend();
            }
          }}
        />

        <div className="chat-toolbar">
          <div className="flex items-center gap-2 flex-wrap">
            <div className="flex flex-col gap-0.5">
              <span className="text-[10px] text-muted px-1">本条消息模式</span>
              <div className="inline-flex rounded-full border border-border bg-white p-0.5 text-xs">
              <button
                type="button"
                className={`px-2.5 py-1 rounded-full ${chatMode === "auto" ? "bg-gray-900 text-white" : "text-gray-600 hover:bg-gray-50"}`}
                disabled={busy}
                onClick={() => onChatModeChange("auto")}
              >
                自动
              </button>
              <button
                type="button"
                className={`px-2.5 py-1 rounded-full ${chatMode === "goal" ? "bg-emerald-600 text-white" : "text-gray-600 hover:bg-gray-50"}`}
                disabled={busy}
                onClick={() => onChatModeChange("goal")}
              >
                Goal
              </button>
            </div>
            </div>

            <div className="relative" ref={wsRef}>
              <button type="button" className="pill-btn" onClick={() => setWsOpen((v) => !v)}>
                <FolderOpen className="w-3.5 h-3.5" />
                <span className="max-w-[120px] truncate">{workspaceLabel}</span>
                <ChevronDown className="w-3.5 h-3.5 opacity-60" />
              </button>
              {wsOpen && (
                <div className="dropdown-menu">
                  {recentWorkspaces.map((path) => (
                    <button
                      key={path}
                      type="button"
                      className={`dropdown-item ${path === workspace ? "active" : ""}`}
                      onClick={() => {
                        onWorkspaceChange(path);
                        setWsOpen(false);
                      }}
                    >
                      {basename(path)}
                      <span className="text-xs text-muted block truncate">{path}</span>
                    </button>
                  ))}
                  {!recentWorkspaces.length && (
                    <div className="px-3 py-2 text-xs text-muted">暂无最近 workspace</div>
                  )}
                </div>
              )}
            </div>

            <div className="relative" ref={modelRef}>
              <button type="button" className="pill-btn" onClick={() => setModelOpen((v) => !v)}>
                <span className="font-medium text-xs opacity-70">Z</span>
                <span className="max-w-[140px] truncate">{model || "模型"}</span>
                <ChevronDown className="w-3.5 h-3.5 opacity-60" />
              </button>
              {modelOpen && (
                <div className="dropdown-menu">
                  {modelOptions.map((m) => (
                    <button
                      key={m}
                      type="button"
                      className={`dropdown-item ${m === model ? "active" : ""}`}
                      onClick={() => {
                        onModelChange(m);
                        setModelOpen(false);
                        setCustomModelOpen(false);
                      }}
                    >
                      {m}
                    </button>
                  ))}
                  <button
                    type="button"
                    className="dropdown-item text-emerald-700"
                    onClick={() => {
                      setCustomModelOpen(true);
                      setCustomModelInput(model && !models.includes(model) ? model : "");
                    }}
                  >
                    自定义…
                  </button>
                  {customModelOpen && (
                    <div className="px-3 py-2 border-t border-border space-y-2">
                      <input
                        className="input text-sm"
                        placeholder="provider/model-name"
                        value={customModelInput}
                        onChange={(e) => setCustomModelInput(e.target.value)}
                        onKeyDown={(e) => {
                          if (e.key === "Enter") {
                            e.preventDefault();
                            void applyCustomModel(false);
                          }
                        }}
                      />
                      <div className="flex gap-2">
                        <button
                          type="button"
                          className="btn-sm flex-1"
                          onClick={() => void applyCustomModel(false)}
                        >
                          本次使用
                        </button>
                        <button
                          type="button"
                          className="btn-sm flex-1"
                          onClick={() => void applyCustomModel(true)}
                        >
                          保存并选用
                        </button>
                      </div>
                    </div>
                  )}
                </div>
              )}
            </div>

            <button type="button" className="pill-btn" onClick={() => navigate("/skills")}>
              <Hammer className="w-3.5 h-3.5" />
              Skills
            </button>
          </div>

          <div className="flex items-center gap-2">
            <button type="button" className="pill-btn" onClick={() => void pickWorkspaceFolder()}>
              <Monitor className="w-3.5 h-3.5" />
              选择文件夹
            </button>
            <button
              type="button"
              className="send-btn"
              disabled={busy || !value.trim()}
              onClick={onSend}
              title="发送"
            >
              <Send className="w-4 h-4" />
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
