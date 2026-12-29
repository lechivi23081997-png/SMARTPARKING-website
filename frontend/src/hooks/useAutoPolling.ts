import { useEffect, useRef } from "react";

/**
 * Lightweight visibility-aware polling hook tuned for Raspberry Pi 5.
 * Automatically pauses when hidden, prevents overlapping in-flight requests, and refreshes on resume.
 */
export function useAutoPolling(
  callback: () => Promise<void> | void,
  intervalMs: number,
  enabled: boolean,
) {
  const savedCallback = useRef(callback);
  savedCallback.current = callback;
  const inFlightRef = useRef(false);

  useEffect(() => {
    if (!enabled) return;

    const runSafely = async () => {
      if (inFlightRef.current) return;
      inFlightRef.current = true;
      try {
        await savedCallback.current();
      } finally {
        inFlightRef.current = false;
      }
    };

    const tick = () => {
      if (document.visibilityState === "hidden") return;
      void runSafely();
    };

    const timerId = window.setInterval(tick, intervalMs);
    const onVisibilityChange = () => {
      if (document.visibilityState === "visible") {
        void runSafely();
      }
    };
    document.addEventListener("visibilitychange", onVisibilityChange);

    return () => {
      window.clearInterval(timerId);
      document.removeEventListener("visibilitychange", onVisibilityChange);
    };
  }, [intervalMs, enabled]);
}
