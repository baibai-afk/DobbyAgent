import { useCallback, useEffect, useRef, useState } from "react";

export type TransientTone = "neutral" | "success" | "error";

export function useTransientMessage(durationMs = 4000) {
  const [message, setMessageState] = useState("");
  const [tone, setTone] = useState<TransientTone>("neutral");
  const timerRef = useRef<number | null>(null);

  const clear = useCallback(() => {
    if (timerRef.current !== null) {
      window.clearTimeout(timerRef.current);
      timerRef.current = null;
    }
    setMessageState("");
  }, []);

  const setMessage = useCallback(
    (text: string, nextTone: TransientTone = "neutral") => {
      if (timerRef.current !== null) {
        window.clearTimeout(timerRef.current);
      }
      setMessageState(text);
      setTone(nextTone);
      if (text) {
        timerRef.current = window.setTimeout(() => {
          setMessageState("");
          timerRef.current = null;
        }, durationMs);
      }
    },
    [durationMs]
  );

  useEffect(() => () => clear(), [clear]);

  return { message, tone, setMessage, clear };
}
