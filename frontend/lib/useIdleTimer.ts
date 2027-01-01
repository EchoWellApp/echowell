// Calls `onIdle` after a time without any use of the page (TRD 12 SEC-039).
import { useEffect, useRef } from "react";

export const IDLE_LIMIT_MS = 15 * 60_000;
const CHECK_MS = 10_000;
const ACTIVITY = ["pointerdown", "pointermove", "keydown", "wheel", "touchstart"] as const;

/** The clock is compared on every check, so time spent asleep counts as time without use. */
export function useIdleTimer(active: boolean, onIdle: () => void): void {
  const handler = useRef(onIdle);
  useEffect(() => {
    handler.current = onIdle;
  }, [onIdle]);

  useEffect(() => {
    if (!active) return;
    let last = Date.now();
    let done = false;
    const check = () => {
      if (done || Date.now() - last < IDLE_LIMIT_MS) return false;
      done = true;
      handler.current();
      return true;
    };
    // Check first: waking a laptop with a key press must not count as use in time.
    const onActivity = () => {
      if (!check()) last = Date.now();
    };
    const timer = setInterval(check, CHECK_MS);
    for (const name of ACTIVITY)
      window.addEventListener(name, onActivity, { capture: true, passive: true });
    document.addEventListener("visibilitychange", check);
    return () => {
      clearInterval(timer);
      for (const name of ACTIVITY) window.removeEventListener(name, onActivity, { capture: true });
      document.removeEventListener("visibilitychange", check);
    };
  }, [active]);
}
