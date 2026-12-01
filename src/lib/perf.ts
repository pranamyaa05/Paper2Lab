import { useSyncExternalStore } from "react";

const KEY = "p2l-perf";

type Conn = { saveData?: boolean; effectiveType?: string };

function read(): string | null {
  try {
    return localStorage.getItem(KEY);
  } catch {
    return null;
  }
}

/** Guess whether this device should get the lighter experience. A saved choice always wins. */
export function detectLite(): boolean {
  if (typeof window === "undefined") return false;
  try {
    const q = new URLSearchParams(location.search).get("lite");
    if (q === "1") return true;
    if (q === "0") return false;
  } catch {
    /* ignore */
  }
  const saved = read();
  if (saved === "lite") return true;
  if (saved === "full") return false;
  const nav = navigator as Navigator & { deviceMemory?: number; connection?: Conn };
  const c = nav.connection;
  if (c?.saveData || /(^|-)2g$|3g/.test(c?.effectiveType ?? "")) return true;
  if (nav.deviceMemory && nav.deviceMemory <= 4) return true;
  if (nav.hardwareConcurrency && nav.hardwareConcurrency <= 4) return true;
  return false;
}

let lite = detectLite();
const listeners = new Set<() => void>();

function apply() {
  document.documentElement.classList.toggle("lite", lite);
}

export function initPerf() {
  apply();
}

export function setLite(next: boolean) {
  lite = next;
  try {
    localStorage.setItem(KEY, next ? "lite" : "full");
  } catch {
    /* ignore */
  }
  apply();
  listeners.forEach((l) => l());
}

export function isLite() {
  return lite;
}

export function useLite() {
  return useSyncExternalStore(
    (cb) => {
      listeners.add(cb);
      return () => listeners.delete(cb);
    },
    () => lite,
    () => false,
  );
}
