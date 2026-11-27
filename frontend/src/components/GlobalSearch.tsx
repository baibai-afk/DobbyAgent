import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { CornerDownLeft, Loader2, Search } from "lucide-react";
import { searchSessions, type SessionSearchHit } from "../api/client";
import { useChatContext } from "../context/ChatContext";
import { useI18n } from "../context/LocaleContext";
import { displaySessionTitle } from "../lib/sessionTitle";

const DEBOUNCE_MS = 200;

/**
 * Cmd/Ctrl+K palette that searches every session's title *and* message text
 * server-side, then jumps straight into the match.
 */
export function GlobalSearch() {
  const navigate = useNavigate();
  const { t } = useI18n();
  const { setSessionId } = useChatContext();

  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<SessionSearchHit[]>([]);
  const [active, setActive] = useState(0);
  const [loading, setLoading] = useState(false);
  const [failed, setFailed] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setOpen((prev) => !prev);
        return;
      }
      if (event.key === "Escape") {
        setOpen(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  useEffect(() => {
    if (open) {
      const id = window.setTimeout(() => inputRef.current?.focus(), 30);
      return () => window.clearTimeout(id);
    }
    // Reset on close so reopening starts clean.
    setQuery("");
    setResults([]);
    setActive(0);
    setFailed(false);
  }, [open]);

  useEffect(() => {
    const text = query.trim();
    if (!text) {
      setResults([]);
      setFailed(false);
      setLoading(false);
      return;
    }
    setLoading(true);
    const timer = window.setTimeout(() => {
      searchSessions(text, 20)
        .then((rows) => {
          setResults(rows);
          setActive(0);
          setFailed(false);
        })
        .catch(() => {
          setResults([]);
          setFailed(true);
        })
        .finally(() => setLoading(false));
    }, DEBOUNCE_MS);
    return () => window.clearTimeout(timer);
  }, [query]);

  const openHit = useCallback(
    (hit: SessionSearchHit) => {
      setOpen(false);
      setSessionId(hit.id);
      navigate("/");
    },
    [navigate, setSessionId]
  );

  const onInputKeyDown = (event: React.KeyboardEvent<HTMLInputElement>) => {
    if (event.key === "ArrowDown") {
      event.preventDefault();
      setActive((index) => Math.min(index + 1, Math.max(results.length - 1, 0)));
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      setActive((index) => Math.max(index - 1, 0));
    } else if (event.key === "Enter" && results[active]) {
      event.preventDefault();
      openHit(results[active]);
    }
  };

  if (!open) return null;

  const typed = query.trim().length > 0;

  return (
    <div
      className="fixed inset-0 z-50 flex items-start justify-center bg-black/50 p-4 pt-[12vh]"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) setOpen(false);
      }}
    >
      <div className="card w-full max-w-xl overflow-hidden p-0 shadow-float">
        <div className="flex items-center gap-2 border-b border-border px-4 py-3">
          <Search className="h-4 w-4 shrink-0 text-muted" />
          <input
            ref={inputRef}
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            onKeyDown={onInputKeyDown}
            placeholder={t("globalSearch.placeholder")}
            className="w-full bg-transparent text-sm text-foreground outline-none placeholder:text-muted"
          />
          {loading ? <Loader2 className="h-4 w-4 shrink-0 animate-spin text-muted" /> : null}
        </div>

        <div className="max-h-[50vh] overflow-y-auto">
          {!typed ? (
            <p className="px-4 py-6 text-center text-xs text-muted">
              {t("globalSearch.typeToSearch")}
            </p>
          ) : failed ? (
            <p className="px-4 py-6 text-center text-xs text-red-400">
              {t("globalSearch.searchFailed")}
            </p>
          ) : results.length === 0 && !loading ? (
            <p className="px-4 py-6 text-center text-xs text-muted">
              {t("globalSearch.empty")}
            </p>
          ) : (
            <ul className="py-1">
              {results.map((hit, index) => (
                <li key={hit.id}>
                  <button
                    type="button"
                    onMouseEnter={() => setActive(index)}
                    onClick={() => openHit(hit)}
                    className={`flex w-full flex-col gap-0.5 px-4 py-2.5 text-left transition-colors ${
                      index === active ? "bg-accent/[0.12]" : "hover:bg-card-elevated"
                    }`}
                  >
                    <span className="truncate text-sm text-foreground">
                      {displaySessionTitle(hit.title, t("session.newTask")) || hit.id}
                    </span>
                    {hit.snippet ? (
                      <span className="truncate text-xs text-muted">{hit.snippet}</span>
                    ) : null}
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>

        <div className="flex items-center gap-4 border-t border-border px-4 py-2 text-[11px] text-muted">
          <span className="flex items-center gap-1">
            <kbd className="rounded border border-border px-1">{t("globalSearch.navigateHint")}</kbd>
          </span>
          <span className="flex items-center gap-1">
            <CornerDownLeft className="h-3 w-3" /> {t("globalSearch.openHint")}
          </span>
          <span className="flex items-center gap-1">
            <kbd className="rounded border border-border px-1">{t("globalSearch.closeHint")}</kbd>
          </span>
        </div>
      </div>
    </div>
  );
}
