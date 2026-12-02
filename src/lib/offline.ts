/** Register the service worker in production so the app opens instantly the second time and offline. */
export function registerOffline() {
  if (!import.meta.env.PROD || !("serviceWorker" in navigator)) return;
  window.addEventListener("load", () => {
    navigator.serviceWorker
      .register("/sw.js")
      .then(() => navigator.serviceWorker.ready)
      .then(() => void syncOffline())
      .catch(() => {});
  });
}

/**
 * While online, quietly fetch what a student may want without internet: the latest labs other students shared and the
 * ready-made circuit labs. The service worker keeps each response, so they open offline later.
 */
export async function syncOffline(limit = 12): Promise<void> {
  if (!navigator.onLine) return;
  try {
    const shared = (await (await fetch("/api/v1/shared-labs")).json()) as { items?: { id: string }[] };
    for (const item of (shared.items ?? []).slice(0, limit)) await fetch(`/api/v1/shared-labs/${encodeURIComponent(item.id)}`).catch(() => {});
    const circuits = (await (await fetch("/api/v1/circuits")).json()) as { items?: { id: string }[] };
    for (const item of circuits.items ?? []) await fetch(`/api/v1/circuits/${encodeURIComponent(item.id)}`).catch(() => {});
  } catch {
    /* offline or the backend is down: keep what we already have */
  }
}
