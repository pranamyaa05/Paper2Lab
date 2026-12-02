import { Atom, Bookmark, CheckCircle2, Cloud, Database, Download, ExternalLink, FolderOpen, Globe, Loader2, Play, Search, Trash2, Upload } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";
import { Button } from "@/components/ui/Button";
import type { LabSpec, PartSpec, PrimitiveSpec, Subject } from "@/labs/types";
import {
  buildOfflinePack,
  deleteSavedExperiment,
  listSavedExperiments,
  parseOfflinePack,
  SAVED_EVENT,
  triggerOfflineDownload,
  type SavedExperiment,
} from "@/lib/savedLabs";
import { cn } from "@/lib/utils";
import type { StudioRequest } from "@/components/studio/Studio";

interface ScientificAssetItem {
  id: string;
  topic: string;
  subject: Subject;
  title: string;
  source: string;
  source_url: string;
  asset_url?: string | null;
  format: string;
  license?: { name?: string; url?: string; attribution?: string; redistribution?: boolean };
  components?: Array<{ id: string; mesh_id: string; label: string; explanation?: string }>;
  educational_groups?: Array<{ id: string; label: string; members: string[]; explanation?: string }>;
  molecular_data?: {
    cid?: number;
    formula?: string;
    iupac_name?: string;
    atoms: Array<{ id: string; symbol: string; atomic_number: number; position: [number, number, number] }>;
    bonds: Array<{ id: string; from_: string; to: string; order: number }>;
  } | null;
}

interface RenderNode {
  id: string;
  kind: "sphere" | "cylinder";
  position?: [number, number, number];
  radius?: number;
  color?: string;
  a?: [number, number, number];
  b?: [number, number, number];
  label?: string;
  explanation?: string;
}

interface NIHSearchHit {
  id?: string;
  title?: string;
  source_url?: string;
  discovery_mode?: string;
}

interface NIHEntryDetail {
  id: string;
  title: string;
  source_url: string;
  version?: string;
  license?: { name?: string; url?: string; attribution?: string; redistribution?: boolean };
  files?: Array<{ id: number; name?: string; size?: number; format?: string }>;
}

const ELEMENT_COLOR: Record<string, string> = {
  H: "#f8fafc",
  C: "#475569",
  N: "#2563eb",
  O: "#ef4444",
  S: "#eab308",
  P: "#f97316",
  Cl: "#16a34a",
  F: "#22d3ee",
  Br: "#991b1b",
};

function bondTransform(a: [number, number, number], b: [number, number, number]) {
  const va = new THREE.Vector3(...a);
  const vb = new THREE.Vector3(...b);
  const dir = vb.clone().sub(va);
  const len = Math.max(0.05, dir.length());
  const mid: [number, number, number] = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2, (a[2] + b[2]) / 2];
  const quat = new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 1, 0), dir.normalize());
  const euler = new THREE.Euler().setFromQuaternion(quat);
  return { pos: mid, rot: [euler.x, euler.y, euler.z] as [number, number, number], len };
}

function nodesToScene(nodes: RenderNode[], maxNodes = 80): PrimitiveSpec[] {
  const scene: PrimitiveSpec[] = [];
  for (const n of nodes) {
    if (scene.length >= maxNodes) break;
    if (n.kind === "sphere" && n.position) {
      const d = (n.radius ?? 0.28) * 2;
      scene.push({
        id: n.id,
        part: n.id,
        shape: "sphere",
        position: n.position,
        size: [d, d, d],
        rotation: [0, 0, 0],
        color: n.color ?? "#60a5fa",
        opacity: 1,
      });
    } else if (n.kind === "cylinder" && n.a && n.b) {
      const { pos, rot, len } = bondTransform(n.a, n.b);
      const d = (n.radius ?? 0.055) * 2;
      scene.push({
        id: n.id,
        part: n.id.split("_")[0] ?? n.id,
        shape: "cylinder",
        position: pos,
        size: [d, len, d],
        rotation: rot,
        color: n.color ?? "#b2babc",
        opacity: 0.95,
      });
    }
  }
  return scene;
}

function molecularDataToScene(data: NonNullable<ScientificAssetItem["molecular_data"]>): PrimitiveSpec[] {
  const nodes: RenderNode[] = [];
  const atomById = new Map(data.atoms.map((a) => [a.id, a]));
  for (const atom of data.atoms) {
    nodes.push({
      id: atom.id,
      kind: "sphere",
      position: atom.position,
      radius: atom.symbol === "H" ? 0.22 : 0.34,
      color: ELEMENT_COLOR[atom.symbol] ?? "#a855f7",
    });
  }
  for (const bond of data.bonds) {
    const a = atomById.get(bond.from_);
    const b = atomById.get(bond.to);
    if (!a || !b) continue;
    for (let i = 0; i < Math.min(bond.order, 3); i++) {
      const off = (i - (Math.min(bond.order, 3) - 1) / 2) * 0.1;
      nodes.push({
        id: `${bond.id}_${i}`,
        kind: "cylinder",
        a: [a.position[0], a.position[1], a.position[2] + off],
        b: [b.position[0], b.position[1], b.position[2] + off],
        radius: 0.055,
        color: "#b2babc",
      });
    }
  }
  return nodesToScene(nodes);
}

function assetToLabSpec(
  asset: ScientificAssetItem,
  render?: { kind?: string; asset_url?: string; nodes?: RenderNode[]; annotation?: string },
): LabSpec {
  const parts: PartSpec[] = asset.educational_groups?.length
    ? asset.educational_groups.slice(0, 20).map((g) => ({
        id: g.id,
        name: g.label,
        short: g.label,
        narration: g.explanation || `Inspect ${g.label} in this verified 3D scientific model.`,
        kind: "solid" as const,
        members: g.members,
      }))
    : (asset.components ?? []).slice(0, 24).map((c) => ({
        id: c.mesh_id || c.id,
        name: c.label,
        short: c.label,
        narration: c.explanation || `Inspect ${c.label} in this verified 3D scientific model.`,
        kind: "solid" as const,
      }));

  let scene: PrimitiveSpec[] | undefined;
  let modelUrl: string | undefined = render?.asset_url ?? asset.asset_url ?? undefined;

  if (render?.kind === "mesh_scene" && render.nodes?.length) {
    scene = nodesToScene(render.nodes);
    modelUrl = undefined;
  } else if (asset.format === "molecular_json" && asset.molecular_data) {
    scene = molecularDataToScene(asset.molecular_data);
    modelUrl = undefined;
  }

  const equations: string[] = [];
  if (asset.molecular_data?.formula) equations.push(`Formula: ${asset.molecular_data.formula}`);
  if (asset.molecular_data?.iupac_name) equations.push(`IUPAC: ${asset.molecular_data.iupac_name}`);
  if (asset.molecular_data) {
    equations.push(`Atoms: ${asset.molecular_data.atoms.length} · Bonds: ${asset.molecular_data.bonds.length}`);
  }

  return {
    template: "generic",
    subject: asset.subject,
    title: asset.title,
    concept: render?.annotation || `${asset.source} · Verified Open Asset`,
    summary: `Loaded from ${asset.source}. Select any part to inspect its structure and provenance.`,
    intro: render?.annotation || `Explore ${asset.title}, sourced from ${asset.source}.`,
    params: scene
      ? [{ id: "scale", label: "Model scale", unit: "×", min: 0.5, max: 2.0, step: 0.05, value: 1.0 }]
      : [],
    parts: parts.length ? parts : [{ id: "whole_model", name: asset.title, short: asset.source, narration: asset.source }],
    equations,
    scene,
    modelUrl,
    readouts: asset.molecular_data
      ? [
          { label: "Atoms", formula: String(asset.molecular_data.atoms.length) },
          { label: "Bonds", formula: String(asset.molecular_data.bonds.length) },
        ]
      : undefined,
    attribution: asset.license?.attribution || asset.source,
    sourceUrl: asset.source_url,
    licenseName: asset.license?.name,
    source: "repository",
  };
}

type RepoTab = "saved" | "catalog" | "molecules";

interface SharedCloudSummary {
  id: string;
  savedAt: string;
  title: string;
  subject: Subject;
  concept?: string;
  imageUrl?: string | null;
  storageBackend?: string;
  s3Uri?: string | null;
}

const CARD_META: Record<Subject, { label: string; bg: string; stripe: string; button: "tubeSky" | "tubeOchre" | "tubeBlush" }> = {
  physics: { label: "Physics", bg: "bg-sky/45", stripe: "var(--sky-deep)", button: "tubeSky" },
  biology: { label: "Biology", bg: "bg-ochre/45", stripe: "var(--ochre-deep)", button: "tubeOchre" },
  chemistry: { label: "Chemistry", bg: "bg-blush/45", stripe: "var(--blush-deep)", button: "tubeBlush" },
};

export function OpenRepositorySection({
  onOpenLab,
}: {
  onOpenLab: (req: StudioRequest) => void;
}) {
  const [tab, setTab] = useState<RepoTab>("saved");
  const [saved, setSaved] = useState<SavedExperiment[]>([]);
  const [sharedCloud, setSharedCloud] = useState<SharedCloudSummary[]>([]);
  const [storageInfo, setStorageInfo] = useState<{ configured?: boolean; backend?: string; bucket?: string | null }>({});
  const [catalog, setCatalog] = useState<ScientificAssetItem[]>([]);
  const [catalogFilter, setCatalogFilter] = useState<"all" | Subject>("all");
  const [catalogSearch, setCatalogSearch] = useState("");
  const [nihQuery, setNihQuery] = useState("heart");
  const [nihHits, setNihHits] = useState<NIHSearchHit[]>([]);
  const [nihEntry, setNihEntry] = useState<NIHEntryDetail | null>(null);
  const [moleculeQuery, setMoleculeQuery] = useState("caffeine");
  const [busy, setBusy] = useState(false);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const refreshSaved = () => {
    void listSavedExperiments().then(setSaved);
    void fetch("/api/v1/shared-labs")
      .then((r) => (r.ok ? r.json() : null))
      .then((data: { items?: SharedCloudSummary[]; storage?: { configured?: boolean; backend?: string; bucket?: string | null } } | null) => {
        if (data?.items) setSharedCloud(data.items);
        if (data?.storage) setStorageInfo(data.storage);
      })
      .catch(() => {
        // Offline mode uses IndexedDB saved attempts directly
      });
  };

  useEffect(() => {
    refreshSaved();
    window.addEventListener(SAVED_EVENT, refreshSaved);
    return () => window.removeEventListener(SAVED_EVENT, refreshSaved);
  }, []);

  useEffect(() => {
    let active = true;
    async function loadCatalog() {
      try {
        const res = await fetch("/api/scientific-assets");
        if (res.ok) {
          const data = (await res.json()) as { assets?: ScientificAssetItem[] };
          if (active && data.assets) {
            setCatalog(data.assets);
            return;
          }
        }
      } catch {
        // fallback to bundled static catalog when backend is offline
      }
      try {
        const staticRes = await fetch("/scientific/catalog.json");
        if (staticRes.ok) {
          const list = (await staticRes.json()) as ScientificAssetItem[];
          if (active && Array.isArray(list)) setCatalog(list);
        }
      } catch {
        // ignore if unavailable
      }
    }
    void loadCatalog();
    return () => {
      active = false;
    };
  }, []);

  const filteredCatalog = useMemo(() => {
    return catalog.filter((a) => {
      if (catalogFilter !== "all" && a.subject !== catalogFilter) return false;
      if (!catalogSearch.trim()) return true;
      const q = catalogSearch.toLowerCase();
      return (
        a.title.toLowerCase().includes(q) ||
        a.topic.toLowerCase().includes(q) ||
        a.source.toLowerCase().includes(q)
      );
    });
  }, [catalog, catalogFilter, catalogSearch]);

  const openSavedAttempt = (item: SavedExperiment) => {
    onOpenLab({
      kind: "spec",
      spec: item.spec,
      values: item.values,
      note: `Restored from ${item.storageBackend === "aws_s3" ? "AWS S3" : "browser offline"} cache (${new Date(item.savedAt).toLocaleString()}).`,
      imageUrl: item.imageUrl,
      nonce: Date.now(),
    });
  };

  const openSharedCloudAttempt = async (item: SharedCloudSummary) => {
    setBusy(true);
    setErrorMsg(null);
    try {
      const res = await fetch(`/api/v1/shared-labs/${encodeURIComponent(item.id)}`);
      if (!res.ok) throw new Error("Could not load shared lab from storage.");
      const rec = (await res.json()) as { spec: LabSpec; values?: Record<string, number>; imageUrl?: string; note?: string };
      onOpenLab({
        kind: "spec",
        spec: rec.spec,
        values: rec.values,
        note: rec.note || `Loaded from shared ${item.storageBackend === "aws_s3" ? "AWS S3 bucket" : "repository store"} (0 Gemini tokens).`,
        imageUrl: rec.imageUrl || item.imageUrl || undefined,
        nonce: Date.now(),
      });
    } catch (e) {
      setErrorMsg((e as Error).message || "Failed to load shared lab.");
    } finally {
      setBusy(false);
    }
  };

  const handleImportOffline = async (file: File) => {
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const text = await file.text();
      const { spec, values, imageUrl } = await parseOfflinePack(text);
      onOpenLab({
        kind: "spec",
        spec,
        values,
        note: `Loaded self-contained offline experiment (${file.name}).`,
        imageUrl,
        nonce: Date.now(),
      });
      setStatusMsg(`Imported "${spec.title}" from offline pack.`);
    } catch (e) {
      setErrorMsg((e as Error).message || "Could not read offline pack.");
    }
  };

  const openCatalogAsset = async (item: ScientificAssetItem) => {
    setBusy(true);
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      let renderPayload: { kind?: string; asset_url?: string; nodes?: RenderNode[]; annotation?: string } | undefined;
      let resolvedAsset = item;
      try {
        const res = await fetch(`/api/scientific-assets/item/${encodeURIComponent(item.id)}`);
        if (res.ok) {
          const body = (await res.json()) as {
            asset: ScientificAssetItem;
            render?: { kind?: string; asset_url?: string; nodes?: RenderNode[]; annotation?: string };
          };
          resolvedAsset = body.asset;
          renderPayload = body.render;
        }
      } catch {
        // Offline catalog fallback uses embedded asset properties directly
      }
      const spec = assetToLabSpec(resolvedAsset, renderPayload);
      onOpenLab({
        kind: "spec",
        spec,
        note: `Loaded from ${resolvedAsset.source}. ${resolvedAsset.license?.attribution ?? ""}`.trim(),
        nonce: Date.now(),
      });
    } catch (e) {
      setErrorMsg((e as Error).message || "Failed to load asset.");
    } finally {
      setBusy(false);
    }
  };

  const searchNih = async () => {
    if (!nihQuery.trim()) return;
    setBusy(true);
    setErrorMsg(null);
    setNihEntry(null);
    try {
      const res = await fetch(`/api/scientific-assets/nih/search?q=${encodeURIComponent(nihQuery.trim())}`);
      const data = (await res.json()) as { results?: NIHSearchHit[]; error?: { message: string } };
      if (!res.ok) throw new Error(data.error?.message || "NIH search failed");
      setNihHits(data.results ?? []);
      setStatusMsg(`Found ${(data.results ?? []).length} NIH 3D entries for "${nihQuery}".`);
    } catch (e) {
      setErrorMsg((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const inspectNihEntry = async (idOrRef: string) => {
    setBusy(true);
    setErrorMsg(null);
    try {
      const isUrl = idOrRef.includes("://");
      const endpoint = isUrl
        ? `/api/scientific-assets/nih/entry?reference=${encodeURIComponent(idOrRef)}`
        : `/api/scientific-assets/nih/entries/${encodeURIComponent(idOrRef)}`;
      const res = await fetch(endpoint);
      const data = (await res.json()) as NIHEntryDetail & { error?: { message: string } };
      if (!res.ok) throw new Error(data.error?.message || "Could not inspect NIH entry.");
      setNihEntry(data);
    } catch (e) {
      setErrorMsg((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const importNihFile = async (entryId: string, fileId: number) => {
    setBusy(true);
    setErrorMsg(null);
    try {
      const res = await fetch(`/api/scientific-assets/nih/entries/${encodeURIComponent(entryId)}/retrieve`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ file_id: fileId }),
      });
      const data = (await res.json()) as {
        asset?: ScientificAssetItem;
        render?: { kind?: string; asset_url?: string; nodes?: RenderNode[]; annotation?: string };
        cache_hit?: boolean;
        error?: { message: string };
      };
      if (!res.ok || !data.asset) throw new Error(data.error?.message || "NIH GLB retrieval failed.");
      const spec = assetToLabSpec(data.asset, data.render);
      onOpenLab({
        kind: "spec",
        spec,
        note: `Imported NIH 3D model ${data.asset.title}${data.cache_hit ? " (cached)" : ""}.`,
        nonce: Date.now(),
      });
    } catch (e) {
      setErrorMsg((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const retrieveMolecule = async (name: string) => {
    if (!name.trim()) return;
    setBusy(true);
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const res = await fetch(`/api/scientific-assets/molecules?name=${encodeURIComponent(name.trim())}`);
      const data = (await res.json()) as {
        asset?: ScientificAssetItem;
        render?: { kind?: string; asset_url?: string; nodes?: RenderNode[]; annotation?: string };
        error?: { message: string };
      };
      if (!res.ok || !data.asset) throw new Error(data.error?.message || `Molecule "${name}" not found.`);
      const spec = assetToLabSpec(data.asset, data.render);
      onOpenLab({
        kind: "spec",
        spec,
        note: `Loaded 3D PubChem conformer for ${data.asset.title}.`,
        nonce: Date.now(),
      });
    } catch (e) {
      // Fallback to seeded catalog molecules if offline
      const match = catalog.find(
        (c) => c.format === "molecular_json" && (c.title.toLowerCase().includes(name.toLowerCase()) || c.topic.toLowerCase().includes(name.toLowerCase())),
      );
      if (match) {
        onOpenLab({
          kind: "spec",
          spec: assetToLabSpec(match),
          note: `Loaded offline PubChem catalog conformer for ${match.title}.`,
          nonce: Date.now(),
        });
      } else {
        setErrorMsg((e as Error).message || "Could not retrieve molecule.");
      }
    } finally {
      setBusy(false);
    }
  };

  return (
    <section id="repository" aria-label="Saved attempts, offline packs & open scientific repositories" className="px-4 py-12 md:px-8">
      <div className="mx-auto max-w-6xl space-y-6">
        <div className="flex flex-col justify-between gap-4 md:flex-row md:items-end">
          <div>
            <p className="font-mono text-xs font-medium uppercase tracking-[0.2em] text-muted-foreground">Library · Offline · Open Repositories</p>
            <h2 className="mt-1 font-display text-3xl font-extrabold text-ink">Saved attempts & open 3D assets</h2>
            <p className="mt-1 max-w-2xl text-sm font-semibold text-ink/65">
              Resume your saved lab states, export or import offline <code>.paper2lab.json</code> bundles, or pull verified 3D structures from NIH 3D and PubChem.
            </p>
          </div>
          <div className="flex flex-wrap gap-1.5 rounded-full bg-white/55 p-1 glass-panel">
            {[
              { id: "saved" as const, label: `Saved Attempts (${saved.length})`, icon: Bookmark },
              { id: "catalog" as const, label: "NIH 3D & Open Assets", icon: Database },
              { id: "molecules" as const, label: "PubChem 3D Molecules", icon: Atom },
            ].map((t) => (
              <button
                key={t.id}
                type="button"
                onClick={() => setTab(t.id)}
                className={cn(
                  "inline-flex min-h-10 items-center gap-1.5 rounded-full px-4 font-display text-sm font-bold transition-all",
                  tab === t.id ? "glass-convex tint-sky text-ink shadow-sm" : "text-ink/65 hover:text-ink",
                )}
              >
                <t.icon className="size-4" /> {t.label}
              </button>
            ))}
          </div>
        </div>

        {(errorMsg || statusMsg) && (
          <div className={cn("rounded-2xl px-4 py-2.5 text-sm font-semibold", errorMsg ? "bg-blush/35 text-ink" : "bg-sky/25 text-ink")}>
            {errorMsg || statusMsg}
          </div>
        )}

        {tab === "saved" && (
          <div className="glass-panel rounded-3xl p-5 space-y-5">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex flex-wrap items-center gap-2.5 text-sm font-bold text-ink">
                <FolderOpen className="size-4 text-sky-deep" />
                <span>Saved in this browser ({saved.length})</span>
                <span className="inline-flex items-center gap-1 rounded-full bg-white/75 px-3 py-1 text-[11px] font-extrabold text-ink/75 ring-1 ring-ink/10">
                  <Cloud className="size-3.5 text-sky-deep" />
                  {storageInfo.configured
                    ? `AWS S3 Synced${storageInfo.bucket ? ` (${storageInfo.bucket})` : ""}`
                    : "Open S3 Mirror + Browser Offline Cache"}
                </span>
              </div>
              <div>
                <input
                  ref={fileInputRef}
                  type="file"
                  accept=".json,.paper2lab.json"
                  className="hidden"
                  onChange={(e) => {
                    const file = e.target.files?.[0];
                    if (file) void handleImportOffline(file);
                    e.target.value = "";
                  }}
                />
                <Button variant="glassOchre" size="sm" onClick={() => fileInputRef.current?.click()}>
                  <Upload /> Import Offline Pack (.paper2lab.json)
                </Button>
              </div>
            </div>

            {saved.length === 0 && sharedCloud.length === 0 ? (
              <p className="rounded-2xl bg-white/45 px-4 py-6 text-center text-sm font-semibold text-ink/60">
                No uploaded or saved models yet. Upload any textbook diagram above — successful simulations automatically save here and sync to the shared S3 cache so other learners reuse them with 0 Gemini tokens.
              </p>
            ) : (
              <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
                {saved.map((item) => {
                  const M = item.subject in CARD_META ? CARD_META[item.subject as keyof typeof CARD_META] : CARD_META.physics;
                  return (
                    <article key={item.id} className="glass-panel group flex flex-col overflow-hidden rounded-[2rem] p-2.5 transition-transform hover:-translate-y-1">
                      <button
                        type="button"
                        onClick={() => openSavedAttempt(item)}
                        className={cn("relative aspect-[16/10] w-full overflow-hidden rounded-[1.5rem] p-3", M.bg)}
                        aria-label={`Open ${item.title} lab`}
                      >
                        {item.imageUrl ? (
                          <img
                            src={item.imageUrl}
                            alt={item.title}
                            className="h-full w-full rounded-2xl bg-white object-contain shadow-sm transition-transform duration-500 group-hover:scale-[1.03]"
                          />
                        ) : (
                          <div className="grid h-full w-full place-items-center rounded-2xl bg-white/90 text-xs font-extrabold uppercase tracking-wider text-ink/45">
                            {M.label} Simulation
                          </div>
                        )}
                        <span className="lab-label absolute left-5 top-5" style={{ ["--stripe" as string]: M.stripe }}>
                          {M.label}
                        </span>
                        <span className="absolute right-5 top-5 rounded-full bg-white/90 px-2.5 py-0.5 text-[10px] font-extrabold text-ink/75 shadow-sm">
                          {item.storageBackend === "aws_s3" ? "AWS S3" : "Saved"}
                        </span>
                      </button>
                      <div className="flex flex-1 flex-col px-3 pb-3 pt-4">
                        <h3 className="font-display text-xl font-extrabold text-ink">{item.title}</h3>
                        <p className="mt-1 text-sm font-semibold text-ink/55 line-clamp-1">
                          {item.concept || new Date(item.savedAt).toLocaleDateString()}
                        </p>
                        <div className="mt-auto flex items-center gap-2 pt-4">
                          <Button variant={M.button} className="flex-1 min-h-11" onClick={() => openSavedAttempt(item)}>
                            <Play /> Open lab
                          </Button>
                          <Button
                            variant="glass"
                            size="round"
                            title="Download Offline Pack (.paper2lab.json)"
                            onClick={() => void buildOfflinePack(item.spec, item.values, item.imageUrl).then(triggerOfflineDownload)}
                          >
                            <Download className="size-4" />
                          </Button>
                          <Button
                            variant="ghost"
                            size="round"
                            aria-label={`Delete ${item.title}`}
                            onClick={() => void deleteSavedExperiment(item.id)}
                          >
                            <Trash2 className="size-4" />
                          </Button>
                        </div>
                      </div>
                    </article>
                  );
                })}
                {sharedCloud
                  .filter((cloud) => !saved.some((loc) => loc.title.trim().toLowerCase() === cloud.title.trim().toLowerCase()))
                  .map((cloud) => {
                    const M = CARD_META[cloud.subject] ?? CARD_META.physics;
                    return (
                      <article key={cloud.id} className="glass-panel group flex flex-col overflow-hidden rounded-[2rem] p-2.5 transition-transform hover:-translate-y-1">
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => void openSharedCloudAttempt(cloud)}
                          className={cn("relative aspect-[16/10] w-full overflow-hidden rounded-[1.5rem] p-3", M.bg)}
                          aria-label={`Open ${cloud.title} from shared S3 cache`}
                        >
                          {cloud.imageUrl ? (
                            <img
                              src={cloud.imageUrl}
                              alt={cloud.title}
                              className="h-full w-full rounded-2xl bg-white object-contain shadow-sm transition-transform duration-500 group-hover:scale-[1.03]"
                            />
                          ) : (
                            <div className="grid h-full w-full place-items-center rounded-2xl bg-white/90 text-xs font-extrabold uppercase tracking-wider text-ink/45">
                              Shared 3D Lab
                            </div>
                          )}
                          <span className="lab-label absolute left-5 top-5" style={{ ["--stripe" as string]: M.stripe }}>
                            {M.label}
                          </span>
                          <span className="absolute right-5 top-5 rounded-full bg-white/90 px-2.5 py-0.5 text-[10px] font-extrabold text-sky-deep shadow-sm">
                            {cloud.storageBackend === "aws_s3" ? "AWS S3" : "Shared Cache"}
                          </span>
                        </button>
                        <div className="flex flex-1 flex-col px-3 pb-3 pt-4">
                          <h3 className="font-display text-xl font-extrabold text-ink">{cloud.title}</h3>
                          <p className="mt-1 text-sm font-semibold text-ink/55 line-clamp-1">
                            {cloud.concept || "Shared community simulation · 0 Gemini tokens"}
                          </p>
                          <div className="mt-auto pt-4">
                            <Button variant={M.button} className="w-full min-h-11" disabled={busy} onClick={() => void openSharedCloudAttempt(cloud)}>
                              <Play /> Open lab
                            </Button>
                          </div>
                        </div>
                      </article>
                    );
                  })}
              </div>
            )}
          </div>
        )}

        {tab === "catalog" && (
          <div className="space-y-4">
            {/* Curated verified assets */}
            <div className="glass-panel rounded-3xl p-5 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="flex flex-wrap gap-1.5">
                  {(["all", "biology", "physics", "chemistry"] as const).map((s) => (
                    <button
                      key={s}
                      type="button"
                      onClick={() => setCatalogFilter(s)}
                      className={cn(
                        "rounded-full px-3 py-1 text-xs font-bold capitalize transition-all",
                        catalogFilter === s ? "glass-convex tint-ochre text-ink" : "bg-white/55 text-ink/65 hover:text-ink",
                      )}
                    >
                      {s}
                    </button>
                  ))}
                </div>
                <label className="flex items-center gap-2 rounded-full bg-white/75 px-3 py-1.5 ring-1 ring-ink/10">
                  <Search className="size-3.5 text-ink/55" />
                  <input
                    value={catalogSearch}
                    onChange={(e) => setCatalogSearch(e.target.value)}
                    placeholder="Filter curated assets..."
                    className="w-44 bg-transparent text-xs font-semibold text-ink outline-none"
                  />
                </label>
              </div>

              <div className="grid gap-3 md:grid-cols-2 lg:grid-cols-3">
                {filteredCatalog.map((item) => (
                  <div key={item.id} className="glass-panel flex flex-col justify-between rounded-2xl p-4 bg-white/55">
                    <div>
                      <div className="flex items-center justify-between gap-2 text-[11px] font-extrabold uppercase tracking-wider text-muted-foreground">
                        <span>{item.subject}</span>
                        <span className="inline-flex items-center gap-1 rounded-full bg-emerald-100 px-2 py-0.5 text-[10px] text-emerald-800">
                          <CheckCircle2 className="size-3" /> {item.license?.name || "Verified"}
                        </span>
                      </div>
                      <h3 className="mt-1 font-display text-base font-extrabold text-ink">{item.title}</h3>
                      <p className="mt-0.5 text-xs font-semibold text-ink/60">{item.source}</p>
                      {item.components && (
                        <p className="mt-1 text-[11px] text-ink/55">{item.components.length} verified parts</p>
                      )}
                    </div>
                    <div className="mt-3 flex items-center justify-between gap-2">
                      <Button variant="glassSky" size="sm" disabled={busy} onClick={() => void openCatalogAsset(item)}>
                        Open in 3D Lab
                      </Button>
                      {item.source_url && (
                        <a
                          href={item.source_url}
                          target="_blank"
                          rel="noreferrer"
                          className="inline-flex items-center gap-1 text-xs font-bold text-sky-deep hover:underline"
                        >
                          Source <ExternalLink className="size-3" />
                        </a>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            </div>

            {/* Live NIH 3D public discovery */}
            <div className="glass-panel rounded-3xl p-5 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <h3 className="flex items-center gap-1.5 font-display text-base font-extrabold text-ink">
                    <Globe className="size-4 text-sky-deep" /> Live NIH 3D Public Discovery
                  </h3>
                  <p className="text-xs font-semibold text-ink/60">Search verified public NIH 3D submissions or inspect an NIH entry ID (e.g. <code>3DPX-013379</code>).</p>
                </div>
                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    void searchNih();
                  }}
                  className="flex items-center gap-2"
                >
                  <input
                    value={nihQuery}
                    onChange={(e) => setNihQuery(e.target.value)}
                    placeholder="e.g. heart, neuron, molecule..."
                    className="rounded-full bg-white/80 px-3.5 py-1.5 text-xs font-semibold text-ink ring-1 ring-ink/10 outline-none"
                  />
                  <Button type="submit" variant="glassOchre" size="sm" disabled={busy}>
                    {busy ? <Loader2 className="animate-spin" /> : <Search />} Search NIH
                  </Button>
                </form>
              </div>

              {nihHits.length > 0 && (
                <div className="flex flex-wrap gap-2">
                  {nihHits.slice(0, 8).map((h, i) => (
                    <button
                      key={`${h.id || h.source_url || i}`}
                      type="button"
                      onClick={() => void inspectNihEntry(h.source_url || h.id || "")}
                      className="rounded-full bg-white/75 px-3 py-1.5 text-xs font-bold text-ink ring-1 ring-ink/10 hover:bg-sky/20"
                    >
                      {h.title || h.id}
                    </button>
                  ))}
                </div>
              )}

              {nihEntry && (
                <div className="rounded-2xl bg-white/65 p-4 text-xs space-y-2">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <p className="font-display text-sm font-extrabold text-ink">{nihEntry.title}</p>
                    <span className="rounded-full bg-white px-2.5 py-0.5 font-bold text-ink/70">
                      License: {nihEntry.license?.name || "Check source"}
                    </span>
                  </div>
                  {nihEntry.license?.attribution && <p className="text-ink/70">{nihEntry.license.attribution}</p>}
                  <div className="flex flex-wrap gap-2 pt-1">
                    {(nihEntry.files ?? []).map((f) => (
                      <Button key={f.id} variant="glassSky" size="sm" disabled={busy} onClick={() => void importNihFile(nihEntry.id, f.id)}>
                        Import GLB ({f.name || `file ${f.id}`})
                      </Button>
                    ))}
                  </div>
                </div>
              )}
            </div>
          </div>
        )}

        {tab === "molecules" && (
          <div className="glass-panel rounded-3xl p-5 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h3 className="flex items-center gap-1.5 font-display text-base font-extrabold text-ink">
                  <Atom className="size-4 text-blush-deep" /> PubChem 3D Conformer Retriever
                </h3>
                <p className="text-xs font-semibold text-ink/60">Fetches verified 3D atomic coordinates & bond orders from NCBI PubChem REST API.</p>
              </div>
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  void retrieveMolecule(moleculeQuery);
                }}
                className="flex items-center gap-2"
              >
                <input
                  value={moleculeQuery}
                  onChange={(e) => setMoleculeQuery(e.target.value)}
                  placeholder="water, aspirin, caffeine, glucose..."
                  className="rounded-full bg-white/80 px-3.5 py-1.5 text-xs font-semibold text-ink ring-1 ring-ink/10 outline-none"
                />
                <Button type="submit" variant="glassBlush" size="sm" disabled={busy}>
                  {busy ? <Loader2 className="animate-spin" /> : <Atom />} Load 3D Molecule
                </Button>
              </form>
            </div>
            <div className="flex flex-wrap gap-2">
              {["water", "carbon dioxide", "ethanol", "methane", "benzene", "caffeine", "aspirin", "glucose"].map((name) => (
                <button
                  key={name}
                  type="button"
                  onClick={() => {
                    setMoleculeQuery(name);
                    void retrieveMolecule(name);
                  }}
                  className="rounded-full bg-white/75 px-3 py-1.5 text-xs font-bold capitalize text-ink ring-1 ring-ink/10 hover:bg-blush/20"
                >
                  {name}
                </button>
              ))}
            </div>
          </div>
        )}
      </div>
    </section>
  );
}
