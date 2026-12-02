import { actionsFor, describeLab } from "@/labs/templates";
import type { LabSpec, ParamSpec, ParamValues, TemplatePartReplacement } from "@/labs/types";
import { getStatus, postJson } from "./api";
import { circuitCommand, validateReplacement, type ReplaceComponentAction } from "./circuitTutor";
import { circuitParameterCommand } from "./sim/circuitControls";
import type { CircuitSolution } from "./sim/circuit";
import { uploadedPartName, type UploadedCircuit } from "./sim/uploadedCircuit";

/** What the tutor makes the 3D view do while it answers. */
export type TutorAction =
  | { type: "highlight"; part: string }
  | { type: "focus"; part: string }
  | { type: "set"; param: string; value: number }
  | { type: "trigger"; action: string }
  | { type: "rotate" }
  | { type: "replace_assembly_part"; target: string; replacement: string }
  | ReplaceComponentAction
  | TemplatePartReplacement;

export interface AskAnswer {
  answer: string;
  /** Ordered actions for the 3D view: highlight, focus the camera, change a slider, run a demo, rotate. */
  actions: TutorAction[];
  /** Part to light up while the answer is read out. */
  highlight?: string;
  /** Parameter changes that demonstrate the answer in the simulation. */
  set?: Record<string, number>;
  /** Simulation trigger (e.g. "reverse", "stimulate", "drop", "restart"). */
  trigger?: string;
  /** ai = Gemini; local = answered on this device because the rules were sure; demo = no AI key. */
  via: "ai" | "demo" | "local";
  /** True when the on-device rules found exactly what the question was about. */
  confident?: boolean;
}

/** Extra words students use for each parameter, beyond its label. */
const SYNONYMS: Record<string, string[]> = {
  M: ["block m on", "big block", "block on the slope", "heavier block", "block m "],
  m: ["hanging", "small block", "hanging mass", "weight"],
  theta: ["angle", "steeper", "steep", "slope angle", "incline angle", "flatter", "tilt", "wedge"],
  mu: ["friction", "rough", "smooth", "slippery", "grip"],
  voltage: ["voltage", "volts", "battery", "power"],
  current: ["current", "amps", "amperage"],
  field: ["field", "magnet", "magnetic", "stronger magnet", "tesla"],
  magnetic_field: ["magnetic field", "magnet", "tesla", "flux"],
  turns: ["turns", "loops", "windings", "coil"],
  direction: ["direction", "polarity", "clockwise", "counterclockwise"],
  polarity: ["polarity", "direction", "clockwise", "counterclockwise"],
  stimulus: ["stimulus", "signal", "stimulate", "input", "strength"],
  myelin: ["myelin", "insulation", "sheath"],
  diameter: ["diameter", "thicker", "wider", "thinner", "axon size"],
  pH: ["ph", "acid", "acidic", "base", "basic", "alkaline", "alkali"],
  conc: ["concentration", "electrolyte", "acid", "ions", "salt"],
  energy: ["energy", "atp", "respiration", "exercise", "demand"],
  secretion: ["export", "secretion", "protein", "shipping", "vesicles"],
  cutaway: ["cut", "slice", "open", "inside"],
  outside: ["salt", "salty", "sugar", "concentrated", "dilute", "pure water", "distilled", "tonicity", "hypotonic", "hypertonic", "osmosis", "solution"],
  explode: ["apart", "explode", "separate", "layers"],
  depth: ["depth", "thick", "height"],
  spin: ["spin", "rotate", "turntable"],
  heat_level: ["heat", "burner", "flame", "temperature"],
  burner_temp: ["temperature", "heat", "burner", "flame"],
};

const UP = ["increase", "more", "higher", "bigger", "larger", "raise", "stronger", "heavier", "steeper", "faster", "double", "add", "up", "thicker", "wider", "rougher", "basic", "alkaline", "turn on"];
const DOWN = ["decrease", "less", "lower", "smaller", "reduce", "weaker", "lighter", "flatter", "slower", "half", "remove", "down", "thinner", "smoother", "no ", "without", "acidic", "turn off", "zero"];

const words = (s: string) => s.toLowerCase().replace(/[^a-z0-9µ° ]/g, " ");

function findParam(spec: LabSpec, q: string): ParamSpec | undefined {
  let best: { p: ParamSpec; score: number } | undefined;
  for (const p of spec.params) {
    const keys = [p.label.toLowerCase(), p.id.toLowerCase(), ...(SYNONYMS[p.id] ?? [])];
    const score = keys.reduce((s, k) => (q.includes(k.toLowerCase()) ? s + k.length : s), 0);
    if (score > 0 && (!best || score > best.score)) best = { p, score };
  }
  return best?.p;
}

function findPart(spec: LabSpec, q: string) {
  let best: { id: string; score: number } | undefined;
  for (const part of spec.parts) {
    const name = part.name.toLowerCase().replace(/\(.*?\)/g, "");
    const tokens = name.split(/\s+/).filter((t) => t.length >= 4);
    let score = q.includes(name.trim()) ? 10 : 0;
    score += tokens.filter((t) => q.includes(t.replace(/s$/, ""))).length * 3;
    if (q.includes(part.id.toLowerCase())) score += 2;
    if (score > 0 && (!best || score > best.score)) best = { id: part.id, score };
  }
  return best?.id;
}

const fmt = (n: number, p: ParamSpec) => `${Number.isInteger(p.step) ? Math.round(n) : n.toFixed(p.step < 0.1 ? 2 : 1)}${p.unit ? ` ${p.unit}` : ""}`;

const ROTATE = /\b(rotate|all sides|other side|from behind|turn it around|spin it around|360)\b/;
const CLAIMED_REPLACEMENT = /\b(?:i|we)(?:['’]ve| have| just)?\s+(?:successfully\s+)?(?:replaced|swapped|changed)\b[^.!?]*\b(?:with|to|for)\b/i;
const REVERSE_INTENT = /\b(reverse|flip|invert|opposite|other way|clockwise|anticlockwise|counterclockwise)\b/;

function findAction(spec: LabSpec, q: string) {
  const actions = actionsFor(spec);
  if (REVERSE_INTENT.test(q)) {
    const rev = actions.find((a) => a.id === "reverse");
    if (rev) return rev;
  }
  return actions.find((a) => q.includes(a.id.toLowerCase()) || q.includes(a.label.toLowerCase()));
}

/** Turn a part, slider changes and trigger into the action list the 3D view runs. */
function toActions(a: Omit<AskAnswer, "actions">, q: string): TutorAction[] {
  const out: TutorAction[] = [];
  if (a.highlight) out.push({ type: "highlight", part: a.highlight }, { type: "focus", part: a.highlight });
  for (const [param, value] of Object.entries(a.set ?? {})) out.push({ type: "set", param, value });
  if (a.trigger) out.push({ type: "trigger", action: a.trigger });
  if (ROTATE.test(q)) out.push({ type: "rotate" });
  return out;
}

/** Rule-based tutor for demo mode: finds the part or parameter the question is about and acts on it. */
export function localAnswer(spec: LabSpec, values: ParamValues, question: string): AskAnswer {
  const q = ` ${words(question)} `;
  if (ROTATE.test(q) && !findPart(spec, q) && !findParam(spec, q) && !findAction(spec, q)) {
    return { answer: "Here it is from every side. Drag the model any time to look around yourself.", actions: [{ type: "rotate" }], via: "demo", confident: true };
  }
  const a = localCore(spec, values, question);
  return { ...a, actions: toActions(a, q) };
}

function localCore(spec: LabSpec, values: ParamValues, question: string): Omit<AskAnswer, "actions"> {
  const q = ` ${words(question)} `;
  const param = findParam(spec, q);
  const partId = findPart(spec, q);
  const actionMatch = findAction(spec, q);
  const isReverse = REVERSE_INTENT.test(q);
  const isTriggerVerb = /\b(trigger|run|fire|stimulate|drop|drip|restart|reset|show|demo|try|do)\b/.test(q);

  if (actionMatch && (isReverse || isTriggerVerb)) {
    const answer =
      actionMatch.id === "reverse"
        ? "Reversed the battery polarity — current flows the opposite way and the coil spins in the opposite direction."
        : `Running “${actionMatch.label}” in the simulation now.`;
    return { answer, trigger: actionMatch.id, highlight: partId, via: "demo", confident: true };
  }

  if (isReverse) {
    const revParam =
      spec.params.find((p) => /^(reverse|direction|polarity|current_dir)$/i.test(p.id)) ??
      spec.params.find((p) => p.min < 0 && /(voltage|current|speed|velocity|torque|direction|polarity)/i.test(`${p.id} ${p.label}`)) ??
      (param && param.min < 0 ? param : undefined);
    if (revParam) {
      const cur = values[revParam.id] ?? revParam.value;
      const nextRaw = revParam.kind === "toggle" || (revParam.min === 0 && revParam.max === 1) ? (cur >= 0.5 ? 0 : 1) : cur === 0 ? revParam.min : -cur;
      const snapped = revParam.min + Math.round((nextRaw - revParam.min) / revParam.step) * revParam.step;
      const next = Math.min(revParam.max, Math.max(revParam.min, Math.abs(snapped) < 1e-9 ? 0 : snapped));
      const after = describeLab(spec, { ...values, [revParam.id]: next });
      return {
        answer: `Flipped ${revParam.label.toLowerCase()} to ${fmt(next, revParam)} so the direction reverses. ${after.headline}`,
        set: { [revParam.id]: next },
        highlight: partId,
        via: "demo",
        confident: true,
      };
    }
  }

  const isChange = /what if|what happens|increase|decrease|more|less|double|half|set|make|change|adjust|switch|without|remove|add|turn|higher|lower|steeper|stronger|weaker|heavier|lighter|faster|slower|hotter|cooler|to -?\d/.test(q);

  if (param && isChange) {
    const cur = values[param.id] ?? param.value;
    const num = /(?:to|=|at|of)\s*(-?\d+(?:\.\d+)?)/.exec(q) ?? /(-?\d+(?:\.\d+)?)\s*(?:kg|°|deg|degrees|a|amps|t|v|volts|mv|µm|um|%)?\s*$/.exec(q.trim());
    let next: number;
    if (param.kind === "toggle") {
      next = DOWN.some((w) => q.includes(w)) ? param.min : param.max;
    } else if (num) {
      next = parseFloat(num[1]!);
    } else if (q.includes("double")) {
      next = cur * 2;
    } else if (q.includes("half")) {
      next = cur / 2;
    } else {
      const ups = UP.filter((w) => q.includes(w)).length;
      const downs = DOWN.filter((w) => q.includes(w)).length;
      next = cur + (ups >= downs ? 1 : -1) * (param.max - param.min) * 0.25;
    }
    next = Math.min(param.max, Math.max(param.min, Math.round(next / param.step) * param.step));
    const before = describeLab(spec, values);
    const after = describeLab(spec, { ...values, [param.id]: next });
    const changes = after.stats
      .map((s, i) => ({ s, b: before.stats[i] }))
      .filter(({ s, b }) => b && b.value !== s.value)
      .slice(0, 3)
      .map(({ s, b }) => `${s.label} goes from ${b!.value} to ${s.value}`);
    const verb = param.kind === "toggle" ? (next >= 0.5 ? "switch on" : "switch off") : next > cur ? "raise" : next < cur ? "lower" : "keep";
    const what = param.kind === "toggle" ? param.label.toLowerCase() : `${param.label.toLowerCase()} from ${fmt(cur, param)} to ${fmt(next, param)}`;
    return {
      answer: `Let's try it: I'll ${verb} the ${what}. ${after.headline}${changes.length ? ` ${changes.join("; ")}.` : ""}`,
      set: { [param.id]: next },
      highlight: partId,
      via: "demo",
      confident: true,
    };
  }

  if (partId) {
    const part = spec.parts.find((p) => p.id === partId)!;
    // "What does X do?" is answered by the part's own narration; open questions that merely mention a part go to the AI.
    const simple = /^\s*(what|which|where|explain|describe|tell me|show me)\b/.test(q) && !/why|how come|what if|compare|difference|instead/.test(q);
    return { answer: part.narration || `${part.name}: ${part.short}.`, highlight: partId, via: "demo", confident: simple };
  }

  if (/why|how does|how do|explain|what is this|what's happening|what is happening/.test(q)) {
    const now = describeLab(spec, values);
    return {
      answer: `${spec.intro} Right now: ${now.headline}${spec.equations.length ? ` The key relation is ${spec.equations[0]}.` : ""}`,
      via: "demo",
    };
  }

  const exampleParam = spec.params[0];
  const examplePart = spec.parts[0];
  return {
    answer: `In demo mode I can explain any part or test a change. Try "what does the ${examplePart?.name.toLowerCase() ?? "first part"} do?"${exampleParam ? ` or "what if I increase the ${exampleParam.label.toLowerCase()}?"` : ""}. Add a Gemini key for open-ended questions.`,
    via: "demo",
  };
}

/** Ask the AI tutor when a key is set; otherwise answer with the local rules. */
export async function askDiagram(
  spec: LabSpec,
  values: ParamValues,
  question: string,
  language: string,
  history: { role: "you" | "tutor"; text: string }[] = [],
  circuit?: UploadedCircuit,
  sample?: CircuitSolution,
): Promise<AskAnswer> {
  const command = (circuit && circuitParameterCommand(question, circuit)) ?? circuitCommand(question, circuit);
  if (command !== null) {
    return typeof command === "string"
      ? { answer: command, actions: [], via: "local" }
      : { answer: "", actions: [command], via: "local" };
  }
  const local = localAnswer(circuit ? { ...spec, params: [] } : spec, values, question);
  const status = await getStatus();
  if (!status.gemini) return local;
  // Efficiency: anything the on-device rules are sure about never costs an AI request.
  if (local.confident) return { ...local, via: "local" };
  try {
    // Spatial tutor agent on the backend. It gets a snapshot of the live simulation, which runs here in the browser.
    const r = await postJson<{
      answer?: string;
      actions?: TutorAction[];
      replacement_requested?: boolean;
      parameter_change_requested?: boolean;
    }>("/api/v1/tutor/ask", {
      question,
      language,
      history: history.slice(-6).map((h) => ({ role: h.role, text: h.text.slice(0, 300) })),
      lab: {
        title: spec.title,
        template: spec.template,
        equations: spec.equations,
        parts: spec.parts.map((p) => ({ id: p.id, name: p.name, short: p.short })),
        params: spec.params.map((p) => ({
          id: p.id,
          label: p.label,
          unit: p.unit,
          min: p.min,
          max: p.max,
          value: circuit ? p.value : (values[p.id] ?? p.value),
        })),
        actions: actionsFor(spec),
        readout: circuit
          ? {
              topology: circuit.topology,
              seriesImpedanceOhms: circuit.impedanceOhms,
              sampleTimeSeconds: sample?.timeSeconds ?? null,
              branchVoltagesVolts: sample?.branchVoltagesVolts ?? null,
              branchCurrentsAmps: sample?.branchCurrentsAmps ?? null,
              components: circuit.graph.components.map((part) => ({
                id: part.id,
                label: uploadedPartName(circuit, part),
                parameters: part.parameters,
              })),
            }
          : describeLab(spec, values),
        ...(circuit && { circuit_components: circuit.graph.components.map(({ id, type }) => ({ id, type })) }),
      },
    });
    const replacements = (r.actions ?? []).filter((action) => action.type === "replace_component");
    if (r.replacement_requested || replacements.length) {
      try {
        if (replacements.length !== 1) throw new Error("I couldn't resolve exactly one supported replacement. Use the displayed component ID.");
        return { answer: "", actions: [validateReplacement(replacements[0], circuit)], via: "local" };
      } catch (error) {
        return { answer: (error as Error).message, actions: [], via: "local" };
      }
    }
    if (
      r.answer &&
      CLAIMED_REPLACEMENT.test(r.answer) &&
      (circuit || /\b(?:resistor|inductor|capacitor|bulb|lamp|switch|voltage source|component)\b/i.test(r.answer))
    ) {
      return { answer: "The circuit was kept as it was. To replace a part, specify its ID and the new component type.", actions: [], via: "local" };
    }
    const actions = sanitizeActions(spec, r.actions ?? [], !!circuit);
    if (circuit && (r.parameter_change_requested || (r.actions ?? []).some((action) => action.type === "set"))) {
      const valid = actions.filter((action) => action.type === "set");
      return valid.length
        ? { answer: "", actions: valid, via: "local" }
        : { answer: "I couldn't apply that setting. Use the unit and range shown in the Experiment panel.", actions: [], via: "local" };
    }
    const set = Object.fromEntries(actions.flatMap((a) => (a.type === "set" ? [[a.param, a.value]] : [])));
    const highlight = actions.find((a): a is Extract<TutorAction, { type: "highlight" }> => a.type === "highlight")?.part;
    return { answer: r.answer ?? "I couldn't work that out. Try asking about one part.", actions, highlight, set, via: "ai" };
  } catch {
    return local;
  }
}

/** Keep only actions that refer to this lab's real parts, sliders and demonstrations, with values in range. */
export function sanitizeActions(spec: LabSpec, actions: TutorAction[], strictRange = false): TutorAction[] {
  const parts = new Set(spec.parts.map((p) => p.id));
  const demos = new Set(actionsFor(spec).map((a) => a.id));
  return actions.flatMap((a): TutorAction[] => {
    if ((a.type === "highlight" || a.type === "focus") && parts.has(a.part)) return [a];
    if (a.type === "trigger" && demos.has(a.action)) return [a];
    if (a.type === "rotate") return [a];
    if (a.type === "set") {
      const p = spec.params.find((x) => x.id === a.param);
      if (!p || !Number.isFinite(a.value) || (strictRange && (a.value < p.min || a.value > p.max))) return [];
      return [{ ...a, value: Math.min(p.max, Math.max(p.min, a.value)) }];
    }
    return [];
  });
}
