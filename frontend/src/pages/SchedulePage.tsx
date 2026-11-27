import { useEffect, useMemo, useState } from "react";
import { Clock } from "lucide-react";
import { createSchedule, deleteSchedule, listSchedules, runSchedule } from "../api/client";
import { EmptyState, FieldLabel, Page, StatusBanner } from "../components/ui";
import { useI18n } from "../context/LocaleContext";

const CRON_IDS = ["daily_9am", "daily_8am", "morning_brief", "nightly_2am", "weekly_mon_10am"] as const;

const CRON_PRESETS: Record<(typeof CRON_IDS)[number], string> = {
  daily_9am: "0 9 * * *",
  daily_8am: "0 8 * * *",
  morning_brief: "0 8 * * 1-5",
  nightly_2am: "0 2 * * *",
  weekly_mon_10am: "0 10 * * 1",
};

function taskLabel(job: Record<string, unknown>): string {
  const prompt = String(job.prompt || "").trim();
  if (!prompt) return "—";
  if (prompt.length > 60) return `${prompt.slice(0, 60)}…`;
  return prompt;
}

export function SchedulePage() {
  const { t } = useI18n();
  const [jobs, setJobs] = useState<Array<Record<string, unknown>>>([]);
  const [name, setName] = useState("");
  const [cron, setCron] = useState<(typeof CRON_IDS)[number]>("daily_9am");
  const [prompt, setPrompt] = useState("");
  const [msg, setMsg] = useState("");
  const [msgOk, setMsgOk] = useState(true);

  const cronOptions = useMemo(
    () => CRON_IDS.map((id) => ({ id, label: t(`schedule.cron.${id}`) })),
    [t],
  );

  const cronLabels = useMemo(
    () => Object.fromEntries(cronOptions.map((c) => [c.id, c.label])),
    [cronOptions],
  );

  const timeLabel = (job: Record<string, unknown>): string => {
    const jobCron = String(job.cron || "");
    for (const id of CRON_IDS) {
      if (CRON_PRESETS[id] === jobCron) return cronLabels[id];
    }
    return jobCron || "—";
  };

  const reload = () => listSchedules().then(setJobs).catch(() => setJobs([]));
  useEffect(() => {
    reload();
  }, []);

  const onCreate = async () => {
    if (!prompt.trim()) {
      setMsgOk(false);
      setMsg(t("schedule.messages.enterTask"));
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
      setMsg(t("schedule.messages.created"));
      setName("");
      setPrompt("");
      reload();
    } catch (e) {
      setMsgOk(false);
      setMsg(String(e));
    }
  };

  return (
    <Page title={t("schedule.pageTitle")} subtitle={t("schedule.pageSubtitle")}>
      <section className="card p-4 space-y-4">
        <label className="block text-sm">
          <FieldLabel>{t("schedule.fields.task")}</FieldLabel>
          <textarea
            className="input min-h-[96px]"
            placeholder={t("schedule.placeholders.task")}
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
          />
        </label>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <label className="text-sm block">
            <FieldLabel>{t("schedule.fields.schedule")}</FieldLabel>
            <select className="input" value={cron} onChange={(e) => setCron(e.target.value as typeof cron)}>
              {cronOptions.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.label}
                </option>
              ))}
            </select>
          </label>
          <label className="text-sm block">
            <FieldLabel>{t("schedule.fields.name")}</FieldLabel>
            <input
              className="input"
              placeholder={t("schedule.placeholders.name")}
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
          </label>
        </div>
        <button className="btn" onClick={() => void onCreate()} disabled={!prompt.trim()}>
          {t("schedule.createTask")}
        </button>
        <StatusBanner message={msg} tone={msgOk ? "success" : "error"} />
      </section>

      <div className="card overflow-hidden">
        <table className="data-table">
          <thead>
            <tr>
              <th>{t("schedule.table.task")}</th>
              <th>{t("schedule.table.schedule")}</th>
              <th>{t("schedule.table.name")}</th>
              <th className="w-28">{t("schedule.table.actions")}</th>
            </tr>
          </thead>
          <tbody>
            {jobs.length === 0 && (
              <tr>
                <td colSpan={4}>
                  <EmptyState
                    icon={<Clock className="w-5 h-5" />}
                    title={t("schedule.empty.title")}
                    description={t("schedule.empty.description")}
                  />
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
                        void runSchedule(String(j.id)).then(() => setMsg(t("schedule.messages.runStarted")));
                      }}
                    >
                      {t("common.run")}
                    </button>
                    <button
                      className="btn-danger"
                      onClick={() => void deleteSchedule(String(j.id)).then(reload)}
                    >
                      {t("common.delete")}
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
