import { useCallback, useEffect, useMemo, useState } from "react";
import { RefreshCw } from "lucide-react";
import { Link } from "react-router-dom";
import { getMemory, listProposals, memoryAction, patchMemoryContent, applyProposal, dismissProposal } from "../api/client";
import { InfoCallout, Page, SectionTitle, StatCard, StatusBanner } from "../components/ui";
import { useI18n } from "../context/LocaleContext";
import type { TranslateFn } from "../i18n";

type MemoryData = {
  path?: string;
  content?: string;
  vector_backend?: string;
  tiered_recall?: boolean;
  cross_memory_enabled?: boolean;
  memory_auto_recall?: boolean;
  stats?: Record<string, number>;
};

const ACTION_IDS = ["index", "export", "cluster", "decay"] as const;
type ActionId = (typeof ACTION_IDS)[number];

const DEFAULT_MEMORY_TEMPLATE = `# User

# Project

# Conventions

`;

function contentForEditor(raw: string | undefined): string {
  const trimmed = String(raw || "").trim();
  return trimmed || DEFAULT_MEMORY_TEMPLATE;
}

function formatResult(action: ActionId, result: Record<string, unknown>, t: TranslateFn): string {
  if (action === "index" && result.indexed) return t("memory.results.indexed", { count: String(result.indexed) });
  if (action === "export" && result.path)
    return t("memory.results.exported", { path: String(result.path), files: String(result.files ?? "?") });
  if (action === "cluster" && typeof result.clustered === "number")
    return result.clustered
      ? t("memory.results.clustered", { count: String(result.clustered) })
      : t("memory.results.noCluster");
  if (action === "decay" && typeof result.decayed === "number")
    return result.decayed
      ? t("memory.results.decayed", { count: String(result.decayed) })
      : t("memory.results.noDecay");
  return t("memory.results.actionCompleted");
}

function SettingStatus({
  label,
  enabled,
  enabledLabel,
  disabledLabel,
}: {
  label: string;
  enabled: boolean;
  enabledLabel: string;
  disabledLabel: string;
}) {
  return (
    <span className="inline-flex items-center gap-1.5 text-xs">
      <span className="text-muted">{label}</span>
      <span
        className={`rounded-full px-2 py-0.5 font-medium ${
          enabled
            ? "bg-emerald-500/15 text-emerald-400 border border-emerald-500/30"
            : "bg-card-elevated text-muted border border-border"
        }`}
      >
        {enabled ? enabledLabel : disabledLabel}
      </span>
    </span>
  );
}

export function MemoryPage() {
  const { t } = useI18n();
  const [data, setData] = useState<MemoryData | null>(null);
  const [proposals, setProposals] = useState<Array<Record<string, unknown>>>([]);
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [draft, setDraft] = useState(DEFAULT_MEMORY_TEMPLATE);
  const [savedDraft, setSavedDraft] = useState(DEFAULT_MEMORY_TEMPLATE);
  const [savingContent, setSavingContent] = useState(false);

  const [proposalBusy, setProposalBusy] = useState<string | null>(null);

  const applyMemoryContent = useCallback((mem: MemoryData | null) => {
    const next = contentForEditor(mem?.content);
    setDraft(next);
    setSavedDraft(next);
  }, []);

  const reload = useCallback(async () => {
    setLoading(true);
    try {
      const [mem, props] = await Promise.all([getMemory(), listProposals()]);
      setData(mem as MemoryData);
      applyMemoryContent(mem as MemoryData);
      setProposals(props);
    } catch {
      setData(null);
      applyMemoryContent(null);
      setProposals([]);
    } finally {
      setLoading(false);
    }
  }, [applyMemoryContent]);

  useEffect(() => {
    void reload();
  }, [reload]);

  const act = async (action: ActionId) => {
    setBusy(action);
    setMsg("");
    try {
      const r = (await memoryAction(action)) as Record<string, unknown>;
      setMsg(formatResult(action, r, t));
      await reload();
    } catch (e) {
      setMsg(String(e));
    } finally {
      setBusy(null);
    }
  };

  const onProposalAction = async (id: string, action: "apply" | "dismiss") => {
    setProposalBusy(id);
    setMsg("");
    try {
      if (action === "apply") {
        await applyProposal(id);
        setMsg(t("memory.results.proposalApplied"));
      } else {
        await dismissProposal(id);
        setMsg(t("memory.results.proposalDismissed"));
      }
      await reload();
    } catch (e) {
      setMsg(String(e));
    } finally {
      setProposalBusy(null);
    }
  };

  const saveContent = async () => {
    setSavingContent(true);
    setMsg("");
    try {
      const updated = (await patchMemoryContent(draft)) as MemoryData;
      setData(updated);
      const next = contentForEditor(updated.content);
      setDraft(next);
      setSavedDraft(next);
      setMsg(t("memory.editor.saved"));
    } catch (e) {
      setMsg(String(e));
    } finally {
      setSavingContent(false);
    }
  };

  const resetDraft = () => {
    setDraft(savedDraft);
    setMsg("");
  };

  const dirty = useMemo(() => draft !== savedDraft, [draft, savedDraft]);

  const stats = data?.stats || {};
  const crossMemoryEnabled = Boolean(data?.cross_memory_enabled);
  const autoRecallEnabled = Boolean(data?.memory_auto_recall);
  const tieredRecallEnabled = Boolean(data?.tiered_recall);

  return (
    <Page title={t("memory.pageTitle")} subtitle={t("memory.pageSubtitle")}>
      <InfoCallout title={t("memory.infoCallout.title")}>
        <p>
          {t("memory.infoCallout.part1")}{" "}
          <strong className="text-foreground">{t("memory.infoCallout.longTermNotes")}</strong>
          {t("memory.infoCallout.part2")}{" "}
          <code className="text-xs bg-card-elevated px-1 py-0.5 rounded-control border border-border">.agent/MEMORY.md</code>
          . {t("memory.infoCallout.part3")}
        </p>
      </InfoCallout>

      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        <StatCard label={t("memory.stats.vectorChunks")} value={String(stats.chunks ?? 0)} />
        <StatCard label={t("memory.stats.documents")} value={String(stats.documents ?? 0)} />
        <StatCard label={t("memory.stats.vectorBackend")} value={String(data?.vector_backend || "—")} />
        <StatCard
          label={t("memory.stats.tieredRecall")}
          value={tieredRecallEnabled ? t("memory.stats.enabled") : t("memory.stats.disabled")}
        />
      </div>

      <section>
        <h3 className="text-sm font-medium mb-3">{t("memory.maintenance")}</h3>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          {ACTION_IDS.map((id) => (
            <button
              key={id}
              type="button"
              className="card-hover p-4 text-left disabled:opacity-50"
              disabled={busy !== null}
              onClick={() => void act(id)}
            >
              <div className="font-medium text-sm mb-1">
                {busy === id ? t("memory.processing") : t(`memory.actions.${id}.title`)}
              </div>
              <div className="text-xs text-muted leading-relaxed">{t(`memory.actions.${id}.desc`)}</div>
            </button>
          ))}
        </div>
      </section>

      <section>
        <SectionTitle
          action={
            <button className="btn-sm flex items-center gap-1" onClick={() => void reload()} disabled={loading}>
              <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
              {t("memory.refresh")}
            </button>
          }
        >
          {t("memory.contentTitle")}
        </SectionTitle>
        {data?.path && (
          <p className="text-[11px] text-muted font-mono truncate max-w-xl mb-2 -mt-1" title={data.path}>
            {data.path}
          </p>
        )}

        <div className="card p-4 mb-3 space-y-3">
          <p className="text-xs font-medium text-foreground">{t("memory.editor.settingsTitle")}</p>
          <div className="flex flex-wrap gap-x-4 gap-y-2">
            <SettingStatus
              label={t("memory.editor.crossMemory")}
              enabled={crossMemoryEnabled}
              enabledLabel={t("memory.editor.enabled")}
              disabledLabel={t("memory.editor.disabled")}
            />
            <SettingStatus
              label={t("memory.editor.autoRecall")}
              enabled={autoRecallEnabled}
              enabledLabel={t("memory.editor.enabled")}
              disabledLabel={t("memory.editor.disabled")}
            />
            <SettingStatus
              label={t("memory.editor.tieredRecall")}
              enabled={tieredRecallEnabled}
              enabledLabel={t("memory.editor.enabled")}
              disabledLabel={t("memory.editor.disabled")}
            />
          </div>
          {!crossMemoryEnabled ? (
            <p className="text-xs text-amber-300/90 leading-relaxed">{t("memory.editor.crossMemoryOff")}</p>
          ) : null}
          {crossMemoryEnabled && !autoRecallEnabled && !tieredRecallEnabled ? (
            <p className="text-xs text-muted leading-relaxed">{t("memory.editor.autoRecallOff")}</p>
          ) : null}
          {tieredRecallEnabled ? (
            <p className="text-xs text-muted leading-relaxed">{t("memory.editor.tieredRecallNote")}</p>
          ) : null}
          <Link to="/settings" className="text-xs text-accent hover:underline">
            {t("memory.editor.openSettings")}
          </Link>
        </div>

        <div className="card p-4 space-y-3">
          <textarea
            className="input w-full min-h-[280px] font-mono text-sm resize-y"
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            spellCheck={false}
            disabled={loading}
          />
          <div className="flex flex-wrap gap-2">
            <button type="button" className="btn-sm" disabled={!dirty || savingContent || loading} onClick={() => void saveContent()}>
              {savingContent ? t("memory.editor.saving") : t("memory.editor.save")}
            </button>
            <button type="button" className="btn-ghost" disabled={!dirty || savingContent || loading} onClick={resetDraft}>
              {t("memory.editor.reset")}
            </button>
          </div>
        </div>
        <StatusBanner message={msg} tone="success" />
      </section>

      <section>
        <h3 className="text-sm font-medium mb-1">{t("memory.proposals.title")}</h3>
        <p className="text-xs text-muted mb-3">{t("memory.proposals.description")}</p>
        {proposals.length === 0 ? (
          <p className="text-sm text-muted card p-4">{t("memory.proposals.empty")}</p>
        ) : (
          <ul className="space-y-2">
            {proposals.map((p) => (
              <li key={String(p.id)} className="card p-3">
                <div className="font-medium text-sm">{String(p.title || t("memory.proposals.untitled"))}</div>
                <div className="text-sm text-muted mt-1">{String(p.rationale || "")}</div>
                {Array.isArray(p.steps) && (p.steps as string[]).length > 0 && (
                  <ul className="mt-2 text-xs text-muted list-disc pl-4 space-y-0.5">
                    {(p.steps as string[]).slice(0, 5).map((step, i) => (
                      <li key={i}>{step}</li>
                    ))}
                  </ul>
                )}
                <div className="flex gap-2 mt-3">
                  <button
                    type="button"
                    className="btn-sm"
                    disabled={proposalBusy !== null}
                    onClick={() => void onProposalAction(String(p.id), "apply")}
                  >
                    {proposalBusy === String(p.id) ? t("memory.processing") : t("memory.proposals.apply")}
                  </button>
                  <button
                    type="button"
                    className="btn-ghost"
                    disabled={proposalBusy !== null}
                    onClick={() => void onProposalAction(String(p.id), "dismiss")}
                  >
                    {t("memory.proposals.dismiss")}
                  </button>
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>
    </Page>
  );
}
