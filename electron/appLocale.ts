export type AppLocale = "en" | "zh";

let appLocale: AppLocale = "en";

export function getAppLocale(): AppLocale {
  return appLocale;
}

export function setAppLocale(locale: string): AppLocale {
  appLocale = locale === "zh" ? "zh" : "en";
  return appLocale;
}

export function clipboardNotificationText(label: string): { title: string; body: string } {
  if (appLocale === "zh") {
    return {
      title: "智能剪贴板捕获",
      body: `检测到 ${label}。发送给 Orion 分析？`,
    };
  }
  return {
    title: "Smart clipboard capture",
    body: `Detected ${label}. Send to Orion for analysis?`,
  };
}
