import { useEffect, useMemo, useState } from "react";
import { Pause, Play, RotateCcw } from "lucide-react";
import { getRunDetail, listRuns, type RunEvent, type RunSummary } from "../api/client";
import { useI18n } from "../context/LocaleContext";
import { EmptyState, Page, StatusBanner } from "../components/ui";
import type { MessageKey } from "../i18n";

const PLAY_INTERVAL_MS = 350;

const STATUS_KEYS: Record<string, MessageKey> = {
  running: "runs.statusRunning",
  completed: "runs.statusCompleted",
  paused: "runs.statusPaused",
  finished: "runs.statusFinished",
  empty: "runs.statusEmpty",
  interrupted: "runs.statusInterrupted",
  error: "runs.statusError",
};

const EVENT_TONE: Record<string, string> = {
  final: "text-emerald-400",
  error: "text-red-400",
  interrupted: "text-amber-400",
  tool_call: "text-sky-400",
  tool_result: "text-foreground-muted",
  status: "text-muted",
  goal_status: "text-violet-400",
};

function formatTime(seconds?: number): string {
  if (!seconds) return "—";
  return new Date(seconds * 1000).toLocaleString();
}

function formatDuration(meta: RunSummary): string {
  if (!meta.started_at || !meta.finished_at) return "—";
  const delta = Math.max(0, meta.finished_at - meta.started_at);
  return delta < 60 ? `${delta.toFixed(1)}s` : `${(delta / 60).toFixed(1)}m`;
}

/**
 * Replay UI for recorded runs. The event log is already on disk
 * (``<workspace>/.agent/runs/<id>/events.jsonl``); this just steps through it.
 */
export function RunsPage() {
  const { t } = useI18n();
  const [runs, setRuns] = useState<RunSummary[]>([]);
  const [enabled, setEnabled] = useState(true);
  const [loading, setLoading] = useState(true);
  const [selected, setSelected] = useState<string | null>(null);
  const [detail, setDetail] = useState<{
    meta: RunSummary;
    events: RunEvent[];
    children: RunSummary[];
  } | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [cursor, setCursor] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [typeFilter, setTypeFilter] = useState<string>("all");

  useEffect(() => {
    listRuns(100)
      .then((payload) => {
        setEnabled(payload.enabled);
        setRuns(payload.runs);
        setSelected((prev) => prev ?? payload.runs[0]?.run_id ?? null);
      })
      .catch(() => {
        setRuns([]);
        setEnabled(false);
      })
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    if (!selected) {
      setDetail(null);
      return;
    }
    setDetailLoading(true);
    setPlaying(false);
    getRunDetail(selected)
      .then((payload) => {
        setDetail(payload);
        setCursor(payload.events.length);
        setTypeFilter("all");
      })
      .catch(() => setDetail(null))
      .finally(() => setDetailLoading(false));
  }, [selected]);

  useEffect(() => {
    if (!playing || !detail) return;
    if (cursor >= detail.events.length) {
      setPlaying(false);
      return;
    }
    const timer = window.setTimeout(() => setCursor((value) => value + 1), PLAY_INTERVAL_MS);
    return () => window.clearTimeout(timer);
  }, [playing, cursor, detail]);

  const eventTypes = useMemo(() => {
    if (!detail) return [] as string[];
    return Array.from(new Set(detail.events.map((event) => event.type))).sort();
  }, [detail]);

  const visible = useMemo(() => {
    if (!detail) return [] as RunEvent[];
    const upTo = detail.events.slice(0, cursor);
    if (typeFilter === "all") return upTo;
    return upTo.filter((event) => event.type === typeFilter);
  }, [detail, cursor, typeFilter]);

  const onReplay = () => {
    if (!detail) return;
    setCursor(0);
    setPlaying(true);
  };

  return (
    <Page title={t("runs.title")} subtitle={t("runs.subtitle")}>
      {!enabled ? (
        <StatusBanner message={t("runs.disabled")} tone="error" />
      ) : loading ? (
        <p className="text-sm text-muted">{t("runs.loading")}</p>
      ) : runs.length === 0 ? (
        <EmptyState title={t("runs.empty")} />
      ) : (
        <div className="flex h-[calc(100vh-190px)] gap-4">
          <aside className="w-72 shrink-0 overflow-y-auto pr-1">
            {runs.map((run) => {
              const statusKey = run.status ? STATUS_KEYS[run.status] : undefined;
              const active = selected === run.run_id;
              return (
                <button
                  key={run.run_id}
                  type="button"
                  onClick={() => setSelected(run.run_id)}
                  className={`mb-1.5 w-full rounded-card border px-3 py-2.5 text-left transition-colors ${
                    active
                      ? "border-accent/40 bg-accent/[0.10]"
                      : "border-border bg-card hover:bg-card-elevated"
                  }`}
                >
                  <div className="truncate text-sm text-foreground">
                    {run.goal || run.run_id}
                  </div>
                  <div className="mt-1 flex items-center gap-2 text-[11px] text-muted">
                    <span>{statusKey ? t(statusKey) : run.status || "—"}</span>
                    {run.role ? <span className="truncate">· {run.role}</span> : null}
                    <span className="ml-auto shrink-0">{formatDuration(run)}</span>
                  </div>
                </button>
              );
            })}
          </aside>

          <section className="flex min-w-0 flex-1 flex-col rounded-card border border-border bg-card">
            {!detail ? (
              <div className="flex flex-1 items-center justify-center p-6 text-sm text-muted">
                {detailLoading ? t("runs.detailLoading") : t("runs.selectRun")}
              </div>
            ) : (
              <>
                <header className="border-b border-border px-4 py-3">
                  <div className="truncate text-sm font-medium text-foreground">
                    {detail.meta.goal || detail.meta.run_id}
                  </div>
                  <div className="mt-1.5 grid grid-cols-2 gap-x-6 gap-y-1 text-[11px] text-muted sm:grid-cols-4">
                    <span>
                      {t("runs.metaModel")}: {detail.meta.model || "—"}
                    </span>
                    <span>
                      {t("runs.metaStatus")}:{" "}
                      {detail.meta.status
                        ? t(STATUS_KEYS[detail.meta.status] ?? "runs.statusFinished")
                        : "—"}
                    </span>
                    <span>{t("runs.metaStarted")}: {formatTime(detail.meta.started_at)}</span>
                    <span>{t("runs.metaDuration")}: {formatDuration(detail.meta)}</span>
                  </div>
                  {detail.children.length > 0 ? (
                    <div className="mt-2 text-[11px] text-muted">
                      {t("runs.children")}: {detail.children.length}
                    </div>
                  ) : null}
                </header>

                <div className="flex flex-wrap items-center gap-2 border-b border-border px-4 py-2.5">
                  <button
                    type="button"
                    className="btn-sm"
                    onClick={() => setPlaying((value) => !value)}
                    disabled={cursor >= detail.events.length && !playing}
                  >
                    {playing ? (
                      <>
                        <Pause className="h-3.5 w-3.5" /> {t("runs.pause")}
                      </>
                    ) : (
                      <>
                        <Play className="h-3.5 w-3.5" /> {t("runs.play")}
                      </>
                    )}
                  </button>
                  <button type="button" className="btn-sm" onClick={onReplay}>
                    <RotateCcw className="h-3.5 w-3.5" /> {t("runs.restart")}
                  </button>

                  <input
                    type="range"
                    min={0}
                    max={detail.events.length}
                    value={cursor}
                    onChange={(event) => {
                      setPlaying(false);
                      setCursor(Number(event.target.value));
                    }}
                    className="min-w-32 flex-1"
                  />
                  <span className="shrink-0 text-[11px] text-muted">
                    {t("runs.progress", {
                      current: cursor,
                      total: detail.events.length,
                    })}
                  </span>

                  <select
                    className="input py-1 text-xs"
                    value={typeFilter}
                    onChange={(event) => setTypeFilter(event.target.value)}
                    aria-label={t("runs.filterLabel")}
                  >
                    <option value="all">{t("runs.filterAll")}</option>
                    {eventTypes.map((type) => (
                      <option key={type} value={type}>
                        {type}
                      </option>
                    ))}
                  </select>
                </div>

                <div className="min-h-0 flex-1 overflow-y-auto px-4 py-3">
                  {visible.length === 0 ? (
                    <p className="py-6 text-center text-xs text-muted">—</p>
                  ) : (
                    <ul className="space-y-2">
                      {visible.map((event, index) => {
                        const step = event.metadata?.step;
                        const duration = event.metadata?.duration_ms;
                        return (
                          <li key={index} className="flex gap-3">
                            <div className="w-20 shrink-0 pt-0.5 text-[11px] text-muted">
                              {typeof step === "number" ? t("runs.stepHeading", { step }) : ""}
                            </div>
                            <div className="min-w-0 flex-1">
                              <div
                                className={`text-[11px] font-medium uppercase tracking-wide ${
                                  EVENT_TONE[event.type] ?? "text-muted"
                                }`}
                              >
                                {event.type}
                                {typeof duration === "number" && duration > 0 ? (
                                  <span className="ml-2 normal-case text-muted">
                                    {duration < 1000 ? `${duration}ms` : `${(duration / 1000).toFixed(1)}s`}
                                  </span>
                                ) : null}
                              </div>
                              {event.content ? (
                                <pre className="mt-0.5 whitespace-pre-wrap break-words text-xs text-foreground-muted">
                                  {event.content}
                                </pre>
                              ) : null}
                            </div>
                          </li>
                        );
                      })}
                    </ul>
                  )}
                </div>
              </>
            )}
          </section>
        </div>
      )}
    </Page>
  );
}
