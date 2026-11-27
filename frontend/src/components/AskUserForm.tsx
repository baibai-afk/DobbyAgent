import { useMemo, useState } from "react";
import { useI18n } from "../context/LocaleContext";
import {
  ASK_USER_OTHER,
  formatAskUserAnswers,
  isAskUserDraftComplete,
  normalizeAskUserArguments,
  type AskUserAnswerDraft,
} from "../lib/askUserForm";

export function AskUserForm({
  arguments: args,
  question,
  onSubmit,
}: {
  arguments: Record<string, unknown> | undefined;
  question?: string;
  onSubmit: (answer: string) => void;
}) {
  const { t } = useI18n();
  const items = useMemo(() => normalizeAskUserArguments(args, question), [args, question]);
  const [drafts, setDrafts] = useState<Record<string, AskUserAnswerDraft>>(() => {
    const initial: Record<string, AskUserAnswerDraft> = {};
    for (const item of normalizeAskUserArguments(args, question)) {
      initial[item.id] = { choice: null, otherText: "" };
    }
    return initial;
  });

  const complete = isAskUserDraftComplete(items, drafts);

  const setDraft = (id: string, patch: Partial<AskUserAnswerDraft>) => {
    setDrafts((prev) => {
      const base = prev[id] ?? { choice: null, otherText: "" };
      return { ...prev, [id]: { ...base, ...patch } };
    });
  };

  if (!items.length) {
    return (
      <p className="text-sm text-muted">{t("chat.approval.askUser.empty")}</p>
    );
  }

  return (
    <div className="space-y-5 max-h-[60vh] overflow-y-auto pr-1">
      {items.map((item, index) => {
        const draft = drafts[item.id] ?? { choice: null, otherText: "" };
        const showCustom = !item.options.length || draft.choice === ASK_USER_OTHER;
        const label =
          items.length > 1
            ? t("chat.approval.askUser.questionN", { n: index + 1, text: item.question })
            : item.question;

        return (
          <div key={item.id} className="space-y-2">
            <p className="text-sm text-foreground font-medium">{label}</p>
            {item.options.length > 0 ? (
              <div className="flex flex-col gap-1.5">
                {item.options.map((opt) => (
                  <button
                    key={opt}
                    type="button"
                    className={`text-left px-3 py-2 rounded-control border text-sm transition-colors ${
                      draft.choice === opt
                        ? "border-accent bg-accent/10 text-foreground"
                        : "border-border bg-card-elevated text-foreground-muted hover:bg-[var(--orion-hover-overlay)]"
                    }`}
                    onClick={() => setDraft(item.id, { choice: opt, otherText: "" })}
                  >
                    {opt}
                  </button>
                ))}
                <button
                  type="button"
                  className={`text-left px-3 py-2 rounded-control border text-sm transition-colors ${
                    draft.choice === ASK_USER_OTHER
                      ? "border-accent bg-accent/10 text-foreground"
                      : "border-border bg-card-elevated text-foreground-muted hover:bg-[var(--orion-hover-overlay)]"
                  }`}
                  onClick={() => setDraft(item.id, { choice: ASK_USER_OTHER, otherText: draft.otherText })}
                >
                  {t("chat.approval.askUser.other")}
                </button>
              </div>
            ) : null}
            {(showCustom || !item.options.length) && (
              <input
                className="input w-full"
                value={draft.otherText}
                onChange={(e) =>
                  setDraft(item.id, {
                    choice: item.options.length ? ASK_USER_OTHER : null,
                    otherText: e.target.value,
                  })
                }
                placeholder={t("chat.placeholders.answer")}
              />
            )}
          </div>
        );
      })}
      <button
        type="button"
        className="w-full py-2 bg-accent text-on-accent rounded-control hover:bg-accent-dim disabled:opacity-40"
        disabled={!complete}
        onClick={() => onSubmit(formatAskUserAnswers(items, drafts))}
      >
        {t("chat.approval.askUser.submit")}
      </button>
    </div>
  );
}
