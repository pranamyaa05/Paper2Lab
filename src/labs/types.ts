import { z } from "zod";

export type TemplatePartReplacement =
  | { type: "replace_lab_part"; part: "beaker"; variant: "beaker" | "flask" }
  | { type: "replace_lab_part"; part: "blockm"; variant: "weight"; massKg: number };

export const SUBJECTS = ["physics", "biology", "chemistry"] as const;
export type Subject = (typeof SUBJECTS)[number];

export const TEMPLATE_IDS = ["pulley-incline", "dc-motor", "neuron", "animal-cell", "phenolphthalein", "electrolysis", "generic"] as const;
export type TemplateId = (typeof TEMPLATE_IDS)[number];

const vec3 = z.tuple([z.number(), z.number(), z.number()]);
const formula = z.union([z.string().max(200), z.number()]);

export const ParamSchema = z.object({
  id: z.string().regex(/^[A-Za-z_][A-Za-z0-9_]*$/),
  label: z.string(),
  unit: z.string().optional(),
  min: z.number(),
  max: z.number(),
  step: z.number().positive(),
  value: z.number(),
  kind: z.enum(["slider", "toggle"]).optional(),
});
export type ParamSpec = z.infer<typeof ParamSchema>;

export const MotionSchema = z.object({
  type: z.enum(["spin", "oscillate", "slide", "pulse", "orbit", "flow", "rotate"]),
  axis: z.enum(["x", "y", "z"]).default("y"),
  /** Formula over the lab's parameter ids and t (seconds). */
  speed: formula.default(1),
  amplitude: formula.default(0.3),
});
export type MotionSpec = z.infer<typeof MotionSchema>;

/** A motion on one named mesh of a server-built model; `pivot` is in model space. */
export const PartMotionSchema = MotionSchema.extend({ pivot: vec3.optional() });
export type PartMotionSpec = z.infer<typeof PartMotionSchema>;

export const PartKindSchema = z.enum(["solid", "glass", "liquid", "ray", "field"]);
export type PartKind = z.infer<typeof PartKindSchema>;

export const PartSchema = z.object({
  id: z.string(),
  geometry: z.object({ size: vec3, estimated: z.boolean(), type: z.string() }).optional(),
  name: z.string(),
  short: z.string().default(""),
  narration: z.string().default(""),
  /** Where the part is in the uploaded image, as fractions [x, y, w, h]. */
  bbox: z.tuple([z.number(), z.number(), z.number(), z.number()]).optional(),
  color: z.string().optional(),
  kind: PartKindSchema.optional(),
  attached_to: z.string().optional(),
  members: z.array(z.string()).optional(),
  waypoints: z.array(vec3).optional(),
  motion: PartMotionSchema.optional(),
});
export type PartSpec = z.infer<typeof PartSchema>;


export const PrimitiveSchema = z.object({
  id: z.string(),
  part: z.string().optional(),
  shape: z.enum(["box", "sphere", "cylinder", "cone", "torus", "capsule", "arrow"]),
  position: vec3,
  size: vec3.default([1, 1, 1]),
  rotation: vec3.default([0, 0, 0]),
  color: z.string().default("#a9c6f7"),
  opacity: z.number().min(0).max(1).default(1),
  motion: MotionSchema.optional(),
});
export type PrimitiveSpec = z.infer<typeof PrimitiveSchema>;

export const ReadoutSchema = z.object({ label: z.string(), formula, unit: z.string().optional() });
export type ReadoutSpec = z.infer<typeof ReadoutSchema>;

const portId = z.string().regex(/^[A-Za-z][A-Za-z0-9_-]{0,39}:[pn]$/);
const jointId = z.string().regex(/^n[1-9][0-9]*:joint(?:-[1-9][0-9]*)?$/);
const wireEndpoint = z.union([portId, jointId]);
export const CircuitAssemblySchema = z.object({
  version: z.enum(["series-assembly-1", "circuit-network-1"]),
  sourceId: z.string(),
  waveform: z.enum(["dc", "sine"]),
  components: z.array(z.object({
    id: z.string(),
    type: z.enum(["resistor", "inductor", "capacitor", "voltage_source", "switch", "bulb", "ammeter", "voltmeter"]),
    parameters: z.record(z.string(), z.union([z.number(), z.boolean()])),
    teachingDefaults: z.boolean(),
  })).min(2),
  terminals: z.record(portId, vec3),
  junctions: z.record(jointId, vec3).optional(),
  nodes: z.record(portId, z.string().regex(/^n[1-9][0-9]*$/)).optional(),
  wires: z.array(z.object({ id: z.string(), from: wireEndpoint, to: wireEndpoint, points: z.array(vec3).min(2) })).min(2),
});
export type CircuitAssembly = z.infer<typeof CircuitAssemblySchema>;

const SimulationValidationSchema = z.object({
  assemblyStatus: z.enum(["generated", "partial"]).optional(),
  simulation: z.enum(["solver", "formulas", "unavailable"]).optional(),
  assumptions: z.array(z.string()).optional(),
  warnings: z.array(z.string()).optional(),
  repairs: z.array(z.string()).optional(),
  scientificReview: z.string().optional(),
});
export type SimulationValidation = z.infer<typeof SimulationValidationSchema>;

export const LabSpecSchema = z.object({
  simulationValidation: SimulationValidationSchema.optional(),
  template: z.enum(TEMPLATE_IDS),
  subject: z.enum([...SUBJECTS, "other"]),
  title: z.string(),
  concept: z.string().default(""),
  summary: z.string().default(""),
  intro: z.string().default(""),
  params: z.array(ParamSchema).default([]),
  parts: z.array(PartSchema).default([]),
  equations: z.array(z.string()).default([]),
  /** Generic labs only: the 3D scene, built from simple shapes. */
  scene: z.array(PrimitiveSchema).max(80).optional(),
  /** A server-built glTF binary with one named, selectable mesh per teaching part. */
  model: z.string().max(2_700_000).regex(/^data:model\/gltf-binary;base64,[A-Za-z0-9+/]+=*$/).optional(),
  /** Optional high-fidelity separated component 3D model generated by Blender 5.3 / Blender Engine. */
  modelUrl: z.string().optional(),
  componentAssemblyId: z.string().regex(/^[A-Za-z0-9_-]{24}$/).optional(),
  assembly: CircuitAssemblySchema.optional(),
  /** Generic labs only: live numbers computed from parameters. */
  readouts: z.array(ReadoutSchema).max(6).optional(),
  confidence: z.number().min(0).max(1).optional(),
  attribution: z.string().optional(),
  sourceUrl: z.string().optional(),
  licenseName: z.string().optional(),
});
export type LabSpec = z.infer<typeof LabSpecSchema> & {
  /** Where this spec came from. */
  source: "sample" | "ai" | "demo" | "manual" | "repository" | "offline";
};

export type ParamValues = Record<string, number>;

export interface Readout {
  headline: string;
  stats: { label: string; value: string }[];
}
