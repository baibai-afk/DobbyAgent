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
import { useI18n } from "../context/LocaleContext";

type PluginRow = {
  name: string;
  version?: string;
  description?: string;
  provides?: string[];
  enabled?: boolean;
  path?: string;
};

const PROVIDE_KEYS = ["skills", "prompts", "templates", "mcp"] as const;

export function PluginsPage() {
  const { t } = useI18n();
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
      setMsg(t("plugins.messages.enterSource"));
      return;
    }
    setBusy(true);
    setMsg("");
    try {
      const r = await installPlugin(trimmed);
      setMsgOk(true);
      setMsg(t("plugins.messages.installed", { name: r.name }));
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
      setMsg(
        plugin.enabled
          ? t("plugins.messages.disabled", { name: plugin.name })
          : t("plugins.messages.enabled", { name: plugin.name }),
      );
      await reload();
    } catch (e) {
      setMsgOk(false);
      setMsg(String(e));
    }
  };

  const enabledCount = rows.filter((p) => p.enabled).length;

  const provideLabel = (item: string) => {
    if ((PROVIDE_KEYS as readonly string[]).includes(item)) {
      return t(`plugins.provides.${item as (typeof PROVIDE_KEYS)[number]}`);
    }
    return item;
  };

  return (
    <Page title={t("plugins.pageTitle")} subtitle={t("plugins.pageSubtitle")}>
      <InfoCallout title={t("plugins.infoCallout.title")} icon={<Puzzle className="w-4 h-4 text-accent" />}>
        <p>
          {t("plugins.infoCallout.part1")}{" "}
          <strong className="text-foreground">{t("plugins.infoCallout.extensionPacks")}</strong>{" "}
          {t("plugins.infoCallout.part2")}{" "}
          <code className="text-xs bg-card-elevated px-1 py-0.5 rounded-control border border-border">
            {pluginsDir || ".agent/plugins"}
          </code>
          . {t("plugins.infoCallout.part3")}
        </p>
        <p className="text-xs text-muted">{t("plugins.infoCallout.vsSkills")}</p>
      </InfoCallout>

      <div className="grid grid-cols-2 md:grid-cols-3 gap-3">
        <StatCard label={t("plugins.stats.installed")} value={String(rows.length)} />
        <StatCard label={t("plugins.stats.enabled")} value={String(enabledCount)} />
        <StatCard label={t("plugins.stats.disabled")} value={String(rows.length - enabledCount)} />
      </div>

      <section className="card p-4 space-y-3">
        <div>
          <h3 className="text-sm font-medium mb-1">{t("plugins.install.title")}</h3>
          <p className="text-xs text-muted leading-relaxed">{t("plugins.install.description")}</p>
        </div>
        <div className="flex flex-col sm:flex-row gap-2">
          <input
            className="input flex-1"
            placeholder={t("plugins.install.placeholder")}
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
            {busy ? t("plugins.install.installing") : t("plugins.install.button")}
          </button>
        </div>
        <StatusBanner message={msg} tone={msgOk ? "success" : "error"} />
      </section>

      <section>
        <SectionTitle
          action={
            <button className="btn-sm flex items-center gap-1" onClick={() => void reload()} disabled={loading}>
              <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
              {t("plugins.refresh")}
            </button>
          }
        >
          {t("plugins.installedPlugins")}
        </SectionTitle>

        {rows.length === 0 ? (
          <EmptyState
            icon={<Puzzle className="w-5 h-5" />}
            title={t("plugins.empty.title")}
            description={t("plugins.empty.description")}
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
                      {p.enabled ? t("plugins.status.enabled") : t("plugins.status.disabled")}
                    </span>
                  </div>
                  {p.description && <p className="text-sm text-muted leading-relaxed">{p.description}</p>}
                  {Array.isArray(p.provides) && p.provides.length > 0 && (
                    <div className="flex flex-wrap gap-1.5 mt-2">
                      {p.provides.map((item) => (
                        <span key={item} className="tag-accent">
                          {provideLabel(item)}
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
                  {p.enabled ? t("plugins.toggle.disable") : t("plugins.toggle.enable")}
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>
    </Page>
  );
}
