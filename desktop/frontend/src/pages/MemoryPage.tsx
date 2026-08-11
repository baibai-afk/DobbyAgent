import { useCallback, useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";
import { getMemory, listProposals, memoryAction } from "../api/client";
import { Page } from "./SkillsPage";

type MemoryData = {
  path?: string;
  content?: string;
  vector_backend?: string;
  tiered_recall?: boolean;
  stats?: Record<string, number>;
};

const ACTIONS = [
  {
    id: "index" as const,
    title: "重建索引",
    desc: "把 MEMORY.md 写入向量库，对话时 Agent 能检索到这些内容",
  },
  {
    id: "export" as const,
    title: "导出备份",
    desc: "打包全部记忆到 .agent/backups/ 下的 zip 文件",
  },
  {
    id: "cluster" as const,
    title: "聚类整理",
    desc: "合并相似的记忆条目，减少重复",
  },
  {
    id: "decay" as const,
    title: "衰减维护",
    desc: "清理长期未使用、权重较低的记忆",
  },
];

function formatResult(action: string, result: Record<string, unknown>): string {
  if (action === "index" && result.indexed) return `已索引：${result.indexed}`;
  if (action === "export" && result.path) return `已导出至 ${result.path}（${result.files ?? "?"} 个文件）`;
  if (action === "cluster" && typeof result.clustered === "number")
    return result.clustered ? `已聚类 ${result.clustered} 条` : "没有需要聚类的条目";
  if (action === "decay" && typeof result.decayed === "number")
    return result.decayed ? `已衰减 ${result.decayed} 条` : "没有需要衰减的条目";
  return "操作完成";
}

export function MemoryPage() {
  const [data, setData] = useState<MemoryData | null>(null);
  const [proposals, setProposals] = useState<Array<Record<string, unknown>>>([]);
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const reload = useCallback(async () => {
    setLoading(true);
    try {
      const [mem, props] = await Promise.all([getMemory(), listProposals()]);
      setData(mem as MemoryData);
      setProposals(props);
    } catch {
      setData(null);
      setProposals([]);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void reload();
  }, [reload]);

  const act = async (action: (typeof ACTIONS)[number]["id"]) => {
    setBusy(action);
    setMsg("");
    try {
      const r = (await memoryAction(action)) as Record<string, unknown>;
      setMsg(formatResult(action, r));
      await reload();
    } catch (e) {
      setMsg(String(e));
    } finally {
      setBusy(null);
    }
  };

  const stats = data?.stats || {};
  const content = String(data?.content || "").trim();
  const isEmpty = !content;

  return (
    <Page title="记忆">
      <div className="overflow-y-auto h-full space-y-6 pb-6">
        {/* 说明 */}
        <div className="card p-4 bg-blue-50/50 border-blue-100">
          <h3 className="text-sm font-medium mb-2">这是什么？</h3>
          <p className="text-sm text-foreground-muted leading-relaxed">
            记忆是 Agent 的<strong>长期笔记</strong>，保存在工作区的{" "}
            <code className="text-xs bg-card-elevated px-1 py-0.5 rounded border border-border">.agent/MEMORY.md</code>
            。对话时 Agent 会自动读取其中的用户偏好、项目背景、约定等信息；你也可以在聊天里让 Agent 帮你更新记忆。
          </p>
        </div>

        {/* 状态 */}
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
          <StatCard label="向量片段" value={String(stats.chunks ?? 0)} />
          <StatCard label="文档数" value={String(stats.documents ?? 0)} />
          <StatCard label="向量后端" value={String(data?.vector_backend || "—")} />
          <StatCard label="分层召回" value={data?.tiered_recall ? "已开启" : "未开启"} />
        </div>

        {/* 操作 */}
        <section>
          <h3 className="text-sm font-medium mb-3">维护操作</h3>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            {ACTIONS.map((a) => (
              <button
                key={a.id}
                type="button"
                className="card p-4 text-left hover:border-accent/40 hover:bg-border/20 transition-colors disabled:opacity-50"
                disabled={busy !== null}
                onClick={() => void act(a.id)}
              >
                <div className="font-medium text-sm mb-1">
                  {busy === a.id ? "处理中…" : a.title}
                </div>
                <div className="text-xs text-muted leading-relaxed">{a.desc}</div>
              </button>
            ))}
          </div>
          {msg && <p className="text-sm text-emerald-700 mt-3">{msg}</p>}
        </section>

        {/* MEMORY.md 预览 */}
        <section>
          <div className="flex items-center justify-between mb-2">
            <div>
              <h3 className="text-sm font-medium">MEMORY.md 内容</h3>
              {data?.path && (
                <p className="text-[11px] text-muted font-mono truncate max-w-xl" title={data.path}>
                  {data.path}
                </p>
              )}
            </div>
            <button className="btn-sm flex items-center gap-1" onClick={() => void reload()} disabled={loading}>
              <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
              刷新
            </button>
          </div>
          <div className="card p-4 min-h-[120px] max-h-72 overflow-y-auto">
            {isEmpty ? (
              <p className="text-sm text-muted">
                暂无内容。在对话中说「记住我喜欢用 TypeScript」或「更新 MEMORY.md」，Agent 会帮你写入。
              </p>
            ) : (
              <pre className="text-sm whitespace-pre-wrap font-sans text-foreground m-0">{content}</pre>
            )}
          </div>
        </section>

        {/* 草稿提案 */}
        <section>
          <h3 className="text-sm font-medium mb-1">整理建议（草稿）</h3>
          <p className="text-xs text-muted mb-3">
            Agent 在空闲时会分析记忆并生成整理建议，供你审阅后决定是否采纳。
          </p>
          {proposals.length === 0 ? (
            <p className="text-sm text-muted card p-4">暂无草稿建议。</p>
          ) : (
            <ul className="space-y-2">
              {proposals.map((p) => (
                <li key={String(p.id)} className="card p-3">
                  <div className="font-medium text-sm">{String(p.title || "未命名")}</div>
                  <div className="text-sm text-muted mt-1">{String(p.rationale || "")}</div>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
    </Page>
  );
}

function StatCard({ label, value }: { label: string; value: string }) {
  return (
    <div className="card p-3 text-center">
      <div className="text-lg font-semibold">{value}</div>
      <div className="text-xs text-muted mt-0.5">{label}</div>
    </div>
  );
}
