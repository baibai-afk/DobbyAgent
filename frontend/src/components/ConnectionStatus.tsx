import { useEffect, useState } from "react";
import { getHealth } from "../api/client";
import { useI18n } from "../context/LocaleContext";

export function ConnectionStatus() {
  const { t } = useI18n();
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
      title={online ? t("sidebar.connectionOnline") : t("sidebar.connectionOffline")}
    >
      <span
        className={`w-1.5 h-1.5 rounded-full shrink-0 ${
          online ? "bg-accent status-dot-online" : "bg-red-400"
        }`}
      />
      <span className="truncate">{online ? t("sidebar.online") : t("sidebar.offline")}</span>
    </div>
  );
}
