import { useCallback, useEffect, useRef, useState } from "react";

export type HorizontalResizeEdge = "left" | "right";

export type UseHorizontalResizeOptions = {
  defaultWidth: number;
  minWidth: number;
  maxWidth: number | (() => number);
  storageKey?: string;
  storage?: "localStorage" | "sessionStorage";
  edge?: HorizontalResizeEdge;
  enabled?: boolean;
};

function resolveMax(maxWidth: number | (() => number)): number {
  return typeof maxWidth === "function" ? maxWidth() : maxWidth;
}

function clampWidth(
  width: number,
  minWidth: number,
  maxWidth: number | (() => number)
): number {
  const max = resolveMax(maxWidth);
  return Math.max(minWidth, Math.min(max, Math.round(width)));
}

function readStoredWidth(
  storageKey: string | undefined,
  storage: "localStorage" | "sessionStorage",
  defaultWidth: number,
  minWidth: number,
  maxWidth: number | (() => number)
): number {
  if (typeof window === "undefined" || !storageKey) return defaultWidth;
  try {
    const store = storage === "localStorage" ? localStorage : sessionStorage;
    const stored = Number(store.getItem(storageKey));
    if (!Number.isFinite(stored) || stored <= 0) return defaultWidth;
    return clampWidth(stored, minWidth, maxWidth);
  } catch {
    return defaultWidth;
  }
}

export function useHorizontalResize({
  defaultWidth,
  minWidth,
  maxWidth,
  storageKey,
  storage = "localStorage",
  edge = "right",
  enabled = true,
}: UseHorizontalResizeOptions) {
  const [width, setWidth] = useState(() =>
    readStoredWidth(storageKey, storage, defaultWidth, minWidth, maxWidth)
  );
  const dragRef = useRef<{ startX: number; startWidth: number } | null>(null);

  const clamp = useCallback(
    (value: number) => clampWidth(value, minWidth, maxWidth),
    [minWidth, maxWidth]
  );

  useEffect(() => {
    if (!storageKey) return;
    try {
      const store = storage === "localStorage" ? localStorage : sessionStorage;
      store.setItem(storageKey, String(width));
    } catch {
      /* ignore */
    }
  }, [width, storageKey, storage]);

  useEffect(() => {
    const onResize = () => {
      setWidth((current) => clamp(current));
    };
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, [clamp]);

  const beginResize = useCallback(
    (clientX: number) => {
      if (!enabled) return;
      dragRef.current = { startX: clientX, startWidth: width };
      document.body.style.cursor = "col-resize";
      document.body.style.userSelect = "none";
    },
    [enabled, width]
  );

  useEffect(() => {
    const onMove = (clientX: number) => {
      if (!dragRef.current) return;
      const delta =
        edge === "left"
          ? dragRef.current.startX - clientX
          : clientX - dragRef.current.startX;
      setWidth(clamp(dragRef.current.startWidth + delta));
    };

    const onMouseMove = (event: MouseEvent) => onMove(event.clientX);
    const onTouchMove = (event: TouchEvent) => {
      if (!dragRef.current || event.touches.length === 0) return;
      event.preventDefault();
      onMove(event.touches[0].clientX);
    };
    const onEnd = () => {
      if (!dragRef.current) return;
      dragRef.current = null;
      document.body.style.cursor = "";
      document.body.style.userSelect = "";
    };

    window.addEventListener("mousemove", onMouseMove);
    window.addEventListener("mouseup", onEnd);
    window.addEventListener("touchmove", onTouchMove, { passive: false });
    window.addEventListener("touchend", onEnd);
    window.addEventListener("touchcancel", onEnd);
    return () => {
      window.removeEventListener("mousemove", onMouseMove);
      window.removeEventListener("mouseup", onEnd);
      window.removeEventListener("touchmove", onTouchMove);
      window.removeEventListener("touchend", onEnd);
      window.removeEventListener("touchcancel", onEnd);
      document.body.style.cursor = "";
      document.body.style.userSelect = "";
    };
  }, [clamp, edge]);

  return { width, setWidth, beginResize, clampWidth: clamp };
}
