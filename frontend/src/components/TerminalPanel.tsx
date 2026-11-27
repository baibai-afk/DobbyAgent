import { useEffect, useMemo, useRef, useState } from "react";
import {
  Bot,
  ChevronLeft,
  ChevronRight,
  Maximize2,
  Minimize2,
  Terminal,
  Trash2,
  X,
} from "lucide-react";
import { useTerminal } from "../context/TerminalContext";
import { useChatContext } from "../context/ChatContext";
import { useI18n } from "../context/LocaleContext";
import { useNavigate } from "react-router-dom";
import { buildTerminalCommandBlocks, clampCommandIndex } from "../lib/terminalCommands";

const EXPANDED_STORAGE_KEY = "orion_terminal_expanded_v1";

export function TerminalPanel() {
  const { t } = useI18n();
  const { open, toggleOpen, lines, clear, runCommand, lastFailed } = useTerminal();
  const { setChatInputPrefill, sessionId } = useChatContext();
  const navigate = useNavigate();
  const [command, setCommand] = useState("");
  const [busy, setBusy] = useState(false);
  const [expanded, setExpanded] = useState(() => {
    try {
      return localStorage.getItem(EXPANDED_STORAGE_KEY) === "1";
    } catch {
      return false;
    }
  });
  const [commandIndex, setCommandIndex] = useState(-1);
  const [searchQuery, setSearchQuery] = useState("");
  const [copyMsg, setCopyMsg] = useState("");
  const bodyRef = useRef<HTMLDivElement>(null);
  const followLatestRef = useRef(true);

  const commandBlocks = useMemo(() => buildTerminalCommandBlocks(lines), [lines]);
  const blockCount = commandBlocks.length;
  const activeIndex = commandIndex < 0 ? Math.max(blockCount - 1, 0) : clampCommandIndex(commandIndex, blockCount);
  const activeBlock = blockCount > 0 ? commandBlocks[activeIndex] : null;
  const atLatest = blockCount === 0 || activeIndex >= blockCount - 1;
  const filteredText = useMemo(() => {
    if (!activeBlock) return "";
    const query = searchQuery.trim().toLowerCase();
    if (!query) return activeBlock.text;
    return activeBlock.text
      .split("\n")
      .filter((line) => line.toLowerCase().includes(query))
      .join("\n");
  }, [activeBlock, searchQuery]);

  const copyOutput = async () => {
    if (!activeBlock?.text) return;
    try {
      await navigator.clipboard.writeText(activeBlock.text);
      setCopyMsg(t("terminal.copy"));
      window.setTimeout(() => setCopyMsg(""), 1500);
    } catch (e) {
      window.alert(String(e));
    }
  };

  useEffect(() => {
    try {
      localStorage.setItem(EXPANDED_STORAGE_KEY, expanded ? "1" : "0");
    } catch {
      /* ignore */
    }
  }, [expanded]);

  useEffect(() => {
    if (followLatestRef.current && blockCount > 0) {
      setCommandIndex(-1);
    }
  }, [blockCount, lines]);

  useEffect(() => {
    if (!open || !bodyRef.current || !atLatest) return;
    bodyRef.current.scrollTop = bodyRef.current.scrollHeight;
  }, [open, activeBlock, atLatest]);

  const goPrev = () => {
    followLatestRef.current = false;
    setCommandIndex((prev) => {
      const current = prev < 0 ? blockCount - 1 : prev;
      return clampCommandIndex(current - 1, blockCount);
    });
  };

  const goNext = () => {
    setCommandIndex((prev) => {
      const current = prev < 0 ? blockCount - 1 : prev;
      const next = clampCommandIndex(current + 1, blockCount);
      if (next >= blockCount - 1) {
        followLatestRef.current = true;
        return -1;
      }
      followLatestRef.current = false;
      return next;
    });
  };

  const jumpToLatest = () => {
    followLatestRef.current = true;
    setCommandIndex(-1);
  };

  const submit = async () => {
    const value = command.trim();
    if (!value || busy) return;
    setBusy(true);
    setCommand("");
    followLatestRef.current = true;
    setCommandIndex(-1);
    try {
      await runCommand(value);
    } catch (e) {
      window.alert(String(e));
    } finally {
      setBusy(false);
    }
  };

  const sendFailureToAgent = () => {
    const failedBlock =
      activeBlock && activeBlock.success === false
        ? activeBlock
        : lastFailed
          ? {
              command: lastFailed.command || "unknown command",
              text: lastFailed.text,
            }
          : null;
    if (!failedBlock) return;
    setChatInputPrefill(
      `Terminal command failed. Please help diagnose and fix:\n\nCommand:\n${failedBlock.command}\n\nOutput:\n${failedBlock.text.slice(0, 4000)}`
    );
    if (window.location.hash !== "#/") {
      navigate("/");
    }
  };

  const handleClear = () => {
    clear();
    followLatestRef.current = true;
    setCommandIndex(-1);
  };

  if (!window.orionDesktop) return null;

  if (!open) {
    return (
      <button type="button" className="terminal-fab" title={t("terminal.openPanel")} onClick={toggleOpen}>
        <Terminal className="w-4 h-4" />
        <span>{t("terminal.title")}</span>
      </button>
    );
  }

  const showAgentHelp = activeBlock?.success === false || (!activeBlock && lastFailed);

  return (
    <div className={`terminal-panel${expanded ? " terminal-panel-expanded" : ""}`}>
      <div className="terminal-panel-header">
        <div className="flex items-center gap-2 text-sm font-medium min-w-0">
          <Terminal className="w-4 h-4 text-accent shrink-0" />
          <span className="truncate">{t("terminal.title")}</span>
          {blockCount > 0 && (
            <span className="text-[11px] text-muted font-normal shrink-0">
              {activeIndex + 1}/{blockCount}
              {!atLatest ? ` · ${t("terminal.history")}` : ""}
            </span>
          )}
        </div>
        <div className="flex items-center gap-1 flex-wrap justify-end">
          <button
            type="button"
            className="icon-btn"
            title={t("terminal.previousCommand")}
            disabled={blockCount <= 1 || activeIndex <= 0}
            onClick={goPrev}
          >
            <ChevronLeft className="w-4 h-4" />
          </button>
          <button
            type="button"
            className="btn-sm text-xs px-2"
            disabled={blockCount <= 1 || activeIndex <= 0}
            onClick={goPrev}
          >
            {t("terminal.previous")}
          </button>
          <button
            type="button"
            className="btn-sm text-xs px-2"
            disabled={blockCount <= 1 || atLatest}
            onClick={goNext}
          >
            {t("terminal.next")}
          </button>
          <button
            type="button"
            className="icon-btn"
            title={t("terminal.nextCommand")}
            disabled={blockCount <= 1 || atLatest}
            onClick={goNext}
          >
            <ChevronRight className="w-4 h-4" />
          </button>
          {!atLatest && (
            <button type="button" className="btn-sm text-xs px-2" onClick={jumpToLatest}>
              {t("terminal.latest")}
            </button>
          )}
          <input
            type="search"
            className="terminal-search-input"
            placeholder={t("terminal.search")}
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            aria-label={t("terminal.search")}
          />
          <button
            type="button"
            className="btn-sm text-xs px-2"
            disabled={!activeBlock?.text}
            onClick={() => void copyOutput()}
          >
            {copyMsg || t("terminal.copy")}
          </button>
          <button
            type="button"
            className="icon-btn"
            title={expanded ? t("terminal.restore") : t("terminal.expand")}
            onClick={() => setExpanded((v) => !v)}
          >
            {expanded ? <Minimize2 className="w-4 h-4" /> : <Maximize2 className="w-4 h-4" />}
          </button>
          {showAgentHelp && (
            <button
              type="button"
              className="btn-sm flex items-center gap-1"
              title={t("terminal.sendToAgentTitle")}
              onClick={sendFailureToAgent}
            >
              <Bot className="w-3 h-3" />
              {t("terminal.sendToAgent")}
            </button>
          )}
          <button type="button" className="icon-btn" title={t("terminal.clear")} onClick={handleClear}>
            <Trash2 className="w-4 h-4" />
          </button>
          <button type="button" className="icon-btn" title={t("terminal.close")} onClick={toggleOpen}>
            <X className="w-4 h-4" />
          </button>
        </div>
      </div>

      <div ref={bodyRef} className="terminal-panel-body">
        {blockCount === 0 ? (
          <div className="text-xs text-muted p-3">
            {t("terminal.emptyHint")}
            {sessionId ? "" : t("terminal.emptyHintNoSession")}
          </div>
        ) : activeBlock ? (
          <div
            className={
              activeBlock.success === false
                ? "terminal-line terminal-line-error"
                : activeBlock.source === "agent"
                  ? "terminal-line terminal-line-agent"
                  : "terminal-line"
            }
          >
            <div className="terminal-command-meta">
              <span className="terminal-command-label">
                {activeBlock.source === "agent" ? t("terminal.agent") : t("terminal.local")}
              </span>
              <code className="terminal-command-text">{activeBlock.command}</code>
              {activeBlock.inProgress && (
                <span className="text-[11px] text-state-running">{t("terminal.running")}</span>
              )}
            </div>
            <pre className="whitespace-pre-wrap break-words m-0">{filteredText || activeBlock.text}</pre>
            {activeBlock.exitCode !== undefined && activeBlock.exitCode !== 0 && (
              <div className="text-[11px] text-red-300 mt-1">
                {t("terminal.exitCode", { code: activeBlock.exitCode })}
              </div>
            )}
          </div>
        ) : null}
      </div>

      <div className="terminal-panel-input">
        <input
          type="text"
          className="terminal-input"
          placeholder={t("terminal.placeholder")}
          value={command}
          disabled={busy}
          onChange={(e) => setCommand(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              e.preventDefault();
              void submit();
            }
          }}
        />
        <button type="button" className="btn-sm btn-primary" disabled={busy} onClick={() => void submit()}>
          {t("terminal.run")}
        </button>
      </div>
    </div>
  );
}
