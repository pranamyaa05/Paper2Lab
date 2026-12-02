/** Rendering-independent two-terminal circuit graph. All numerical values are SI. */
export const CIRCUIT_VERSION = "circuit-1" as const;
export const TERMINALS = Object.freeze(["p", "n"] as const);
export type CircuitTerminal = (typeof TERMINALS)[number];

export interface CircuitParameters {
  resistor: { resistanceOhms: number };
  bulb: { resistanceOhms: number };
  capacitor: { capacitanceFarads: number; initialVoltageVolts: number };
  inductor: { inductanceHenries: number; initialCurrentAmps: number };
  voltage_source: { voltageVolts: number; amplitudeVolts?: number; frequencyHertz?: number; phaseRadians?: number };
  switch: { closed: boolean; onResistanceOhms: number };
  ammeter: Record<string, never>;
  voltmeter: Record<string, never>;
}
export type CircuitComponentType = keyof CircuitParameters;
export type ReplaceableComponentType = Exclude<CircuitComponentType, "ammeter" | "voltmeter">;
export function isReplaceableComponent(type: CircuitComponentType): type is ReplaceableComponentType {
  return type !== "ammeter" && type !== "voltmeter";
}
export type CircuitComponent = {
  [T in CircuitComponentType]: {
    id: string;
    type: T;
    terminals: readonly ["p", "n"];
    parameters: CircuitParameters[T];
  };
}[CircuitComponentType];
export interface CircuitConnection {
  componentId: string;
  terminal: CircuitTerminal;
  nodeId: string;
}
export interface CircuitGraph {
  version: typeof CIRCUIT_VERSION;
  ground: string;
  nodes: readonly { id: string }[];
  components: readonly CircuitComponent[];
  connections: readonly CircuitConnection[];
}
export type CircuitErrorCode = "INVALID_GRAPH" | "UNSUPPORTED_COMPONENT" | "INVALID_PARAMETER"
  | "INVALID_CONNECTION" | "DISCONNECTED_NODE" | "SINGULAR_SYSTEM"
  | "INCOMPATIBLE_CONFIGURATION" | "NUMERICAL_FAILURE" | "INVALID_STATE" | "CIRCUIT_LIMIT";
export class CircuitError extends Error {
  constructor(public readonly code: CircuitErrorCode, message: string, public readonly details: Readonly<Record<string, unknown>> = {}) {
    super(message); this.name = "CircuitError";
  }
}

type NumericRule = { unit: "ohm" | "F" | "H" | "V" | "A" | "Hz" | "rad"; min: number; max: number; default: number };
type BooleanRule = { unit: "boolean"; default: boolean };
/** Parameter metadata is also reusable by future editors; no geometry or AI dependencies. */
export const CIRCUIT_COMPONENTS = {
  resistor: { resistanceOhms: { unit: "ohm", min: 1e-9, max: 1e12, default: 1000 } },
  bulb: { resistanceOhms: { unit: "ohm", min: 1e-9, max: 1e12, default: 60 } },
  capacitor: {
    capacitanceFarads: { unit: "F", min: 1e-15, max: 1e3, default: 1e-6 },
    initialVoltageVolts: { unit: "V", min: -1e9, max: 1e9, default: 0 },
  },
  inductor: {
    inductanceHenries: { unit: "H", min: 1e-12, max: 1e6, default: 1e-3 },
    initialCurrentAmps: { unit: "A", min: -1e9, max: 1e9, default: 0 },
  },
  voltage_source: {
    voltageVolts: { unit: "V", min: -1e9, max: 1e9, default: 5 },
    amplitudeVolts: { unit: "V", min: 0, max: 1e6, default: 0 },
    frequencyHertz: { unit: "Hz", min: 0, max: 1e6, default: 0 },
    phaseRadians: { unit: "rad", min: -2 * Math.PI, max: 2 * Math.PI, default: 0 },
  },
  switch: {
    closed: { unit: "boolean", default: false },
    onResistanceOhms: { unit: "ohm", min: 1e-9, max: 1e12, default: .01 },
  },
  ammeter: {},
  voltmeter: {},
} as const satisfies Record<CircuitComponentType, Record<string, NumericRule | BooleanRule>>;
for (const rules of Object.values(CIRCUIT_COMPONENTS)) {
  for (const rule of Object.values(rules)) Object.freeze(rule);
  Object.freeze(rules);
}
Object.freeze(CIRCUIT_COMPONENTS);
export const CIRCUIT_LIMITS = Object.freeze({ nodes: 64, components: 128, unknowns: 128, samples: 10000, simulationWork: 100_000_000 } as const);

function object(value: unknown, name: string): Record<string, unknown> {
  if (!value || typeof value !== "object" || Array.isArray(value)) throw new CircuitError("INVALID_GRAPH", `${name} must be an object.`);
  return value as Record<string, unknown>;
}
function keys(value: Record<string, unknown>, allowed: readonly string[], name: string) {
  if (Object.keys(value).some(k => !allowed.includes(k))) throw new CircuitError("INVALID_GRAPH", `${name} contains unsupported fields.`);
}
function id(value: unknown): string {
  if (typeof value !== "string" || !/^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/.test(value)) throw new CircuitError("INVALID_GRAPH", "IDs must be 1–64 letters, digits, underscores or hyphens, starting with a letter or digit.");
  return value;
}
function component(value: unknown): CircuitComponent {
  const c = object(value, "Component"); keys(c, ["id", "type", "terminals", "parameters"], "Component");
  const componentId = id(c.id);
  if (typeof c.type !== "string" || !Object.hasOwn(CIRCUIT_COMPONENTS, c.type)) throw new CircuitError("UNSUPPORTED_COMPONENT", "Unsupported circuit component type.", { componentId });
  if (!Array.isArray(c.terminals) || c.terminals.length !== 2 || c.terminals[0] !== "p" || c.terminals[1] !== "n") throw new CircuitError("INVALID_CONNECTION", "Each component must declare the ordered terminals p and n.", { componentId });
  const rules: Record<string, NumericRule | BooleanRule> = CIRCUIT_COMPONENTS[c.type as CircuitComponentType];
  const supplied = object(c.parameters, "Parameters");
  const parameters = c.type === "voltage_source"
    ? { amplitudeVolts: 0, frequencyHertz: 0, phaseRadians: 0, ...supplied }
    : supplied;
  if (Object.keys(parameters).length !== Object.keys(rules).length || Object.keys(parameters).some(k => !Object.hasOwn(rules, k))) throw new CircuitError("INVALID_PARAMETER", "Supply exactly the supported SI parameters for this component type.", { componentId });
  for (const [key, rule] of Object.entries(rules)) {
    const value = parameters[key];
    const valid = rule.unit === "boolean" ? typeof value === "boolean" : typeof value === "number" && Number.isFinite(value) && value >= rule.min && value <= rule.max;
    if (!valid) throw new CircuitError("INVALID_PARAMETER", `Invalid ${key}; expected ${rule.unit === "boolean" ? "a boolean" : `${rule.min} to ${rule.max} ${rule.unit}`}.`, { componentId, parameter: key });
  }
  if (c.type === "voltage_source" && Number(parameters.amplitudeVolts) > 0 && Number(parameters.frequencyHertz) <= 0) {
    throw new CircuitError("INVALID_PARAMETER", "A sinusoidal voltage source needs a positive frequency.", { componentId });
  }
  return Object.freeze({ id: componentId, type: c.type, terminals: TERMINALS, parameters: Object.freeze({ ...parameters }) }) as CircuitComponent;
}

export function createCircuitComponent<T extends CircuitComponentType>(componentId: string, type: T, parameters: Partial<CircuitParameters[T]> = {}): Extract<CircuitComponent, { type: T }> {
  if (!Object.hasOwn(CIRCUIT_COMPONENTS, type)) throw new CircuitError("UNSUPPORTED_COMPONENT", "Unsupported circuit component type.");
  const defaults = Object.fromEntries(Object.entries(CIRCUIT_COMPONENTS[type]).map(([key, rule]) => [key, rule.default]));
  return component({ id: componentId, type, terminals: TERMINALS, parameters: { ...defaults, ...parameters } }) as Extract<CircuitComponent, { type: T }>;
}

/** Parse untrusted graph data and return an immutable snapshot. Never silently repair a graph. */
export function validateCircuitGraph(value: unknown): CircuitGraph {
  const graph = object(value, "Circuit"); keys(graph, ["version", "ground", "nodes", "components", "connections"], "Circuit");
  if (graph.version !== CIRCUIT_VERSION) throw new CircuitError("INVALID_GRAPH", "Unsupported circuit graph version.");
  if (!Array.isArray(graph.nodes) || graph.nodes.length < 1 || graph.nodes.length > CIRCUIT_LIMITS.nodes || !Array.isArray(graph.components) || graph.components.length < 1 || graph.components.length > CIRCUIT_LIMITS.components || !Array.isArray(graph.connections) || graph.connections.length > 2 * CIRCUIT_LIMITS.components) throw new CircuitError("CIRCUIT_LIMIT", "Circuit must have 1–64 nodes and 1–128 components, with two connections per component.");
  const nodes = graph.nodes.map(v => { const n = object(v, "Node"); keys(n, ["id"], "Node"); return Object.freeze({ id: id(n.id) }); });
  const nodeIds = new Set(nodes.map(n => n.id)), ground = id(graph.ground);
  if (nodeIds.size !== nodes.length || !nodeIds.has(ground)) throw new CircuitError("INVALID_GRAPH", "Node IDs must be unique and include the ground reference.");
  const components = graph.components.map(component), componentIds = new Set(components.map(c => c.id));
  if (componentIds.size !== components.length) throw new CircuitError("INVALID_GRAPH", "Component IDs must be unique.");
  const connected = new Set<string>();
  const connections = graph.connections.map(value => {
    const c = object(value, "Connection"); keys(c, ["componentId", "terminal", "nodeId"], "Connection");
    const componentId = id(c.componentId), nodeId = id(c.nodeId);
    if (!componentIds.has(componentId) || !nodeIds.has(nodeId) || (c.terminal !== "p" && c.terminal !== "n")) throw new CircuitError("INVALID_CONNECTION", "Connection refers to an unknown component, node or terminal.");
    const key = `${componentId}:${c.terminal}`;
    if (connected.has(key)) throw new CircuitError("INVALID_CONNECTION", "A terminal must connect to exactly one junction.", { componentId, terminal: c.terminal });
    connected.add(key); return Object.freeze({ componentId, terminal: c.terminal, nodeId });
  });
  for (const c of components) {
    const p = connections.find(v => v.componentId === c.id && v.terminal === "p"), n = connections.find(v => v.componentId === c.id && v.terminal === "n");
    if (!p || !n || p.nodeId === n.nodeId) throw new CircuitError("INVALID_CONNECTION", "Both terminals must connect to distinct declared junctions.", { componentId: c.id });
  }
  return Object.freeze({ version: CIRCUIT_VERSION, ground, nodes: Object.freeze(nodes), components: Object.freeze(components), connections: Object.freeze(connections) });
}

/** Pure model edit: preserve the component ID, terminal names and all wiring. */
export function replaceCircuitComponent<T extends CircuitComponentType>(graph: CircuitGraph, componentId: string, type: T, parameters: Partial<CircuitParameters[T]> = {}): CircuitGraph {
  const valid = validateCircuitGraph(graph);
  if (!valid.components.some(c => c.id === componentId)) throw new CircuitError("INVALID_GRAPH", "Cannot replace an unknown component.", { componentId });
  return validateCircuitGraph({ ...valid, components: valid.components.map(c => c.id === componentId ? createCircuitComponent(componentId, type, parameters) : c) });
}
