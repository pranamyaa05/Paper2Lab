import { cacheGet, cachePut, sha } from "@/lib/persist";
import { guessTemplate, specFromTemplate, TEMPLATES, type TemplateDef } from "@/labs/templates";
import { z } from "zod";
import { LabSpecSchema, TEMPLATE_IDS, type LabSpec, type PartSpec } from "@/labs/types";
import { getStatus, postJson } from "@/lib/api";
import { shrinkImage } from "@/lib/image";
import { preserveSurfaceDetails, reliefRegions } from "./relief";
import { segmentImage, type Segmentation } from "./segment";

export interface DiagramInput {
  dataUrl: string;
  name: string;
  /** Set for the built-in sample diagrams, whose concept is already known. */
  sampleId?: TemplateDef["id"];
}

export interface Analysis {
  spec: LabSpec;
  segmentation: Segmentation & { aspect: number };
  mode: "ai" | "demo" | "sample";
  /** A plain-language note on how the concept was decided. */
  note: string;
}

/** Build a demo lab from the colour regions alone: a 3D pop-up of the diagram with one part per region. */
export function popupSpec(seg: Segmentation, name: string): LabSpec {
  const parts: PartSpec[] = reliefRegions(seg).map((r) => ({
    id: `region-${r.index}`,
    name: r.name,
    short: `${Math.max(1, Math.round(r.area * 100))}% of the diagram`,
    narration: `This ${r.name.toLowerCase()} covers about ${Math.max(1, Math.round(r.area * 100))} percent of the diagram. You can rename it using the printed labels.`,
    bbox: r.bbox,
    color: r.color,
  }));
  const title = name.replace(/\.[a-z0-9]+$/i, "").replace(/[-_]+/g, " ").trim() || "Your diagram";
  return {
    template: "generic",
    subject: "physics",
    title: title.charAt(0).toUpperCase() + title.slice(1),
    concept: "3D pop-up of your diagram",
    summary: "The drawing's coloured shapes rise from the page. Choose a matching lab to try a simulation.",
    intro: parts.length
      ? "Tap a raised shape to inspect it. The original labels are on the page."
      : "You can read the original diagram here or choose a matching lab to explore it in 3D.",
    params: [
      { id: "explode", label: "Pull layers apart", min: 0, max: 1, step: 0.01, value: 0.25 },
      { id: "depth", label: "Depth", min: 0.2, max: 2, step: 0.05, value: 1 },
      { id: "spin", label: "Turntable", min: 0, max: 1, step: 1, value: 0, kind: "toggle" },
    ],
    parts,
    equations: [],
    source: "demo",
  };
}

/**
 * The short reply the AI gives when a diagram matches a built-in template: just the id, where each part
 * is, and any values printed on the diagram. Names and narration already live in the template, so the
 * AI doesn't spend output tokens repeating them.
 */
const TemplateHitSchema = z.object({
  template: z.enum(TEMPLATE_IDS).exclude(["generic"]),
  title: z.string().optional(),
  summary: z.string().optional(),
  confidence: z.number().min(0).max(1).optional(),
  parts: z.array(z.object({ id: z.string(), bbox: z.tuple([z.number(), z.number(), z.number(), z.number()]).optional() })).default([]),
  params: z.array(z.object({ id: z.string(), value: z.number() })).default([]),
});
type TemplateHit = z.infer<typeof TemplateHitSchema>;

/** Merge what the AI saw (title, part boxes, printed values) into a validated template so the physics stays correct. */
function mergeIntoTemplate(ai: TemplateHit): LabSpec {
  const base = specFromTemplate(ai.template, "ai");
  const aiParts = new Map(ai.parts.map((p) => [p.id, p]));
  base.parts = base.parts.map((p) => ({ ...p, bbox: aiParts.get(p.id)?.bbox ?? p.bbox }));
  // Start the sliders from the values the AI read off the diagram, kept inside the safe ranges.
  base.params = base.params.map((p) => {
    const v = ai.params.find((q) => q.id === p.id)?.value;
    return v === undefined ? p : { ...p, value: Math.min(p.max, Math.max(p.min, v)) };
  });
  if (ai.title) base.title = ai.title;
  if (ai.summary) base.summary = ai.summary;
  base.confidence = ai.confidence;
  return base;
}

export async function analyzeDiagram(input: DiagramInput, signal?: AbortSignal): Promise<Analysis> {
  const segmentation = preserveSurfaceDetails(await segmentImage(input.dataUrl));
  if (input.sampleId) {
    return { spec: specFromTemplate(input.sampleId, "sample"), segmentation, mode: "sample", note: `Sample diagram: ${TEMPLATES[input.sampleId].title}.` };
  }

  const status = await getStatus(true);
  // Why the on-device fallback is being used. It only applies when there is no AI key at all.
  const reason = "no AI key";
  if (status.gemini) {
    // With an AI key the diagram is always generated: busy or timed-out calls are retried, and a real
    // failure is reported to the student instead of swapping in an unrelated demo.
    const small = await shrinkImage(input.dataUrl, status.reconstruction ? 1280 : 768);
    // A diagram analysed before on this device opens at once, with no waiting on the AI.
    const ckey = await sha(small);
    try {
      const saved = await cacheGet("p2l-analysis-v5", ckey);
      if (saved) {
        const plan = (await saved.json()) as { mode: "template" | "generic"; spec: unknown; note: string };
        const hit = plan.mode === "template" ? TemplateHitSchema.safeParse(plan.spec) : null;
        if (hit?.success) return { spec: mergeIntoTemplate(hit.data), segmentation, mode: "ai", note: plan.note };
        const parsed = plan.mode === "generic" ? LabSpecSchema.safeParse(plan.spec) : null;
        if (parsed?.success) return { spec: { ...parsed.data, source: "ai" }, segmentation, mode: "ai", note: plan.note };
      }
    } catch {
      /* fall through to a fresh analysis */
    }
    let lastError: unknown;
    for (let attempt = 0; attempt < 4; attempt++) {
      if (attempt) await new Promise((r) => setTimeout(r, 6000 * attempt));
      if (signal?.aborted) throw new DOMException("Aborted", "AbortError");
      try {
        // Backend pipeline: vision agent → scientific reasoning & validation → simulation orchestrator.
        const plan = await postJson<{ mode: "template" | "generic" | "none"; spec: unknown; note: string }>(
          "/api/v1/diagram/analyze",
          { image: small.split(",")[1], mime: "image/jpeg", build_3d: !!status.reconstruction },
          signal,
        );
        if (plan.mode === "template") {
          const hit = TemplateHitSchema.safeParse(plan.spec);
          if (hit.success) {
            void cachePut("p2l-analysis-v5", ckey, JSON.stringify(plan), "application/json");
            return { spec: mergeIntoTemplate(hit.data), segmentation, mode: "ai", note: plan.note };
          }
        } else if (plan.mode === "generic") {
          const parsed = LabSpecSchema.safeParse(plan.spec);
          if (parsed.success) void cachePut("p2l-analysis-v5", ckey, JSON.stringify(plan), "application/json");
          if (parsed.success) return { spec: { ...parsed.data, source: "ai" }, segmentation, mode: "ai", note: plan.note };
        }
        lastError = new Error(plan.note || "The AI's answer could not be turned into a 3D model.");
      } catch (e) {
        if (signal?.aborted) throw e;
        lastError = e;
        // Only transient failures are worth another try.
        if (!/busy|503|429|high demand|timed out|timeout|failed to fetch|network|422|validation/i.test((e as Error).message)) break;
      }
    }
    // Final safety net: if full 3D Manifold build_3d failed, ask orchestrator without build_3d so student gets an interactive scene.
    if (status.reconstruction) {
      try {
        const fallback = await postJson<{ mode: "template" | "generic" | "none"; spec: unknown; note: string }>(
          "/api/v1/diagram/analyze",
          { image: small.split(",")[1], mime: "image/jpeg", build_3d: false },
          signal,
        );
        if (fallback.mode === "template") {
          const hit = TemplateHitSchema.safeParse(fallback.spec);
          if (hit.success) return { spec: mergeIntoTemplate(hit.data), segmentation, mode: "ai", note: fallback.note };
        } else if (fallback.mode === "generic") {
          const parsed = LabSpecSchema.safeParse(fallback.spec);
          if (parsed.success) return { spec: { ...parsed.data, source: "ai" }, segmentation, mode: "ai", note: fallback.note };
        }
      } catch {
        // surface original lastError below
      }
    }
    throw lastError instanceof Error ? lastError : new Error("The 3D model could not be generated. Please try again.");
  }

  const guess = guessTemplate(input.name);
  if (guess) {
    return {
      spec: specFromTemplate(guess.id, "demo"),
      segmentation,
      mode: "demo",
      note: `On-device mode (${reason}): matched "${TEMPLATES[guess.id].title}" from the file name.`,
    };
  }
  return {
    spec: popupSpec(segmentation, input.name),
    segmentation,
    mode: "demo",
    note: `On-device mode (${reason}): I lifted the diagram's colour regions into 3D. Pick what it shows to get a live simulation${status.gemini ? ", or try again in a minute" : ""}.`,
  };
}
