import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  ChevronDown,
  FolderOpen,
  Hammer,
  Monitor,
  Paperclip,
  Send,
  Square,
} from "lucide-react";
import {
  attachFilesToSession,
  attachToSession,
  patchSettings,
  type CustomModelEntry,
} from "../api/client";

import { useChatContext, type ChatMode } from "../context/ChatContext";

type ChatInputBarProps = {
  value: string;
  onChange: (value: string) => void;
  onSend: () => void;
  onCancel?: () => void;
  busy: boolean;
  canCancel?: boolean;
  activityLabel?: string;
  model: string;
  models: string[];
  customModelEntries?: CustomModelEntry[];
  onModelChange: (model: string) => void;
  chatMode: ChatMode;
  onChatModeChange: (mode: ChatMode) => void;
  planMode: boolean;
  onPlanModeChange: (enabled: boolean) => void;
  workspace: string;
  workspaceLabel: string;
  recentWorkspaces: string[];
  onWorkspaceChange: (path: string) => void;
  sessionId: string | null;
  onSessionNeeded: () => Promise<string>;
  onAttach?: (payload: { count: number; attachments: import("../api/client").SessionAttachment[] }) => void;
  compact?: boolean;
};

function basename(path: string): string {
  const parts = path.replace(/\\/g, "/").split("/").filter(Boolean);
  return parts[parts.length - 1] || path;
}

function modelLabel(modelId: string, entries: CustomModelEntry[]): string {
  const entry = entries.find((item) => item.model === modelId);
  return entry?.label?.trim() || modelId;
}

export function ChatInputBar({
  value,
  onChange,
  onSend,
  onCancel,
  busy,
  canCancel,
  activityLabel,
  model,
  models,
  customModelEntries = [],
  onModelChange,
  chatMode,
  onChatModeChange,
  planMode,
  onPlanModeChange,
  workspace,
  workspaceLabel,
  recentWorkspaces,
  onWorkspaceChange,
  sessionId,
  onSessionNeeded,
  onAttach,
  compact = false,
}: ChatInputBarProps) {
  const navigate = useNavigate();
  const [wsOpen, setWsOpen] = useState(false);
  const [modelOpen, setModelOpen] = useState(false);
  const [customModelOpen, setCustomModelOpen] = useState(false);
  const [customModelInput, setCustomModelInput] = useState("");
  const [customModelLabel, setCustomModelLabel] = useState("");
  const [customModelBase, setCustomModelBase] = useState("");
  const [customModelKey, setCustomModelKey] = useState("");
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
    onAttach?.({ count: result.count, attachments: result.attachments || [] });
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
    onAttach?.({ count: result.count, attachments: result.attachments || [] });
    if (fileInputRef.current) fileInputRef.current.value = "";
  };

  const modelOptions = Array.from(new Set([...models, model].filter(Boolean)));

  const applyCustomModel = async (persist: boolean) => {
    const name = customModelInput.trim();
    if (!name) return;
    onModelChange(name);
    setCustomModelOpen(false);
    setCustomModelInput("");
    setCustomModelLabel("");
    setCustomModelBase("");
    setCustomModelKey("");
    setModelOpen(false);
    if (persist) {
      try {
        await patchSettings({
          add_custom_model_entry: {
            model: name,
            label: customModelLabel.trim(),
            api_base: customModelBase.trim(),
            ...(customModelKey.trim() ? { api_key: customModelKey.trim() } : {}),
          },
        });
      } catch {
        /* use model for this session only */
      }
    }
  };

  return (
    <div className="p-4 border-t border-border bg-surface">
      <div className="chat-input-shell max-w-4xl mx-auto min-w-0 w-full">
        {busy && activityLabel && (
          <div className="flex items-center gap-2 px-3 pb-2 text-xs text-muted">
            <span className="inline-flex gap-1">
              <span className="w-1.5 h-1.5 rounded-full bg-accent/70 animate-bounce [animation-delay:0ms]" />
              <span className="w-1.5 h-1.5 rounded-full bg-accent/70 animate-bounce [animation-delay:150ms]" />
              <span className="w-1.5 h-1.5 rounded-full bg-accent/70 animate-bounce [animation-delay:300ms]" />
            </span>
            <span className="truncate">{activityLabel}</span>
          </div>
        )}
        <div className="flex items-center gap-2 px-3 pt-3">
          <div className="inline-flex rounded-full border border-border bg-card-elevated p-0.5 text-xs shrink-0">
            <button
              type="button"
              className={`px-2.5 py-1 rounded-full transition-colors ${chatMode === "auto" ? "bg-accent text-white" : "text-foreground-muted hover:bg-border/30 hover:text-foreground"}`}
              disabled={busy}
              onClick={() => onChatModeChange("auto")}
              title="本条消息：自动模式"
            >
              自动
            </button>
            <button
              type="button"
              className={`px-2.5 py-1 rounded-full transition-colors ${chatMode === "goal" ? "bg-emerald-600 text-white" : "text-foreground-muted hover:bg-border/30 hover:text-foreground"}`}
              disabled={busy}
              onClick={() => onChatModeChange("goal")}
              title="本条消息：Goal 模式"
            >
              Goal
            </button>
          </div>
          <button
            type="button"
            className={`px-2.5 py-1 rounded-full text-xs border shrink-0 transition-colors ${
              planMode
                ? "bg-violet-600 text-white border-violet-600"
                : "border-border bg-card-elevated text-foreground-muted hover:bg-border/30 hover:text-foreground"
            }`}
            disabled={busy}
            onClick={() => onPlanModeChange(!planMode)}
            title="本条消息：Plan 模式（生成计划并在右侧预览）"
          >
            Plan
          </button>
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
          <div className="chat-toolbar-main">
            <div className="relative min-w-0" ref={wsRef}>
              <button type="button" className="pill-btn max-w-full" onClick={() => setWsOpen((v) => !v)}>
                <FolderOpen className="w-3.5 h-3.5 shrink-0" />
                <span className={`truncate ${compact ? "max-w-[72px]" : "max-w-[120px]"}`}>
                  {workspaceLabel}
                </span>
                <ChevronDown className="w-3.5 h-3.5 opacity-60 shrink-0" />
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
                  <button
                    type="button"
                    className="dropdown-item border-t border-border text-emerald-400"
                    onClick={() => {
                      setWsOpen(false);
                      void pickWorkspaceFolder();
                    }}
                  >
                    选择文件夹…
                  </button>
                </div>
              )}
            </div>

            <div className="relative min-w-0" ref={modelRef}>
              <button type="button" className="pill-btn max-w-full" onClick={() => setModelOpen((v) => !v)}>
                <span className="font-medium text-xs opacity-70 shrink-0">Z</span>
                <span className={`truncate ${compact ? "max-w-[88px]" : "max-w-[140px]"}`}>
                  {model ? modelLabel(model, customModelEntries) : "模型"}
                </span>
                <ChevronDown className="w-3.5 h-3.5 opacity-60 shrink-0" />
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
                      {modelLabel(m, customModelEntries)}
                    </button>
                  ))}
                  <button
                    type="button"
                    className="dropdown-item text-emerald-400"
                    onClick={() => {
                      setCustomModelOpen(true);
                      setCustomModelInput(model && !models.includes(model) ? model : "");
                    }}
                  >
                    自定义…
                  </button>
                  {customModelOpen && (
                    <div className="px-3 py-2 border-t border-border space-y-2 w-72">
                      <input
                        className="input text-sm"
                        placeholder="显示名称（可选）"
                        value={customModelLabel}
                        onChange={(e) => setCustomModelLabel(e.target.value)}
                      />
                      <input
                        className="input text-sm font-mono"
                        placeholder="模型 ID，如 ollama/llama3.2"
                        value={customModelInput}
                        onChange={(e) => setCustomModelInput(e.target.value)}
                      />
                      <input
                        className="input text-sm font-mono"
                        placeholder="API Base（可选）"
                        value={customModelBase}
                        onChange={(e) => setCustomModelBase(e.target.value)}
                      />
                      <input
                        className="input text-sm"
                        type="password"
                        placeholder="API Key（可选）"
                        value={customModelKey}
                        onChange={(e) => setCustomModelKey(e.target.value)}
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

            {!compact && (
              <button type="button" className="pill-btn shrink-0" onClick={() => navigate("/skills")}>
                <Hammer className="w-3.5 h-3.5" />
                Skills
              </button>
            )}
          </div>

          <div className="chat-toolbar-actions">
            {!compact ? (
              <button type="button" className="pill-btn shrink-0" onClick={() => void pickWorkspaceFolder()}>
                <Monitor className="w-3.5 h-3.5" />
                选择文件夹
              </button>
            ) : (
              <button
                type="button"
                className="icon-btn shrink-0"
                title="选择文件夹"
                onClick={() => void pickWorkspaceFolder()}
              >
                <Monitor className="w-4 h-4" />
              </button>
            )}
            {(canCancel ?? busy) && onCancel && (
              compact ? (
                <button
                  type="button"
                  className="icon-btn shrink-0 text-amber-800 hover:bg-amber-50"
                  onClick={onCancel}
                  title="暂停 Agent"
                >
                  <Square className="w-4 h-4 fill-current" />
                </button>
              ) : (
                <button
                  type="button"
                  className="px-3 py-2 rounded-lg border border-amber-300 bg-amber-50 text-amber-800 text-sm hover:bg-amber-100 flex items-center gap-1.5 shrink-0"
                  onClick={onCancel}
                  title="暂停 Agent"
                >
                  <Square className="w-3.5 h-3.5 fill-current" />
                  暂停
                </button>
              )
            )}
            <button
              type="button"
              className="send-btn shrink-0"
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
