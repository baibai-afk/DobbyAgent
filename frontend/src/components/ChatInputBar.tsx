import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  Bot,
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
import { SegmentedPicker } from "./ui";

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
  showInlineActivity?: boolean;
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
  showInlineActivity = true,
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
      const target = e.target as Node;
      if (wsRef.current && !wsRef.current.contains(target)) setWsOpen(false);
      if (modelRef.current && !modelRef.current.contains(target)) {
        setModelOpen(false);
        setCustomModelOpen(false);
      }
    };
    document.addEventListener("click", onDocClick);
    return () => document.removeEventListener("click", onDocClick);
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
    <div className="chat-input-footer">
      <div className="max-w-4xl mx-auto w-full min-w-0 p-4">
      <div className="chat-input-shell min-w-0 w-full">
        {busy && activityLabel && showInlineActivity && (
          <div className="flex items-center gap-2 px-3 pb-2 text-xs text-muted">
            <span className="inline-flex gap-1">
              <span className="activity-dot [animation-delay:0ms]" />
              <span className="activity-dot [animation-delay:150ms]" />
              <span className="activity-dot [animation-delay:300ms]" />
            </span>
            <span className="truncate">{activityLabel}</span>
          </div>
        )}
        <div className="flex items-center gap-2 px-3 pt-3 flex-wrap">
          <div className="mode-toggle">
            <button
              type="button"
              className={`mode-toggle-btn ${chatMode === "auto" && !planMode ? "mode-toggle-btn-filled" : ""}`}
              disabled={busy}
              onClick={() => {
                onPlanModeChange(false);
                onChatModeChange("auto");
              }}
              title="本条消息：自动模式"
            >
              自动
            </button>
            <button
              type="button"
              className={`mode-toggle-btn ${chatMode === "goal" && !planMode ? "mode-toggle-btn-filled" : ""}`}
              disabled={busy}
              onClick={() => {
                onPlanModeChange(false);
                onChatModeChange("goal");
              }}
              title="本条消息：Goal 模式"
            >
              Goal
            </button>
            <button
              type="button"
              className={`mode-toggle-btn ${planMode ? "mode-toggle-btn-filled" : ""}`}
              disabled={busy}
              onClick={() => onPlanModeChange(!planMode)}
              title="本条消息：Plan 模式（生成计划并在右侧预览）"
            >
              Plan
            </button>
          </div>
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
            <SegmentedPicker
              className={compact ? "max-w-[120px]" : "max-w-[160px]"}
              label={workspaceLabel}
              icon={<FolderOpen className="w-3.5 h-3.5 shrink-0 opacity-70" />}
              open={wsOpen}
              onToggle={(e) => {
                e.stopPropagation();
                setWsOpen((v) => !v);
                setModelOpen(false);
              }}
            >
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
                  className="dropdown-item border-t border-border text-accent"
                  onClick={() => {
                    setWsOpen(false);
                    void pickWorkspaceFolder();
                  }}
                >
                  选择文件夹…
                </button>
              </div>
            </SegmentedPicker>
            </div>

            <div className="relative min-w-0" ref={modelRef}>
            <SegmentedPicker
              className={compact ? "max-w-[120px]" : "max-w-[180px]"}
              label={model ? modelLabel(model, customModelEntries) : "模型"}
              icon={<Bot className="w-3.5 h-3.5 shrink-0 opacity-70" />}
              open={modelOpen}
              onToggle={(e) => {
                e.stopPropagation();
                setModelOpen((v) => !v);
                setWsOpen(false);
              }}
            >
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
                  className="dropdown-item text-accent"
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
            </SegmentedPicker>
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
                  className="icon-btn shrink-0 text-state-running hover:bg-state-running/10 hover:text-state-running"
                  onClick={onCancel}
                  title="暂停 Agent"
                >
                  <Square className="w-4 h-4 fill-current" />
                </button>
              ) : (
                <button
                  type="button"
                  className="px-3 py-2 rounded-control border border-state-running/35 bg-state-running/10 text-state-running text-sm hover:bg-state-running/15 flex items-center gap-1.5 shrink-0 transition-colors"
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
    </div>
  );
}
