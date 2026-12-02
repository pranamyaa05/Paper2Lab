import type { ParamSpec } from "@/labs/types";
import { createCircuitComponent } from "./circuitGraph";
import { solveUploadedCircuit, type UploadedCircuit } from "./uploadedCircuit";

export interface CircuitControl extends ParamSpec {
  partId: string;
  field: string;
  scale: number;
  unit: string;
}

export function circuitControls(circuit: UploadedCircuit): CircuitControl[] {
  const controls: CircuitControl[] = [];
  const add = (partId: string, field: string, value: number, label: string, unit: string,
               min: number, max: number, step: number, scale = 1, kind?: "slider" | "toggle") => {
    const displayValue = value / scale;
    controls.push({ id: `${partId}:${field}`, partId, field, label, unit, value: displayValue,
      min: Math.min(min, displayValue), max: Math.max(max, displayValue), step, scale, ...(kind && { kind }) });
  };
  const count = (type: string) => circuit.graph.components.filter(part => part.type === type).length;
  for (const part of circuit.graph.components) {
    const label = (name: string) => count(part.type) > 1 ? `${name} (${part.id})` : name;
    switch (part.type) {
      case "voltage_source":
        if (part.parameters.frequencyHertz) {
          add(part.id, "amplitudeVolts", part.parameters.amplitudeVolts ?? 0, "AC amplitude", "V", 0, 30, .1);
          add(part.id, "frequencyHertz", part.parameters.frequencyHertz, "Frequency", "Hz", 1, 400, 1);
        } else add(part.id, "voltageVolts", part.parameters.voltageVolts, "DC voltage", "V", -30, 30, .1);
        break;
      case "resistor": add(part.id, "resistanceOhms", part.parameters.resistanceOhms, label("Resistance"), "Ω", 1, 1000, 1); break;
      case "bulb": add(part.id, "resistanceOhms", part.parameters.resistanceOhms, label("Bulb resistance"), "Ω", 1, 1000, 1); break;
      case "inductor": add(part.id, "inductanceHenries", part.parameters.inductanceHenries, label("Inductance"), "mH", .01, 1000, 1, .001); break;
      case "capacitor": add(part.id, "capacitanceFarads", part.parameters.capacitanceFarads, label("Capacitance"), "µF", .01, 100, .01, 1e-6); break;
      case "switch": add(part.id, "closed", part.parameters.closed ? 1 : 0, label("Switch (Closed / Open)"), "", 0, 1, 1, 1, "toggle"); break;
    }
  }
  return controls;
}

export function editCircuitParameter(circuit: UploadedCircuit, id: string, value: number) {
  const control = circuitControls(circuit).find(item => item.id === id);
  if (!control || !Number.isFinite(value)) throw new Error("Choose a valid circuit setting.");
  if (value < control.min || value > control.max) {
    throw new Error(`${control.label} must be between ${control.min} and ${control.max} ${control.unit}.`);
  }
  const components = circuit.graph.components.map(part => part.id === control.partId
    ? createCircuitComponent(part.id, part.type, {
        ...part.parameters,
        [control.field]: control.field === "closed" ? value >= 0.5 : value * control.scale,
      })
    : part);
  return { control, circuit: { ...solveUploadedCircuit({ ...circuit.graph, components }, circuit.sourceId, circuit.probeId, circuit.unspecifiedInitial),
    ...(circuit.componentAssets && { componentAssets: circuit.componentAssets }) } };
}

/** Relate common learner vocabulary to the exact settings in the current graph. */
export function circuitParameterCommand(question: string, circuit: UploadedCircuit) {
  const qLower = question.trim().toLowerCase();
  const sw = circuitControls(circuit).find(c => c.field === "closed");
  if (sw && /\b(open|close|toggle|flip|turn on|turn off)\b.*\b(switch|circuit)\b|\b(switch)\b.*\b(open|close|on|off)\b/.test(qLower)) {
    const wantClosed = /\b(close|closed|on|shut|turn on)\b/.test(qLower) ? 1 : /\b(open|off|break|turn off)\b/.test(qLower) ? 0 : sw.value >= 0.5 ? 0 : 1;
    return { type: "set" as const, param: sw.id, value: wantClosed };
  }
  const match = /^(?:(?:please|(?:can|could|would) you)\s+)*(?:set|change|adjust)\s+(?:the\s+)?(.+?)\s*(?:\bto\b|=)\s*([+-]?(?:\d+(?:\.\d+)?|\.\d+)(?:e[+-]?\d+)?)\s*([^?!.]*?)[.?!]?$/iu.exec(question.trim());
  if (!match) return null;
  const query = match[1]!.trim().toLowerCase();
  const suffix = match[3]!.trim().replace(/[μ]/g, "µ");
  const controls = circuitControls(circuit);
  const aliases: Record<string, string[]> = {
    resistanceOhms: ["resistance", "resistor", "bulb", "lamp", "r"],
    inductanceHenries: ["inductance", "inductor", "coil", "l"],
    capacitanceFarads: ["capacitance", "capacitor", "c"],
    amplitudeVolts: ["amplitude", "voltage", "ac voltage", "ac amplitude"],
    frequencyHertz: ["frequency", "source frequency", "ac frequency"],
    voltageVolts: ["voltage", "dc voltage", "source voltage"],
  };
  const candidates = controls.filter(control => {
    const names = aliases[control.field] ?? [];
    const id = control.partId.toLowerCase();
    return query === control.id.toLowerCase() || query === control.label.toLowerCase() ||
      names.some(name => query === name || query === `${id} ${name}` || query === `${name} ${id}`) ||
      (query === id && controls.filter(item => item.partId === control.partId).length === 1);
  });
  if (!candidates.length) return "That setting is not available in this circuit. Check the component and its ID.";
  if (candidates.length > 1) return "More than one component matches. Include its ID with the setting.";
  const control = candidates[0]!;
  const units: Record<string, Record<string, number>> = {
    "Ω": { "Ω": 1, ohm: 1, ohms: 1, "kΩ": 1000, kohm: 1000, kiloohms: 1000, "MΩ": 1e6 },
    mH: { H: 1, henry: 1, henries: 1, mH: .001, uH: 1e-6, "µH": 1e-6 },
    "µF": { F: 1, farad: 1, farads: 1, mF: .001, "µF": 1e-6, uF: 1e-6, nF: 1e-9, pF: 1e-12 },
    V: { V: 1, v: 1, volt: 1, volts: 1, mV: .001 },
    Hz: { Hz: 1, hz: 1, hertz: 1, kHz: 1000, khz: 1000 },
  };
  const multiplier = suffix ? units[control.unit]?.[suffix] ?? units[control.unit]?.[suffix.toLowerCase()] : control.scale;
  if (typeof multiplier !== "number") return `Use a unit compatible with ${control.label}, such as ${control.unit}.`;
  return { type: "set" as const, param: control.id, value: Number(match[2]) * multiplier / control.scale };
}
