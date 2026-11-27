export const ASK_USER_OTHER = "__other__";
export const MAX_ASK_USER_QUESTIONS = 5;

export type AskUserItem = {
  id: string;
  question: string;
  options: string[];
};

function parseJsonish(value: unknown): unknown {
  if (typeof value !== "string") return value;
  const text = value.trim();
  if (!text || (text[0] !== "{" && text[0] !== "[")) return value;
  try {
    return JSON.parse(text);
  } catch {
    return value;
  }
}

function parseOptions(raw: unknown): string[] {
  const value = parseJsonish(raw);
  if (!Array.isArray(value)) return [];
  const seen = new Set<string>();
  const out: string[] = [];
  for (const entry of value) {
    const text =
      entry && typeof entry === "object"
        ? String(
            (entry as Record<string, unknown>).label ??
              (entry as Record<string, unknown>).value ??
              (entry as Record<string, unknown>).text ??
              ""
          )
        : String(entry ?? "");
    const trimmed = text.trim();
    if (!trimmed || seen.has(trimmed)) continue;
    seen.add(trimmed);
    out.push(trimmed);
    if (out.length >= 8) break;
  }
  return out;
}

/**
 * Tolerant parser for ask_user arguments.
 *
 * Models do not always follow the schema: `questions` may arrive as an array of
 * plain strings, as a JSON-encoded string, options may be objects, or the whole
 * argument object may be wrapped in `raw` when JSON parsing failed. Accepting all
 * of these keeps the question card from rendering an empty-state message.
 */
export function normalizeAskUserArguments(
  args: Record<string, unknown> | undefined,
  fallbackQuestion?: string
): AskUserItem[] {
  const raw = args || {};
  const items: AskUserItem[] = [];

  const push = (question: unknown, options: unknown) => {
    const text = typeof question === "string" ? question.trim() : "";
    if (!text) return;
    items.push({ id: `q${items.length}`, question: text, options: parseOptions(options) });
  };

  const rawQuestions = parseJsonish(raw.questions);
  if (Array.isArray(rawQuestions)) {
    for (const entry of rawQuestions) {
      if (items.length >= MAX_ASK_USER_QUESTIONS) break;
      const parsed = parseJsonish(entry);
      if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
        const row = parsed as Record<string, unknown>;
        push(row.question ?? row.text ?? row.prompt, row.options);
      } else {
        push(parsed, undefined);
      }
    }
  } else if (typeof rawQuestions === "string") {
    push(rawQuestions, undefined);
  } else if (rawQuestions && typeof rawQuestions === "object") {
    const row = rawQuestions as Record<string, unknown>;
    push(row.question ?? row.text ?? row.prompt, row.options);
  }

  if (!items.length) {
    push(raw.question, raw.options);
  }

  if (!items.length) {
    for (const key of ["raw", "input", "arguments", "payload"]) {
      const nested = parseJsonish(raw[key]);
      if (nested && typeof nested === "object" && !Array.isArray(nested)) {
        const recovered = normalizeAskUserArguments(nested as Record<string, unknown>);
        if (recovered.length) return recovered;
      } else if (typeof nested === "string" && nested.trim()) {
        const match = /"question"\s*:\s*"((?:[^"\\]|\\.)*)/.exec(nested);
        push(match ? match[1] : nested, undefined);
        if (items.length) return items;
      }
    }
  }

  if (!items.length && typeof fallbackQuestion === "string" && fallbackQuestion.trim()) {
    push(fallbackQuestion, undefined);
  }
  return items;
}

export type AskUserAnswerDraft = {
  choice: string | null;
  otherText: string;
};

export function isAskUserDraftComplete(
  items: AskUserItem[],
  drafts: Record<string, AskUserAnswerDraft>
): boolean {
  for (const item of items) {
    const draft = drafts[item.id];
    if (!draft) return false;
    if (item.options.length) {
      if (draft.choice === ASK_USER_OTHER) {
        if (!draft.otherText.trim()) return false;
      } else if (!draft.choice?.trim()) {
        return false;
      }
    } else if (!draft.otherText.trim()) {
      return false;
    }
  }
  return items.length > 0;
}

export function formatAskUserAnswers(
  items: AskUserItem[],
  drafts: Record<string, AskUserAnswerDraft>
): string {
  return items
    .map((item, index) => {
      const draft = drafts[item.id];
      let answer = "";
      if (item.options.length && draft?.choice && draft.choice !== ASK_USER_OTHER) {
        answer = draft.choice;
      } else {
        answer = (draft?.otherText ?? "").trim();
      }
      const header = items.length > 1 ? `Q${index + 1}: ${item.question}` : item.question;
      return `${header}\nA: ${answer}`;
    })
    .join("\n\n");
}
