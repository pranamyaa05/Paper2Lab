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
  confirmedConnection?: [string, string];
}

export interface Analysis {
  spec: LabSpec;
  segmentation: Segmentation & { aspect: number };
  mode: "ai" | "demo" | "sample";
  /** A plain-language note on how the concept was decided. */
  note: string;
  validation?: {
    scientificReview?: string; simulation?: "solver" | "formulas" | "unavailable"; geometryScale?: "schematic";
    assumptions?: string[]; warnings?: string[]; repairs?: string[];
  };
  interpretation?: { observedRelationships?: string[]; circuit?: { evidence?: string } };
}

export class DiagramConfirmation extends Error {
  constructor(message: string, public readonly suggestedConnection?: [string, string], public readonly alternatives?: string[]) {
    super(message);
  }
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

  const status = await getStatus();
  if (status.backendUnavailable) throw new Error("The Paper2Lab backend is unavailable. Try the upload again once the server responds.");
  // Why the on-device fallback is being used. It only applies when there is no AI key at all.
  const reason = "no AI key";
  if (status.gemini || status.localVision) {
    const small = await shrinkImage(input.dataUrl, status.reconstruction ? 1280 : 768);
    const deadline = AbortSignal.timeout(175_000);
    const plan = await postJson<{
      mode: "template" | "generic" | "none" | "confirmation";
      spec: unknown; note: string; suggestedConnection?: [string, string]; alternatives?: string[];
      validation?: Analysis["validation"]; interpretation?: Analysis["interpretation"];
    }>(
      "/api/v1/diagram/analyze",
      { image: small.split(",")[1], mime: "image/jpeg", build_3d: !!status.reconstruction,
        ...(input.confirmedConnection && { confirmed_connection: input.confirmedConnection }) },
      signal ? AbortSignal.any([signal, deadline]) : deadline,
    ).catch(error => {
      if (deadline.aborted && !signal?.aborted) throw new Error("The browser stopped waiting for the generation response after 175 seconds. A retry can reuse completed stages.");
      throw error;
    });
    if (plan.mode === "confirmation") throw new DiagramConfirmation(plan.note, plan.suggestedConnection, plan.alternatives);
    const context = { segmentation, mode: "ai" as const, note: plan.note, validation: plan.validation, interpretation: plan.interpretation };
    if (plan.mode === "template") {
      const hit = TemplateHitSchema.safeParse(plan.spec);
      if (hit.success) return { ...context, spec: mergeIntoTemplate(hit.data) };
    } else if (plan.mode === "generic") {
      const parsed = LabSpecSchema.safeParse(plan.spec);
      if (parsed.success) return { ...context, spec: { ...parsed.data, source: "ai" } };
    }
    throw new Error(plan.note || "The AI's answer could not be turned into a 3D model.");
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
