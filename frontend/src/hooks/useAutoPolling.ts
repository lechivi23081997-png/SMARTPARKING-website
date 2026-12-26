import { useEffect, useRef } from "react";

/**
 * Lightweight visibility-aware polling hook tuned for Raspberry Pi 5.
 * Automatically pauses when the browser tab is hidden and refreshes once on resume.
 */
export function useAutoPolling(
  callback: () => Promise<void> | void,
  intervalMs: number,
  enabled: boolean,
) {
  const savedCallback = useRef(callback);
  savedCallback.current = callback;

  useEffect(() => {
    if (!enabled) return;

    const tick = () => {
      if (document.visibilityState === "hidden") return;
      void savedCallback.current();
    };

    const timerId = window.setInterval(tick, intervalMs);
    const onVisibilityChange = () => {
      if (document.visibilityState === "visible") {
        void savedCallback.current();
      }
    };
    document.addEventListener("visibilitychange", onVisibilityChange);

    return () => {
      window.clearInterval(timerId);
      document.removeEventListener("visibilitychange", onVisibilityChange);
    };
  }, [intervalMs, enabled]);
}
