import { useEffect, useRef, useState } from "react";
import { FileUp, FolderOpen, Trash2 } from "lucide-react";
import {
  KbDocument,
  kbCollections,
  kbDocuments,
  kbRemove,
  kbUpload,
  kbUploadFiles,
} from "../api/client";
import { Page } from "./SkillsPage";

export function KnowledgePage() {
  const [collections, setCollections] = useState<Array<{ collection: string; doc_count: number }>>([]);
  const [docs, setDocs] = useState<KbDocument[]>([]);
  const [selectedCollection, setSelectedCollection] = useState<string | null>(null);
  const [collection, setCollection] = useState("default");
  const [paths, setPaths] = useState("");
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const reload = async () => {
    const [colls, allDocs] = await Promise.all([kbCollections(), kbDocuments()]);
    setCollections(colls);
    setDocs(selectedCollection ? allDocs.filter((d) => d.collection === selectedCollection) : allDocs);
  };

  useEffect(() => {
    reload().catch(() => {});
  }, [selectedCollection]);

  const onUploadPaths = async () => {
    const list = paths.split(/[\n,]+/).map((p) => p.trim()).filter(Boolean);
    if (!list.length) {
      setMsg("请输入至少一个文件路径");
      return;
    }
    setBusy(true);
    try {
      const r = await kbUpload(list, collection);
      setMsg(r.uploaded.length ? `已上传 ${r.uploaded.length} 个文件` : r.errors.join("; "));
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
      setMsg(r.uploaded.length ? `已上传 ${r.uploaded.length} 个文件` : r.errors.join("; "));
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
        setMsg(r.uploaded.length ? `已上传 ${r.uploaded.length} 个文件` : r.errors.join("; "));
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
    if (!window.confirm(`确定删除「${doc.filename}」？`)) return;
    try {
      await kbRemove(doc.path);
      await reload();
      setMsg("已删除");
    } catch (e) {
      setMsg(String(e));
    }
  };

  return (
    <Page title="知识库">
      <div className="flex flex-col h-full min-h-0 gap-4">
        <p className="text-sm text-muted shrink-0">
          上传 PDF、Word、Markdown 等文档到知识库，Agent 对话时可通过 kb_search 检索这些内容。
        </p>

        <div className="flex gap-4 flex-1 min-h-0">
          <aside className="w-44 shrink-0 overflow-y-auto">
          <div className="text-xs font-medium text-muted uppercase mb-2">集合</div>
          <button
            onClick={() => setSelectedCollection(null)}
            className={`w-full text-left px-3 py-2 rounded-lg text-sm mb-1 ${
              selectedCollection === null ? "bg-accent text-white" : "hover:bg-border/30"
            }`}
          >
            全部
          </button>
          {collections.map((c) => (
            <button
              key={c.collection}
              onClick={() => setSelectedCollection(c.collection)}
              className={`w-full text-left px-3 py-2 rounded-lg text-sm mb-1 ${
                selectedCollection === c.collection ? "bg-accent text-white" : "hover:bg-border/30"
              }`}
            >
              {c.collection}
              <span className="text-xs opacity-70 ml-1">({c.doc_count})</span>
            </button>
          ))}
          {!collections.length && (
            <p className="text-xs text-muted px-3">暂无集合，上传后自动创建</p>
          )}
        </aside>

        <div className="flex-1 card overflow-auto min-h-0">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-border bg-card-elevated text-left">
                <th className="px-4 py-2 font-medium">文件名</th>
                <th className="px-4 py-2 font-medium w-28">集合</th>
                <th className="px-4 py-2 font-medium w-20">操作</th>
              </tr>
            </thead>
            <tbody>
              {docs.length === 0 && (
                <tr>
                  <td colSpan={3} className="px-4 py-12 text-center text-muted">
                    暂无文档，请在下方上传
                  </td>
                </tr>
              )}
              {docs.map((d) => (
                <tr key={d.path} className="border-b border-border last:border-0 hover:bg-border/20">
                  <td className="px-4 py-2 truncate" title={d.path}>
                    {d.filename}
                  </td>
                  <td className="px-4 py-2 text-muted">{d.collection}</td>
                  <td className="px-4 py-2">
                    <button
                      className="p-1 text-muted hover:text-red-600"
                      title="删除"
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
      </div>

      <div className="card shrink-0 p-4 space-y-3">
        <div className="text-sm font-medium">上传文档</div>
        <div className="flex flex-wrap gap-3 items-end">
          <label className="text-sm">
            <span className="text-muted block mb-1">目标集合</span>
            <input
              className="input w-40"
              placeholder="default"
              value={collection}
              onChange={(e) => setCollection(e.target.value)}
            />
          </label>
          <button className="btn flex items-center gap-1" disabled={busy} onClick={() => void onPickNative()}>
            <FolderOpen className="w-4 h-4" /> 选择文件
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
          <span className="text-muted block mb-1">或输入文件路径（逗号或换行分隔）</span>
          <textarea
            className="input min-h-[64px]"
            placeholder="D:\docs\manual.pdf  或  ./notes/readme.md"
            value={paths}
            onChange={(e) => setPaths(e.target.value)}
          />
        </label>
        <button className="btn flex items-center gap-1" disabled={busy || !paths.trim()} onClick={() => void onUploadPaths()}>
          <FileUp className="w-4 h-4" /> 上传
        </button>
        {msg && <p className="text-sm text-muted">{msg}</p>}
      </div>
      </div>
    </Page>
  );
}
