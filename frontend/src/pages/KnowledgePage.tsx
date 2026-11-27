import { useEffect, useMemo, useRef, useState } from "react";
import { BookOpen, ChevronDown, FileUp, FolderOpen, Trash2 } from "lucide-react";
import {
  KbDocument,
  kbCollections,
  kbDocuments,
  kbRemove,
  kbUpload,
  kbUploadFiles,
} from "../api/client";
import { Page, StatusBanner } from "../components/ui";
import { useI18n } from "../context/LocaleContext";

function formatBytes(size?: number | null) {
  if (size == null || size <= 0) return "—";
  if (size < 1024) return `${size} B`;
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`;
  return `${(size / (1024 * 1024)).toFixed(1)} MB`;
}

function formatUpdated(mtime?: number, indexedAt?: number, locale?: string) {
  const ts = mtime ?? indexedAt;
  if (!ts) return "—";
  return new Date(ts * 1000).toLocaleString(locale === "zh" ? "zh-CN" : "en-US", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function KnowledgePage() {
  const { t, locale } = useI18n();
  const [collections, setCollections] = useState<Array<{ collection: string; doc_count: number }>>([]);
  const [docs, setDocs] = useState<KbDocument[]>([]);
  const [selectedCollection, setSelectedCollection] = useState<string | null>(null);
  const [collection, setCollection] = useState("default");
  const [paths, setPaths] = useState("");
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const [uploadOpen, setUploadOpen] = useState(false);
  const [newCollectionOpen, setNewCollectionOpen] = useState(false);
  const [newCollectionName, setNewCollectionName] = useState("");
  const fileInputRef = useRef<HTMLInputElement>(null);

  const reload = async () => {
    const [colls, allDocs] = await Promise.all([kbCollections(), kbDocuments()]);
    setCollections(colls);
    setDocs(selectedCollection ? allDocs.filter((d) => d.collection === selectedCollection) : allDocs);
  };

  useEffect(() => {
    reload().catch(() => {});
  }, [selectedCollection]);

  const collectionOptions = useMemo(() => {
    const names = new Set(["default", ...collections.map((c) => c.collection)]);
    if (collection.trim()) names.add(collection.trim());
    return Array.from(names).sort((a, b) => a.localeCompare(b, locale === "zh" ? "zh-CN" : "en"));
  }, [collections, collection, locale]);

  const onUploadPaths = async () => {
    const list = paths
      .split(/[\n,]+/)
      .map((p) => p.trim())
      .filter(Boolean);
    if (!list.length) {
      setMsg(t("kb.messages.enterPath"));
      return;
    }
    setBusy(true);
    try {
      const r = await kbUpload(list, collection);
      setMsg(r.uploaded.length ? t("kb.messages.uploaded", { count: r.uploaded.length }) : r.errors.join("; "));
      setPaths("");
      await reload();
    } catch (e) {
      setMsg(String(e));
    } finally {
      setBusy(false);
    }
  };

  const onUploadFiles = async (files: FileList | File[]) => {
    const arr = Array.from(files);
    if (!arr.length) return;
    setBusy(true);
    try {
      const r = await kbUploadFiles(arr, collection);
      setMsg(r.uploaded.length ? t("kb.messages.uploaded", { count: r.uploaded.length }) : r.errors.join("; "));
      await reload();
    } catch (e) {
      setMsg(String(e));
    } finally {
      setBusy(false);
    }
  };

  const onPickNative = async () => {
    if (window.orionDesktop?.pickFiles) {
      const picked = await window.orionDesktop.pickFiles();
      if (!picked.length) return;
      setBusy(true);
      try {
        const r = await kbUpload(picked, collection);
        setMsg(r.uploaded.length ? t("kb.messages.uploaded", { count: r.uploaded.length }) : r.errors.join("; "));
        await reload();
      } catch (e) {
        setMsg(String(e));
      } finally {
        setBusy(false);
      }
      return;
    }
    fileInputRef.current?.click();
  };

  const onRemove = async (doc: KbDocument) => {
    if (!window.confirm(t("kb.messages.deleteConfirm", { filename: doc.filename }))) return;
    try {
      await kbRemove(doc.path);
      await reload();
      setMsg(t("kb.messages.deleted"));
    } catch (e) {
      setMsg(String(e));
    }
  };

  const onCreateCollection = () => {
    const name = newCollectionName.trim();
    if (!name) {
      setMsg(t("kb.messages.enterCollectionName"));
      return;
    }
    setCollection(name);
    setSelectedCollection(name);
    setNewCollectionOpen(false);
    setNewCollectionName("");
    setUploadOpen(true);
    setMsg(t("kb.messages.switchedCollection", { name }));
  };

  const filterItems = [
    { key: "__all__", label: t("kb.filterAll") },
    ...collections.map((c) => ({
      key: c.collection,
      label: c.collection,
    })),
  ];

  return (
    <Page title={t("kb.pageTitle")} subtitle={t("kb.pageSubtitle")}>
      <div className="flex flex-col h-full min-h-0 gap-4">
        {msg ? <StatusBanner message={msg} tone="neutral" /> : null}

        <div className="kb-collection-bar">
          <div className="mode-toggle min-w-0 max-w-full overflow-x-auto">
            {filterItems.map((item) => {
              const active =
                item.key === "__all__" ? selectedCollection === null : selectedCollection === item.key;
              return (
                <button
                  key={item.key}
                  type="button"
                  onClick={() =>
                    setSelectedCollection(item.key === "__all__" ? null : item.key)
                  }
                  className={`mode-toggle-btn whitespace-nowrap ${active ? "mode-toggle-btn-filled" : ""}`}
                >
                  {item.label}
                </button>
              );
            })}
          </div>
          <button
            type="button"
            className="btn-ghost shrink-0"
            title={t("kb.newCollectionHint")}
            onClick={() => {
              setNewCollectionName("");
              setNewCollectionOpen(true);
            }}
          >
            {t("kb.newCollection")}
          </button>
        </div>

        <div className="kb-table-panel">
          <table className="data-table kb-data-table">
            <thead>
              <tr>
                <th>{t("kb.table.filename")}</th>
                <th className="w-28">{t("kb.table.collection")}</th>
                <th className="w-24">{t("kb.table.size")}</th>
                <th className="w-40">{t("kb.table.updated")}</th>
                <th className="w-16">{t("kb.table.actions")}</th>
              </tr>
            </thead>
            <tbody>
              {docs.length === 0 && (
                <tr className="kb-data-table-empty hover:bg-transparent">
                  <td colSpan={5}>
                    <div className="flex flex-col items-center gap-2 py-8 text-muted">
                      <BookOpen className="h-6 w-6 opacity-60" />
                      <span className="text-sm">{t("kb.emptyTable")}</span>
                    </div>
                  </td>
                </tr>
              )}
              {docs.map((d) => (
                <tr key={d.path}>
                  <td className="truncate" title={d.path}>
                    {d.filename}
                  </td>
                  <td className="text-muted">{d.collection}</td>
                  <td className="text-muted tabular-nums">{formatBytes(d.size_bytes)}</td>
                  <td className="text-muted tabular-nums whitespace-nowrap">
                    {formatUpdated(d.mtime, d.indexed_at, locale)}
                  </td>
                  <td>
                    <button
                      className="p-1 text-muted hover:text-red-400"
                      title={t("common.delete")}
                      onClick={() => void onRemove(d)}
                    >
                      <Trash2 className="w-4 h-4" />
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <div className="kb-upload-panel">
          <button
            type="button"
            className="w-full flex items-center justify-between gap-3 px-4 py-3 text-sm font-medium text-foreground hover:bg-[var(--orion-hover-overlay-subtle)] transition-colors"
            onClick={() => setUploadOpen((v) => !v)}
            aria-expanded={uploadOpen}
          >
            <span className="flex items-center gap-2">
              <FileUp className="w-4 h-4 text-muted" />
              {t("kb.uploadDocuments")}
            </span>
            <ChevronDown
              className={`w-4 h-4 text-muted transition-transform ${uploadOpen ? "rotate-180" : ""}`}
            />
          </button>
          {uploadOpen ? (
            <div className="px-4 pb-4 space-y-4 pt-1">
              <div className="flex flex-wrap items-end gap-3 pt-3">
                <label className="text-sm min-w-[160px] flex-1 max-w-xs">
                  <span className="field-label">{t("kb.targetCollection")}</span>
                  <select
                    className="input w-full mt-1"
                    value={collection}
                    onChange={(e) => setCollection(e.target.value)}
                  >
                    {collectionOptions.map((name) => (
                      <option key={name} value={name}>
                        {name}
                      </option>
                    ))}
                  </select>
                </label>
                <button
                  type="button"
                  className="btn-outline flex items-center gap-1 shrink-0"
                  disabled={busy}
                  onClick={() => void onPickNative()}
                >
                  <FolderOpen className="w-4 h-4" /> {t("kb.chooseFiles")}
                </button>
                <input
                  ref={fileInputRef}
                  type="file"
                  multiple
                  className="hidden"
                  onChange={(e) => {
                    if (e.target.files?.length) void onUploadFiles(e.target.files);
                    e.target.value = "";
                  }}
                />
              </div>

              <label className="block text-sm">
                <span className="field-label">{t("kb.localPaths")}</span>
                <textarea
                  className="input min-h-[72px] mt-1 font-mono text-xs"
                  placeholder={t("kb.pathsPlaceholder")}
                  value={paths}
                  onChange={(e) => setPaths(e.target.value)}
                />
                <p className="mt-1.5 text-[11px] text-muted leading-relaxed">{t("kb.pathsHint")}</p>
              </label>

              <button
                type="button"
                className="btn flex items-center gap-1"
                disabled={busy || !paths.trim()}
                onClick={() => void onUploadPaths()}
              >
                <FileUp className="w-4 h-4" /> {t("kb.upload")}
              </button>
            </div>
          ) : null}
        </div>
      </div>

      {newCollectionOpen ? (
        <div
          className="fixed inset-0 bg-black/60 flex items-center justify-center z-[60]"
          onClick={() => setNewCollectionOpen(false)}
        >
          <div
            className="modal-surface w-full max-w-md"
            onClick={(e) => e.stopPropagation()}
            role="dialog"
            aria-modal="true"
          >
            <h3 className="font-semibold mb-4 text-foreground">{t("kb.newCollectionModal.title")}</h3>
            <input
              className="input w-full mb-4"
              placeholder={t("kb.newCollectionModal.placeholder")}
              value={newCollectionName}
              onChange={(e) => setNewCollectionName(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") onCreateCollection();
              }}
              autoFocus
            />
            <div className="flex gap-2">
              <button
                type="button"
                className="flex-1 py-2 border border-border rounded-control text-foreground-muted hover:bg-card-elevated transition-colors"
                onClick={() => setNewCollectionOpen(false)}
              >
                {t("common.cancel")}
              </button>
              <button
                type="button"
                className="flex-1 py-2 border border-border rounded-control text-foreground-muted hover:bg-card-elevated transition-colors"
                onClick={onCreateCollection}
              >
                {t("kb.newCollectionModal.create")}
              </button>
            </div>
          </div>
        </div>
      ) : null}
    </Page>
  );
}
