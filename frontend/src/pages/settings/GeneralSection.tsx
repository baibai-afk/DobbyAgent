import { useTheme } from "../../context/ThemeContext";
import { useI18n } from "../../context/LocaleContext";
import type { Locale } from "../../i18n";
import type { ThemePreference } from "../../lib/theme";

function ThemeAppearancePicker() {
  const { preference, setPreference } = useTheme();
  const { t } = useI18n();
  const options: { value: ThemePreference; label: string }[] = [
    { value: "dark", label: t("settings.theme.dark") },
    { value: "light", label: t("settings.theme.light") },
    { value: "system", label: t("settings.theme.system") },
  ];
  return (
    <div className="segmented-control" role="group" aria-label={t("settings.sections.appearance")}>
      {options.map((opt) => (
        <button
          key={opt.value}
          type="button"
          className={`segmented-item ${preference === opt.value ? "segmented-item-active" : ""}`}
          onClick={() => setPreference(opt.value)}
        >
          {opt.label}
        </button>
      ))}
    </div>
  );
}

function LanguagePicker() {
  const { locale, setLocale, t } = useI18n();
  const options: { value: Locale; label: string }[] = [
    { value: "en", label: t("settings.languageEnglish") },
    { value: "zh", label: t("settings.languageChinese") },
  ];
  return (
    <div className="segmented-control" role="group" aria-label={t("settings.language")}>
      {options.map((opt) => (
        <button
          key={opt.value}
          type="button"
          className={`segmented-item ${locale === opt.value ? "segmented-item-active" : ""}`}
          onClick={() => setLocale(opt.value)}
        >
          {opt.label}
        </button>
      ))}
    </div>
  );
}

export function AppearanceSection() {
  const { t } = useI18n();
  return (
    <section className="card p-4 space-y-3">
      <h3 className="text-sm font-medium">{t("settings.sections.appearance")}</h3>
      <p className="text-xs text-muted leading-relaxed">{t("settings.sections.appearanceDescription")}</p>
      <ThemeAppearancePicker />
    </section>
  );
}

export function LanguageSection() {
  const { t } = useI18n();
  return (
    <section className="card p-4 space-y-3">
      <h3 className="text-sm font-medium">{t("settings.sections.language")}</h3>
      <p className="text-xs text-muted leading-relaxed">{t("settings.languageDescription")}</p>
      <LanguagePicker />
    </section>
  );
}
