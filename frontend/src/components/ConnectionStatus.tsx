import { useEffect, useState } from "react";
import { getHealth } from "../api/client";

export function ConnectionStatus() {
  const [online, setOnline] = useState<boolean | null>(null);

  useEffect(() => {
    let cancelled = false;
    const check = () => {
      getHealth()
        .then(() => {
          if (!cancelled) setOnline(true);
        })
        .catch(() => {
          if (!cancelled) setOnline(false);
        });
    };
    check();
    const id = window.setInterval(check, 15000);
    return () => {
      cancelled = true;
      window.clearInterval(id);
    };
  }, []);

  if (online === null) return null;

  return (
    <div
      className="connection-status"
      title={online ? "Desktop API 已连接" : "Desktop API 离线，请确认后端已启动"}
    >
      <span
        className={`w-1.5 h-1.5 rounded-full shrink-0 ${
          online ? "bg-accent shadow-[0_0_4px_rgba(38,196,133,0.4)]" : "bg-red-400"
        }`}
      />
      <span className="truncate">{online ? "在线" : "离线"}</span>
    </div>
  );
}
