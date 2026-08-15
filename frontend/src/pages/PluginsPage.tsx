import { useCallback, useEffect, useState } from "react";
import { Download, Puzzle, RefreshCw } from "lucide-react";
import { getSettings, installPlugin, listPlugins, togglePlugin } from "../api/client";
import {
  EmptyState,
  InfoCallout,
  Page,
  SectionTitle,
  StatCard,
  StatusBanner,
} from "../components/ui";

type PluginRow = {
  name: string;
  version?: string;
  description?: string;
  provides?: string[];
  enabled?: boolean;
  path?: string;
};

const PROVIDE_LABELS: Record<string, string> = {
  skills: "技能",
  prompts: "提示词",
  templates: "模板",
  mcp: "MCP",
};

export function PluginsPage() {
  const [rows, setRows] = useState<PluginRow[]>([]);
  const [source, setSource] = useState("");
  const [msg, setMsg] = useState("");
  const [msgOk, setMsgOk] = useState(true);
  const [pluginsDir, setPluginsDir] = useState("");
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(false);

  const reload = useCallback(async () => {
    setLoading(true);
    try {
      const [plugins, settings] = await Promise.all([listPlugins(), getSettings()]);
      setRows(plugins as PluginRow[]);
      const root = String(settings.workspace_root || "").replace(/\\/g, "/");
      setPluginsDir(root ? `${root}/.agent/plugins` : ".agent/plugins");
    } catch {
      setRows([]);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void reload();
  }, [reload]);

  const onInstall = async () => {
    const trimmed = source.trim();
    if (!trimmed) {
      setMsgOk(false);
      setMsg("请输入安装源");
      return;
    }
    setBusy(true);
    setMsg("");
    try {
      const r = await installPlugin(trimmed);
      setMsgOk(true);
      setMsg(`已安装「${r.name}」，请在下方启用后生效`);
      setSource("");
      await reload();
    } catch (e) {
      setMsgOk(false);
      setMsg(String(e));
    } finally {
      setBusy(false);
    }
  };

  const onToggle = async (plugin: PluginRow) => {
    setMsg("");
    try {
      await togglePlugin(plugin.name, !plugin.enabled);
      setMsgOk(true);
      setMsg(plugin.enabled ? `已禁用「${plugin.name}」` : `已启用「${plugin.name}」`);
      await reload();
    } catch (e) {
      setMsgOk(false);
      setMsg(String(e));
    }
  };

  const enabledCount = rows.filter((p) => p.enabled).length;

  return (
    <Page title="插件" subtitle="安装扩展包，为 Agent 增加技能、模板、MCP 等能力。">
      <InfoCallout title="这是什么？" icon={<Puzzle className="w-4 h-4 text-accent" />}>
        <p>
          插件是<strong className="text-foreground">可安装的功能扩展包</strong>，安装后存放在{" "}
          <code className="text-xs bg-card-elevated px-1 py-0.5 rounded-control border border-border">
            {pluginsDir || ".agent/plugins"}
          </code>
          。启用后 Agent 会自动加载其中的技能、提示词配置、任务模板或 MCP 工具。
        </p>
        <p className="text-xs text-muted">
          与「技能」的区别：技能是单个工作流说明；插件是一整套扩展（可含多个技能 + 模板等），通常从 zip、本地目录或 URL 安装。
        </p>
      </InfoCallout>

      <div className="grid grid-cols-2 md:grid-cols-3 gap-3">
        <StatCard label="已安装" value={String(rows.length)} />
        <StatCard label="已启用" value={String(enabledCount)} />
        <StatCard label="未启用" value={String(rows.length - enabledCount)} />
      </div>

      <section className="card p-4 space-y-3">
        <div>
          <h3 className="text-sm font-medium mb-1">安装插件</h3>
          <p className="text-xs text-muted leading-relaxed">
            支持：插件名称（从目录拉取）、HTTP/HTTPS 链接、本地目录路径、.zip 压缩包
          </p>
        </div>
        <div className="flex flex-col sm:flex-row gap-2">
          <input
            className="input flex-1"
            placeholder="demo-pack  或  D:\plugins\my-pack.zip  或  https://..."
            value={source}
            onChange={(e) => setSource(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") void onInstall();
            }}
          />
          <button
            className="btn flex items-center justify-center gap-1 shrink-0"
            disabled={busy || !source.trim()}
            onClick={() => void onInstall()}
          >
            <Download className="w-4 h-4" />
            {busy ? "安装中…" : "安装"}
          </button>
        </div>
        <StatusBanner message={msg} tone={msgOk ? "success" : "error"} />
      </section>

      <section>
        <SectionTitle
          action={
            <button className="btn-sm flex items-center gap-1" onClick={() => void reload()} disabled={loading}>
              <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
              刷新
            </button>
          }
        >
          已安装的插件
        </SectionTitle>

        {rows.length === 0 ? (
          <EmptyState
            title="暂无插件"
            description="在上方输入安装源，或把含 manifest.json 的插件目录放到 .agent/plugins 下后刷新"
          />
        ) : (
          <ul className="space-y-3">
            {rows.map((p) => (
              <li key={p.name} className="card-hover p-4 flex flex-col sm:flex-row sm:items-center gap-3">
                <div className="flex-1 min-w-0">
                  <div className="flex flex-wrap items-center gap-2 mb-1">
                    <span className="font-medium">{p.name}</span>
                    {p.version && <span className="tag-muted">v{p.version}</span>}
                    <span className={p.enabled ? "tag-success" : "tag-muted"}>
                      {p.enabled ? "已启用" : "未启用"}
                    </span>
                  </div>
                  {p.description && <p className="text-sm text-muted leading-relaxed">{p.description}</p>}
                  {Array.isArray(p.provides) && p.provides.length > 0 && (
                    <div className="flex flex-wrap gap-1.5 mt-2">
                      {p.provides.map((item) => (
                        <span key={item} className="tag-accent">
                          {PROVIDE_LABELS[item] || item}
                        </span>
                      ))}
                    </div>
                  )}
                  {p.path && (
                    <p className="text-[11px] text-muted font-mono truncate mt-1.5" title={p.path}>
                      {p.path}
                    </p>
                  )}
                </div>
                <button
                  className={`btn-sm shrink-0 ${p.enabled ? "" : "border-accent/40 text-accent"}`}
                  onClick={() => void onToggle(p)}
                >
                  {p.enabled ? "禁用" : "启用"}
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>
    </Page>
  );
}
