import { useEffect, useState } from "react";
import { createSchedule, deleteSchedule, listSchedules, runSchedule } from "../api/client";
import { EmptyState, FieldLabel, Page, StatusBanner } from "../components/ui";

const CRON_OPTIONS = [
  { id: "daily_9am", label: "每天 9:00" },
  { id: "daily_8am", label: "每天 8:00" },
  { id: "morning_brief", label: "工作日 8:00" },
  { id: "nightly_2am", label: "每天 2:00" },
  { id: "weekly_mon_10am", label: "每周一 10:00" },
];

const CRON_LABELS: Record<string, string> = Object.fromEntries(
  CRON_OPTIONS.map((c) => [c.id, c.label])
);

function taskLabel(job: Record<string, unknown>): string {
  const prompt = String(job.prompt || "").trim();
  if (!prompt) return "—";
  if (prompt.length > 60) return `${prompt.slice(0, 60)}…`;
  return prompt;
}

function timeLabel(job: Record<string, unknown>): string {
  const cron = String(job.cron || "");
  for (const [preset, label] of Object.entries(CRON_LABELS)) {
    const presetCron = {
      daily_9am: "0 9 * * *",
      daily_8am: "0 8 * * *",
      morning_brief: "0 8 * * 1-5",
      nightly_2am: "0 2 * * *",
      weekly_mon_10am: "0 10 * * 1",
    }[preset];
    if (presetCron === cron) return label;
  }
  return cron || "—";
}

export function SchedulePage() {
  const [jobs, setJobs] = useState<Array<Record<string, unknown>>>([]);
  const [name, setName] = useState("");
  const [cron, setCron] = useState("daily_9am");
  const [prompt, setPrompt] = useState("");
  const [msg, setMsg] = useState("");
  const [msgOk, setMsgOk] = useState(true);

  const reload = () => listSchedules().then(setJobs).catch(() => setJobs([]));
  useEffect(() => {
    reload();
  }, []);

  const onCreate = async () => {
    if (!prompt.trim()) {
      setMsgOk(false);
      setMsg("请输入任务内容");
      return;
    }
    try {
      await createSchedule({
        name: name.trim() || prompt.trim().slice(0, 40),
        cron,
        prompt: prompt.trim(),
        enabled: true,
      });
      setMsgOk(true);
      setMsg("已创建");
      setName("");
      setPrompt("");
      reload();
    } catch (e) {
      setMsgOk(false);
      setMsg(String(e));
    }
  };

  return (
    <Page title="调度" subtitle="按 cron 定时执行 Agent 任务，适合日报、巡检与自动化简报。">
      <section className="card p-4 space-y-4">
        <label className="block text-sm">
          <FieldLabel>任务</FieldLabel>
          <textarea
            className="input min-h-[96px]"
            placeholder="描述 Agent 要定期执行的任务，例如：检查项目 git 状态并生成简报"
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
          />
        </label>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <label className="text-sm block">
            <FieldLabel>时间</FieldLabel>
            <select className="input" value={cron} onChange={(e) => setCron(e.target.value)}>
              {CRON_OPTIONS.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.label}
                </option>
              ))}
            </select>
          </label>
          <label className="text-sm block">
            <FieldLabel>名称</FieldLabel>
            <input
              className="input"
              placeholder="可选，留空使用任务摘要"
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
          </label>
        </div>
        <button className="btn" onClick={() => void onCreate()} disabled={!prompt.trim()}>
          创建任务
        </button>
        <StatusBanner message={msg} tone={msgOk ? "success" : "error"} />
      </section>

      <div className="card overflow-hidden">
        <table className="data-table">
          <thead>
            <tr>
              <th>任务</th>
              <th>时间</th>
              <th>名称</th>
              <th className="w-28">操作</th>
            </tr>
          </thead>
          <tbody>
            {jobs.length === 0 && (
              <tr>
                <td colSpan={4}>
                  <EmptyState title="暂无调度任务" description="在上方填写任务内容与执行时间后创建。" />
                </td>
              </tr>
            )}
            {jobs.map((j) => (
              <tr key={String(j.id)}>
                <td className="max-w-md" title={String(j.prompt || "")}>
                  {taskLabel(j)}
                </td>
                <td className="text-muted">{timeLabel(j)}</td>
                <td>{String(j.name || "—")}</td>
                <td>
                  <div className="flex gap-2">
                    <button
                      className="btn-sm"
                      onClick={() => {
                        setMsgOk(true);
                        void runSchedule(String(j.id)).then(() => setMsg("已运行"));
                      }}
                    >
                      运行
                    </button>
                    <button
                      className="btn-danger"
                      onClick={() => void deleteSchedule(String(j.id)).then(reload)}
                    >
                      删除
                    </button>
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Page>
  );
}
