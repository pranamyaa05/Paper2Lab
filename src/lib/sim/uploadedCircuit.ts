import type { CircuitAssembly, LabSpec } from "@/labs/types";
import { CircuitEngine, type CircuitSolution, type CircuitState } from "./circuit";
import {
  CIRCUIT_VERSION, createCircuitComponent, replaceCircuitComponent, type CircuitComponent, type CircuitComponentType,
  type CircuitGraph, type CircuitParameters,
} from "./circuitGraph";

export const COMPONENT_NAMES: Record<CircuitComponentType, string> = {
  resistor: "Resistor", bulb: "Light bulb", inductor: "Inductor", capacitor: "Capacitor", voltage_source: "Voltage source", switch: "Switch",
  ammeter: "Ammeter", voltmeter: "Voltmeter",
};

export interface UploadedCircuit {
  graph: CircuitGraph;
  sourceId: string;
  probeId: string;
  topology: string;
  samples: CircuitSolution[];
  impedanceOhms: number | null;
  phaseDegrees: number | null;
  meanAcPowerWatts: number | null;
  unspecifiedInitial: readonly string[];
  initialState: CircuitState;
  componentAssets?: Record<string, { variant: "wirewound_rheostat"; model: string }>;
}

/** Last accepted solver sample at or before the shared playhead. */
export function circuitSampleIndex(circuit: UploadedCircuit, time: number): number {
  let low = 0, high = circuit.samples.length;
  while (low < high) {
    const middle = (low + high) >>> 1;
    if (circuit.samples[middle]!.timeSeconds <= time) low = middle + 1;
    else high = middle;
  }
  return low - 1;
}

function bindValidatedAssembly(spec: LabSpec, assembly: CircuitAssembly): UploadedCircuit | null {
  const named = new Set(spec.parts.map(part => part.id));
  try {
    const components = assembly.components.map(part => {
      if (!named.has(part.id)) throw new Error("A circuit component is missing from the named assembly.");
      return createCircuitComponent(part.id, part.type, part.parameters);
    });
    const network = assembly.version === "circuit-network-1";
    if (network ? !assembly.nodes || !assembly.junctions : assembly.wires.length !== assembly.components.length) return null;
    const terminalNodes = network ? assembly.nodes! : Object.fromEntries(assembly.wires.flatMap((wire, index) =>
      [[wire.from, `n${index + 1}`], [wire.to, `n${index + 1}`]]));
    const ground = terminalNodes[`${assembly.sourceId}:n`];
    if (!ground) return null;
    const endpoints = { ...assembly.terminals, ...assembly.junctions };
    const endpointNodes = { ...terminalNodes, ...Object.fromEntries(Object.keys(assembly.junctions ?? {}).map(key => [key, key.split(":")[0]!])) };
    const adjacent = new Map(Object.keys(endpoints).map(key => [key, new Set<string>()]));
    const wireIds = new Set<string>();
    for (const wire of assembly.wires) {
      if (!named.has(wire.id) || wireIds.has(wire.id) || !endpointNodes[wire.from] || endpointNodes[wire.from] !== endpointNodes[wire.to]) return null;
      wireIds.add(wire.id);
      [wire.from, wire.to].forEach((key, endpoint) => {
        const declared = endpoints[key];
        const point = wire.points[endpoint === 0 ? 0 : wire.points.length - 1]!;
        if (!declared || point.some((value, index) => Math.abs(value - declared[index]!) > 1e-6)) {
          throw new Error("A wire does not reach its terminal or junction.");
        }
      });
      adjacent.get(wire.from)!.add(wire.to);
      adjacent.get(wire.to)!.add(wire.from);
    }
    const nodes = [...new Set(Object.values(terminalNodes))];
    for (const node of nodes) {
      const declared = Object.keys(endpointNodes).filter(key => endpointNodes[key] === node);
      const reached = new Set([declared[0]!]);
      for (const key of reached) for (const neighbor of adjacent.get(key) ?? []) reached.add(neighbor);
      if (declared.length < 2 || reached.size !== declared.length) return null;
    }
    if (Object.keys(terminalNodes).length !== 2 * components.length ||
        Object.keys(endpoints).some(key => !adjacent.get(key)!.size)) return null;
    const connections = Object.entries(terminalNodes).map(([key, nodeId]) => {
      const [componentId, terminal] = key.split(":") as [string, "p" | "n"];
      return { componentId, terminal, nodeId };
    });
    const probe = components.find(part => part.type === "voltmeter") ??
      components.find(part => part.type === "inductor" || part.type === "capacitor") ??
      components.find(part => part.id !== assembly.sourceId)!;
    return solveUploadedCircuit({
      version: CIRCUIT_VERSION, ground, nodes: nodes.map(id => ({ id })), components, connections,
    }, assembly.sourceId, probe.id);
  } catch {
    return null;
  }
}

function partType(name: string): CircuitComponentType | undefined {
  const label = name.trim().toLowerCase();
  if (/^(?:ac |dc )?(?:voltage source|battery|power supply)(?:\s+[a-z]?\d+)?$/.test(label)) return "voltage_source";
  if (/^(?:light\s*bulb|bulb|lamp|filament)(?:\s+[lb]?\d+)?$/.test(label)) return "bulb";
  const passive = /^(resistor|inductor|capacitor|switch)(?:\s+[rlcs]?\d+)?$/.exec(label)?.[1];
  return passive as CircuitComponentType | undefined;
}

/** Only use the topology explicitly identified by the diagram analysis and its complete component list. */
export function bindUploadedSeriesCircuit(spec: LabSpec): UploadedCircuit | null {
  if (spec.assembly && spec.model) return bindValidatedAssembly(spec, spec.assembly);
  if (spec.template !== "generic" || spec.subject !== "physics" || !spec.model ||
      !/\bseries\s+(?:(?:rlc|rl|rc|ac|dc)\s+)?circuit\b/i.test(spec.title) ||
      /\b(?:parallel|bridge|mixed|branch(?:ed|es|ing)?)\b/i.test(`${spec.title} ${spec.concept}`)) return null;
  const named = spec.parts.map(part => ({ part, type: partType(part.name) }));
  if (named.some(({ part, type }) => !type && !/^(?:connecting wires?|wires?|current(?: flow)? (?:indicator|arrow))(?:\s+\d+)?$/i.test(part.name.trim()))) return null;
  if (!named.some(({ part }) => /wire/i.test(part.name))) return null;
  const sources = named.filter(({ type }) => type === "voltage_source");
  const loads = named.filter(({ type }) => type && type !== "voltage_source");
  if (sources.length !== 1 || !loads.length || loads.length > 10) return null;
  const source = sources[0]!.part;
  const drive = `${source.name} ${spec.title} ${spec.concept}`;
  if (/\b(?:square wave|triangular wave|sawtooth|pulse train|non[- ]sinusoidal)\b/i.test(drive)) return null;
  const ac = /\bac\b|alternating|sinusoidal/i.test(drive);
  if (!ac && !/\bdc\b|battery|direct current/i.test(drive)) return null;
  const sourcePart = createCircuitComponent(source.id, "voltage_source", ac
    ? { voltageVolts: 0, amplitudeVolts: 5, frequencyHertz: 60 }
    : { voltageVolts: 5 });
  const loadParts = loads.map(({ part, type }) => {
    // Diagram values are often absent. Use explicit teaching defaults rather than
    // interpreting an AI formula or an unlabelled numeric slider as a measurement.
    switch (type) {
      case "resistor": return createCircuitComponent(part.id, type, { resistanceOhms: 100 });
      case "bulb": return createCircuitComponent(part.id, type, { resistanceOhms: 60 });
      case "inductor": return createCircuitComponent(part.id, type, { inductanceHenries: .1 });
      case "capacitor": return createCircuitComponent(part.id, type, { capacitanceFarads: 1e-6 });
      case "switch": return createCircuitComponent(part.id, type, { closed: true });
      default: throw new Error("Unsupported series load.");
    }
  });
  const junctions = ["gnd", ...loadParts.map((_, index) => `n${index + 1}`)];
  const components = [sourcePart, ...loadParts];
  const connections = components.flatMap((part, index) => [
    { componentId: part.id, terminal: "p" as const, nodeId: junctions[index === 0 ? 1 : index]! },
    { componentId: part.id, terminal: "n" as const, nodeId: junctions[index === 0 ? 0 : (index + 1) % junctions.length]! },
  ]);
  const graph: CircuitGraph = { version: CIRCUIT_VERSION, ground: "gnd", nodes: junctions.map(id => ({ id })), components, connections };
  try {
    return solveUploadedCircuit(graph, source.id, loadParts.find(c => c.type === "inductor" || c.type === "capacitor")?.id ?? loadParts[0]!.id);
  } catch {
    return null;
  }
}

export function solveUploadedCircuit(graph: CircuitGraph, sourceId: string, probeId: string, unspecifiedInitial: readonly string[] = []): UploadedCircuit {
  const engine = new CircuitEngine(graph);
  const sources = engine.graph.components.filter(c => c.type === "voltage_source");
  if (sources.length !== 1 || sources[0]!.id !== sourceId) throw new Error("This uploaded experiment requires its single voltage source.");
  const { frequencyHertz: frequency = 0, amplitudeVolts: amplitude = 0 } = sources[0]!.parameters;
  const ac = frequency > 0, omega = 2 * Math.PI * frequency;
  const loads = graph.components.filter(c => c.id !== sourceId);
  const meters = loads.some(c => c.type === "voltmeter" || c.type === "ammeter");
  const conductive = new Set(graph.components.filter(component => component.type !== "voltmeter").map(component => component.id));
  const degree = new Map<string, number>();
  for (const { componentId, nodeId } of graph.connections) {
    if (conductive.has(componentId)) degree.set(nodeId, (degree.get(nodeId) ?? 0) + 1);
  }
  const series = [...degree.values()].every(count => count === 2);
  const open = loads.some(c => c.type === "switch" && !c.parameters.closed);
  let resistance = 0, inductance = 0, inverseCapacitance = 0;
  for (const component of loads) {
    if (component.type === "resistor" || component.type === "bulb") resistance += component.parameters.resistanceOhms;
    else if (component.type === "switch" && component.parameters.closed) resistance += component.parameters.onResistanceOhms;
    else if (component.type === "inductor") inductance += component.parameters.inductanceHenries;
    else if (component.type === "capacitor") inverseCapacitance += 1 / component.parameters.capacitanceFarads;
  }
  const timeScales = [
    resistance && inductance ? inductance / resistance : Infinity,
    resistance && inverseCapacitance ? resistance / inverseCapacitance : Infinity,
    inductance && inverseCapacitance ? Math.sqrt(inductance / inverseCapacitance) : Infinity,
  ].filter(Number.isFinite);
  const desiredDuration = ac ? 4 / frequency : timeScales.length ? 6 * Math.max(...timeScales) : .05;
  const oscillationStep = inductance && inverseCapacitance ? Math.sqrt(inductance / inverseCapacitance) / 16 : Infinity;
  // Preserve LC resolution by displaying a shorter time window when the transient
  // oscillates much faster than the source. Never increase the numerical step.
  const duration = Math.min(desiredDuration, oscillationStep * 2250);
  const normalStep = duration / 480;
  const shortestScale = Math.min(Infinity, ...timeScales);
  const maxStep = Math.min(normalStep, oscillationStep);
  let initialState = { version: "circuit-state-1" as const, graphKey: "", timeSeconds: 0, capacitorVoltagesVolts: {} as Record<string, number>, inductorCurrentsAmps: {} as Record<string, number> };
  const samples: CircuitSolution[] = [];
  const openSwitchFallback = () => {
    const src = sources[0]!;
    const vDc = src.parameters.voltageVolts ?? 0;
    const vAmp = src.parameters.amplitudeVolts ?? 0;
    const fHz = src.parameters.frequencyHertz ?? 0;
    const ph = src.parameters.phaseRadians ?? 0;
    const openSwitchId = loads.find(c => c.type === "switch" && !c.parameters.closed)?.id;
    const steps = 60;
    for (let k = 1; k <= steps; k++) {
      const t = (k / steps) * duration;
      const vs = vDc + (vAmp ? vAmp * Math.sin(2 * Math.PI * fHz * t + ph) : 0);
      samples.push({
        solverVersion: "mna-backward-euler-1",
        analysis: "transient",
        timeSeconds: t,
        nodeVoltagesVolts: Object.fromEntries(engine.graph.nodes.map(n => [n.id, 0])),
        branchVoltagesVolts: Object.fromEntries(engine.graph.components.map(c => [c.id, c.id === src.id ? vs : c.id === openSwitchId ? vs : 0])),
        branchCurrentsAmps: Object.fromEntries(engine.graph.components.map(c => [c.id, 0])),
        branchPowersWatts: Object.fromEntries(engine.graph.components.map(c => [c.id, 0])),
        storedEnergyJoules: 0,
        diagnostics: { maxKclResidualAmps: 0, maxScaledMatrixResidual: 0 },
      });
    }
  };
  try {
    initialState = engine.createReplacementState(unspecifiedInitial);
    let state = initialState;
    let step = Math.min(maxStep, shortestScale / 32);
    while (state.timeSeconds < duration) {
      if (samples.length >= 2600) throw new Error("The circuit exceeds this experiment's transient step budget.");
      const remaining = duration - state.timeSeconds;
      const result = engine.step(state, remaining <= step * (1 + 1e-10) ? remaining : step);
      state = result.state;
      samples.push(result.solution);
      step = Math.min(maxStep, step * 1.12);
    }
  } catch (err) {
    if (!open || !samples.length && err instanceof Error && !/open/i.test(err.message) && !/DISCONNECTED/i.test((err as { code?: string }).code ?? "")) {
      if (!open) throw err;
    }
    openSwitchFallback();
  }
  const symbols = (["resistor", "bulb", "inductor", "capacitor", "switch"] as const)
    .filter(type => loads.some(c => c.type === type))
    .map(type => ({ resistor: "R", bulb: "B", inductor: "L", capacitor: "C", switch: "S" })[type]).join("");
  const reactance = ac ? omega * inductance - inverseCapacitance / omega : 0;
  const impedanceOhms = ac && !open && series ? Math.hypot(resistance, reactance) : null;
  const phaseDegrees = impedanceOhms ? Math.atan2(reactance, resistance) * 180 / Math.PI : null;
  const meanAcPowerWatts = impedanceOhms ? (amplitude / impedanceOhms) ** 2 * resistance / 2 : ac && open && series ? 0 : null;
  return { graph: engine.graph, sourceId, probeId, topology: `${!series ? "Branched circuit" : meters ? "Circuit with ideal meters" : `Series ${symbols}`} · ${ac ? "AC" : "DC"}`,
    samples, impedanceOhms, phaseDegrees, meanAcPowerWatts, initialState, unspecifiedInitial };
}

export function replaceUploadedComponent(
  current: UploadedCircuit, original: UploadedCircuit, target: string, type: CircuitComponentType,
  parameters: Partial<CircuitParameters[CircuitComponentType]>,
): UploadedCircuit {
  const originalPart = original.graph.components.find(c => c.id === target && c.type === type);
  const previous = current.graph.components.find(c => c.id === target && c.type === type);
  const graph = replaceCircuitComponent(current.graph, target, type, { ...originalPart?.parameters, ...previous?.parameters, ...parameters });
  const unspecified = current.unspecifiedInitial.filter(id => id !== target);
  const initialField = type === "capacitor" ? "initialVoltageVolts" : type === "inductor" ? "initialCurrentAmps" : null;
  if (initialField && !Object.hasOwn(parameters, initialField) &&
      (!previous && !originalPart || current.unspecifiedInitial.includes(target))) unspecified.push(target);
  const componentAssets = { ...current.componentAssets };
  delete componentAssets[target];
  return { ...solveUploadedCircuit(graph, current.sourceId, target === current.sourceId ? current.probeId : target, unspecified), componentAssets };
}

export function circuitPartName(component: CircuitComponent) {
  if (component.type === "voltage_source") return component.parameters.amplitudeVolts ? "AC voltage source" : "DC voltage source";
  return COMPONENT_NAMES[component.type];
}

export function uploadedPartName(circuit: UploadedCircuit, component: CircuitComponent) {
  return circuit.componentAssets?.[component.id] ? "Wirewound rheostat" : circuitPartName(component);
}
