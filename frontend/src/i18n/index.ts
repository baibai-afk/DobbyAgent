import { en } from "./en";
import { zh } from "./zh";

export type Locale = "en" | "zh";

export const LOCALE_STORAGE_KEY = "orion_locale";
type Join<K extends string, P extends string> = P extends "" ? K : `${K}.${P}`;

type NestedKeyOf<T, Prefix extends string = ""> = T extends string
  ? never
  : {
      [K in keyof T & string]: T[K] extends string
        ? Prefix extends ""
          ? K
          : Join<Prefix, K>
        : NestedKeyOf<T[K], Prefix extends "" ? K : Join<Prefix, K>>;
    }[keyof T & string];

export type MessageKey = NestedKeyOf<typeof en>;

export type TranslateParams = Record<string, string | number>;

const MESSAGES: Record<Locale, Record<string, unknown>> = { en, zh };

function getNestedValue(obj: unknown, path: string): string | undefined {
  const parts = path.split(".");
  let current: unknown = obj;
  for (const part of parts) {
    if (!current || typeof current !== "object" || !(part in (current as object))) {
      return undefined;
    }
    current = (current as Record<string, unknown>)[part];
  }
  return typeof current === "string" ? current : undefined;
}

function interpolate(text: string, params?: TranslateParams): string {
  if (!params) return text;
  return text.replace(/\{(\w+)\}/g, (_, key: string) =>
    params[key] !== undefined ? String(params[key]) : `{${key}}`,
  );
}

export function translate(key: MessageKey, locale: Locale, params?: TranslateParams): string {
  const localized = getNestedValue(MESSAGES[locale], key);
  const fallback = getNestedValue(en, key);
  const text = localized ?? fallback ?? key;
  return interpolate(text, params);
}

export function isLocale(value: string | null | undefined): value is Locale {
  return value === "en" || value === "zh";
}

export function readStoredLocale(): Locale {
  try {
    const stored = localStorage.getItem(LOCALE_STORAGE_KEY);
    if (isLocale(stored)) return stored;
  } catch {
    /* ignore */
  }
  if (typeof navigator !== "undefined") {
    const lang = navigator.language.toLowerCase();
    if (lang.startsWith("zh")) return "zh";
  }
  return "en";
}

export type TranslateFn = (key: MessageKey, params?: TranslateParams) => string;

export function createTranslator(locale: Locale): TranslateFn {
  return (key, params) => translate(key, locale, params);
}

/** @deprecated use activity.default key via translate */
export const ACTIVITY_LABEL_KEYS = {
  default: "activity.default",
  startup: "activity.startup",
  idleFallback: "activity.idleFallback",
} as const satisfies Record<string, MessageKey>;

export const EVENT_TYPE_KEYS: Record<string, MessageKey> = {
  thought: "chat.eventTypes.thought",
  thought_delta: "chat.eventTypes.thought_delta",
  tool_call: "chat.eventTypes.tool_call",
  tool_result: "chat.eventTypes.tool_result",
  tool_output: "chat.eventTypes.tool_output",
  final: "chat.eventTypes.final",
  error: "chat.eventTypes.error",
  status: "chat.eventTypes.status",
  observe: "chat.eventTypes.observe",
  reflect: "chat.eventTypes.reflect",
  replan: "chat.eventTypes.replan",
  goal_status: "chat.eventTypes.goal_status",
  goal_resume: "chat.eventTypes.goal_resume",
  skill_proposed: "chat.eventTypes.skill_proposed",
  skill_created: "chat.eventTypes.skill_created",
  skill_proposal_dismissed: "chat.eventTypes.skill_proposal_dismissed",
  plan: "chat.eventTypes.plan",
  subagent_start: "chat.eventTypes.subagent_start",
  subagent_done: "chat.eventTypes.subagent_done",
  subagent_step: "chat.eventTypes.subagent_step",
  interrupted: "chat.eventTypes.interrupted",
  step_limit: "chat.eventTypes.step_limit",
};

export function eventTypeLabel(type: string, t: TranslateFn): string {
  const key = EVENT_TYPE_KEYS[type];
  return key ? t(key) : type;
}
