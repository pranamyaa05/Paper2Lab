import { shrinkImage } from "@/lib/image";
import type { LabSpec } from "@/labs/types";

/** Talks to the local AI proxy in server/api.ts. Every call degrades to demo mode if the proxy or key is missing. */
export interface ApiStatus {
  gemini: boolean;
  elevenlabs: boolean;
  /** Speech-to-text (ElevenLabs Scribe) is available on the server. */
  stt?: boolean;
  model?: string;
  reconstruction?: boolean;
  s3?: { configured: boolean; bucket?: string | null; endpoint?: string | null; backend: string };
}

let lastStatusCheck = 0;
let cachedStatus: ApiStatus = { gemini: false, elevenlabs: false };
let inFlightStatus: Promise<ApiStatus> | null = null;

export async function getStatus(force = false): Promise<ApiStatus> {
  const now = Date.now();
  if (!force && cachedStatus.gemini && now - lastStatusCheck < 10000) {
    return cachedStatus;
  }
  if (inFlightStatus) return inFlightStatus;

  inFlightStatus = (async () => {
    try {
      const r = await fetch("/api/v1/status");
      if (r.ok) {
        cachedStatus = (await r.json()) as ApiStatus;
        lastStatusCheck = Date.now();
        return cachedStatus;
      }
    } catch {
      // Backend not running or unreachable
    } finally {
      inFlightStatus = null;
    }
    cachedStatus = { gemini: false, elevenlabs: false };
    lastStatusCheck = Date.now();
    return cachedStatus;
  })();

  return inFlightStatus;
}

export async function postJson<T>(path: string, body: unknown, signal?: AbortSignal): Promise<T> {
  const r = await fetch(path, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(body),
    signal,
  });
  if (!r.ok) {
    const msg = await r.text().catch(() => "");
    throw new Error(msg || `Request failed (${r.status})`);
  }
  return (await r.json()) as T;
}

export type OrganicGeneratorMethod = "trellis" | "blender_organic";

export async function generateOrganicLab(params: {
  imageUrl: string;
  method: OrganicGeneratorMethod;
  spec: LabSpec;
  signal?: AbortSignal;
}): Promise<{ spec: LabSpec; note: string }> {
  const shrunk = await shrinkImage(params.imageUrl, 768, 0.88);
  const image = shrunk.includes(",") ? shrunk.split(",")[1]! : shrunk;
  const res = await postJson<{ spec: LabSpec; note?: string }>(
    "/api/v1/diagram/generate-organic",
    { image, method: params.method, spec: params.spec },
    params.signal,
  );
  return {
    spec: res.spec,
    note: res.note ?? `Generated via ${params.method === "trellis" ? "Microsoft TRELLIS 2.0 + Blender 5.3" : "Blender Organic Cutaway"}.`,
  };
}

export async function publishSharedLab(params: {
  spec: LabSpec;
  values: Record<string, number>;
  imageUrl?: string;
  note?: string;
}): Promise<{ storageBackend?: string; s3Uri?: string | null } | null> {
  try {
    const res = await postJson<{ item?: { storageBackend?: string; s3Uri?: string | null } }>("/api/v1/shared-labs", {
      spec: params.spec,
      values: params.values,
      imageUrl: params.imageUrl,
      note: params.note,
    });
    return res.item ?? null;
  } catch {
    return null;
  }
}
