import { LabSpecSchema, type LabSpec, type ParamValues } from "@/labs/types";

export interface SavedExperiment {
  id: string;
  savedAt: string;
  title: string;
  subject: LabSpec["subject"];
  concept: string;
  spec: LabSpec;
  values: ParamValues;
  imageUrl?: string;
  storageBackend?: string;
  s3Uri?: string | null;
}

export interface OfflinePack {
  format: "paper2lab-offline-pack";
  version: 1;
  exportedAt: string;
  spec: LabSpec;
  values: ParamValues;
  modelSha256?: string;
  imageUrl?: string;
}

const DB_NAME = "paper2lab-saved-experiments";
const STORE = "attempts";
const FALLBACK_KEY = "paper2lab.saved.attempts.v1";
export const SAVED_EVENT = "paper2lab:saved-changed";

function notifyChanged() {
  if (typeof window !== "undefined") {
    window.dispatchEvent(new Event(SAVED_EVENT));
  }
}

function openDb(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open(DB_NAME, 1);
    req.onupgradeneeded = () => {
      if (!req.result.objectStoreNames.contains(STORE)) {
        req.result.createObjectStore(STORE, { keyPath: "id" });
      }
    };
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

function fallbackRead(): SavedExperiment[] {
  try {
    const raw = globalThis.localStorage?.getItem(FALLBACK_KEY);
    return raw ? (JSON.parse(raw) as SavedExperiment[]) : [];
  } catch {
    return [];
  }
}

function fallbackWrite(items: SavedExperiment[]) {
  try {
    globalThis.localStorage?.setItem(FALLBACK_KEY, JSON.stringify(items));
  } catch {
    // ignore storage quota errors
  }
}

export async function listSavedExperiments(): Promise<SavedExperiment[]> {
  if (typeof indexedDB === "undefined") {
    return fallbackRead().sort((a, b) => b.savedAt.localeCompare(a.savedAt));
  }
  try {
    const db = await openDb();
    return await new Promise<SavedExperiment[]>((resolve, reject) => {
      const tx = db.transaction(STORE, "readonly");
      const req = tx.objectStore(STORE).getAll();
      req.onsuccess = () => {
        const items = (req.result as SavedExperiment[]).sort((a, b) => b.savedAt.localeCompare(a.savedAt));
        resolve(items);
      };
      req.onerror = () => reject(req.error);
    });
  } catch {
    return fallbackRead().sort((a, b) => b.savedAt.localeCompare(a.savedAt));
  }
}

export async function saveExperimentAttempt(input: {
  spec: LabSpec;
  values: ParamValues;
  imageUrl?: string;
  storageBackend?: string;
  s3Uri?: string | null;
}): Promise<SavedExperiment> {
  const existing = await listSavedExperiments();
  const prevMatch = existing.find(
    (x) =>
      x.title.trim().toLowerCase() === input.spec.title.trim().toLowerCase() &&
      x.subject === input.spec.subject,
  );
  const entry: SavedExperiment = {
    id: prevMatch?.id ?? `attempt-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
    savedAt: new Date().toISOString(),
    title: input.spec.title,
    subject: input.spec.subject,
    concept: input.spec.concept,
    spec: input.spec,
    values: { ...input.values },
    imageUrl: input.imageUrl?.startsWith("data:") ? input.imageUrl : prevMatch?.imageUrl,
    storageBackend: input.storageBackend ?? prevMatch?.storageBackend,
    s3Uri: input.s3Uri !== undefined ? input.s3Uri : prevMatch?.s3Uri,
  };

  if (typeof indexedDB === "undefined") {
    const prev = fallbackRead().filter((x) => x.id !== entry.id);
    fallbackWrite([entry, ...prev].slice(0, 40));
    notifyChanged();
    return entry;
  }
  try {
    const db = await openDb();
    await new Promise<void>((resolve, reject) => {
      const tx = db.transaction(STORE, "readwrite");
      tx.objectStore(STORE).put(entry);
      tx.oncomplete = () => resolve();
      tx.onerror = () => reject(tx.error);
    });
  } catch {
    const prev = fallbackRead().filter((x) => x.id !== entry.id);
    fallbackWrite([entry, ...prev].slice(0, 40));
  }
  notifyChanged();
  return entry;
}

export async function deleteSavedExperiment(id: string): Promise<void> {
  if (typeof indexedDB === "undefined") {
    fallbackWrite(fallbackRead().filter((x) => x.id !== id));
    notifyChanged();
    return;
  }
  try {
    const db = await openDb();
    await new Promise<void>((resolve, reject) => {
      const tx = db.transaction(STORE, "readwrite");
      tx.objectStore(STORE).delete(id);
      tx.oncomplete = () => resolve();
      tx.onerror = () => reject(tx.error);
    });
  } catch {
    fallbackWrite(fallbackRead().filter((x) => x.id !== id));
  }
  notifyChanged();
}

async function sha256Hex(bytes: ArrayBuffer): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", bytes);
  return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

function bytesToBase64(bytes: Uint8Array): string {
  let bin = "";
  for (let i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i]!);
  return btoa(bin);
}

/**
 * Bundles the active experiment (including embedded GLB model bytes & SHA-256 when possible)
 * into a self-contained `.paper2lab.json` file for offline classroom use.
 */
export async function buildOfflinePack(spec: LabSpec, values: ParamValues, imageUrl?: string): Promise<OfflinePack> {
  let bundledSpec = { ...spec };
  let modelSha256: string | undefined;

  // Embed external GLB model URL into base64 data URI if under budget (~2MB) for true offline reload
  const rawUrl = spec.modelUrl;
  if (rawUrl && !bundledSpec.model && typeof fetch !== "undefined") {
    try {
      const res = await fetch(rawUrl);
      if (res.ok) {
        const buf = await res.arrayBuffer();
        if (buf.byteLength > 20 && buf.byteLength < 1_950_000) {
          modelSha256 = await sha256Hex(buf);
          const dataUrl = `data:model/gltf-binary;base64,${bytesToBase64(new Uint8Array(buf))}`;
          bundledSpec = { ...bundledSpec, modelUrl: dataUrl };
        }
      }
    } catch {
      // keep original modelUrl if network is offline or cross-origin blocks binary read
    }
  } else if (bundledSpec.model?.startsWith("data:model/gltf-binary;base64,")) {
    try {
      const b64 = bundledSpec.model.split(",")[1] ?? "";
      const raw = Uint8Array.from(atob(b64), (c) => c.charCodeAt(0));
      modelSha256 = await sha256Hex(raw.buffer);
    } catch {
      // ignore hash failure
    }
  }

  return {
    format: "paper2lab-offline-pack",
    version: 1,
    exportedAt: new Date().toISOString(),
    spec: bundledSpec,
    values: { ...values },
    modelSha256,
    imageUrl: imageUrl?.startsWith("data:") ? imageUrl : undefined,
  };
}

export function triggerOfflineDownload(pack: OfflinePack): void {
  const blob = new Blob([JSON.stringify(pack, null, 2)], { type: "application/json" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  const slug = pack.spec.title.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "experiment";
  a.download = `${slug}.paper2lab.json`;
  a.click();
  URL.revokeObjectURL(a.href);
}

export async function parseOfflinePack(rawJson: string): Promise<{ spec: LabSpec; values: ParamValues; imageUrl?: string }> {
  const parsed = JSON.parse(rawJson) as Partial<OfflinePack>;
  if (parsed.format !== "paper2lab-offline-pack" || !parsed.spec) {
    throw new Error("This file is not a valid Paper2Lab offline pack (.paper2lab.json).");
  }
  const validated = LabSpecSchema.parse(parsed.spec);
  if (parsed.modelSha256 && validated.model?.startsWith("data:model/gltf-binary;base64,") && typeof crypto !== "undefined" && crypto.subtle) {
    const b64 = validated.model.split(",")[1] ?? "";
    const bytes = Uint8Array.from(atob(b64), (c) => c.charCodeAt(0));
    const actual = await sha256Hex(bytes.buffer);
    if (actual !== parsed.modelSha256) {
      throw new Error("Offline pack integrity check (SHA-256) failed.");
    }
  }
  const spec: LabSpec = { ...validated, source: "offline" };
  return { spec, values: parsed.values ?? {}, imageUrl: parsed.imageUrl };
}
