/** Talks to the local AI proxy in server/api.ts. Every call degrades to demo mode if the proxy or key is missing. */
export interface ApiStatus {
  gemini: boolean;
  elevenlabs: boolean;
  /** Speech-to-text (ElevenLabs Scribe) is available on the server. */
  stt?: boolean;
  model?: string;
  reconstruction?: boolean;
  localVision?: boolean;
  backendUnavailable?: boolean;
}

let statusPromise: Promise<ApiStatus> | null = null;

export function getStatus(): Promise<ApiStatus> {
  statusPromise ??= fetch("/api/v1/status", { signal: AbortSignal.timeout(8000) })
    .then(r => {
      if (!r.ok) throw new Error("Backend status is unavailable.");
      return r.json() as Promise<ApiStatus>;
    })
    .catch(() => {
      statusPromise = null;
      return { gemini: false, elevenlabs: false, backendUnavailable: true };
    });
  return statusPromise;
}

export async function postJson<T>(path: string, body: unknown, signal?: AbortSignal): Promise<T> {
  const r = await fetch(path, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(body),
    signal,
  });
  if (!r.ok) {
    const body = await r.json().catch(() => null) as { detail?: unknown } | null;
    throw new Error(typeof body?.detail === "string" ? body.detail : `Request failed (HTTP ${r.status}).`);
  }
  return (await r.json()) as T;
}
