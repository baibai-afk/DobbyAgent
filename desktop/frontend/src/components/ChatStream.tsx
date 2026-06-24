import { useState } from "react";
import { AgentEvent, PausedPayload } from "../api/client";

const TYPE_LABEL: Record<string, string> = {
  thought: "思考",
  tool_call: "工具",
  tool_result: "结果",
  final: "完成",
  error: "错误",
  status: "状态",
  goal_status: "Goal 状态",
  goal_resume: "Goal 继续",
};

export function ChatStream({ events }: { events: AgentEvent[] }) {
  if (!events.length) return null;
  return (
    <div className="flex-1 overflow-y-auto px-6 py-4 space-y-3">
      {events.map((ev, i) => (
        <div
          key={i}
          className={`rounded-xl border border-border bg-white p-3 text-sm ${
            ev.type === "final" ? "border-emerald-200 bg-emerald-50" : ""
          } ${ev.type === "error" ? "border-red-200 bg-red-50" : ""} ${
            ev.type === "goal_status" || ev.type === "goal_resume" ? "border-emerald-200 bg-emerald-50/50" : ""
          }`}
        >
          <div className="text-xs text-muted mb-1">{TYPE_LABEL[ev.type] || ev.type}</div>
          <pre className="whitespace-pre-wrap font-sans m-0">{ev.content}</pre>
        </div>
      ))}
    </div>
  );
}

export function ApprovalModal({
  paused,
  onApprove,
  onDeny,
  onAnswer,
}: {
  paused: PausedPayload;
  onApprove: (ok: boolean) => void;
  onDeny: () => void;
  onAnswer: (text: string) => void;
}) {
  const [answer, setAnswer] = useState("");

  if (paused.kind === "ask_user") {
    return (
      <div className="fixed inset-0 bg-black/30 flex items-center justify-center z-50">
        <div className="bg-white rounded-xl p-6 w-full max-w-md shadow-xl">
          <h3 className="font-semibold mb-2">Agent 提问</h3>
          <p className="text-sm text-gray-600 mb-4">
            {paused.question || String(paused.arguments?.question || "")}
          </p>
          <input
            className="w-full border border-border rounded-lg px-3 py-2 mb-3"
            value={answer}
            onChange={(e) => setAnswer(e.target.value)}
            placeholder="输入回答..."
          />
          <button
            className="w-full py-2 bg-accent text-white rounded-lg"
            onClick={() => onAnswer(answer)}
          >
            提交
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="fixed inset-0 bg-black/30 flex items-center justify-center z-50">
      <div className="bg-white rounded-xl p-6 w-full max-w-md shadow-xl">
        <h3 className="font-semibold mb-2">需要审批</h3>
        <p className="text-sm text-gray-600 mb-4">
          工具 <code>{paused.tool}</code> 请求执行权限
        </p>
        <div className="flex gap-2">
          <button className="flex-1 py-2 border rounded-lg" onClick={onDeny}>
            拒绝
          </button>
          <button
            className="flex-1 py-2 bg-accent text-white rounded-lg"
            onClick={() => onApprove(true)}
          >
            批准
          </button>
        </div>
      </div>
    </div>
  );
}
