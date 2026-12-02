/** Linear modified nodal analysis (MNA), with backward-Euler C/L companions.
 * Positive branch voltage and current run from p to n (passive sign convention).
 * C: i[k] = C/h (v[k] - v[k-1]); L: v[k] = L/h (i[k] - i[k-1]).
 * DC: capacitors open, inductors short. Closed switches have a finite specified
 * on-resistance; open switches carry exactly zero current, without artificial leakage.
 * Ideal ammeters impose zero branch voltage. Ideal voltmeters draw no current.
 * First-order integration is stable but dissipative; resolve the shortest circuit
 * time constant and check convergence by reducing h. No adaptive error control.
 * Source conventions and integration background: https://ngspice.sourceforge.io/docs.html
 * No Three.js, React, browser globals, Gemini or backend dependency.
 */
import {
  CIRCUIT_LIMITS, CircuitError, replaceCircuitComponent, validateCircuitGraph,
  type CircuitGraph, type CircuitComponent, type CircuitComponentType, type CircuitParameters,
} from "./circuitGraph";

export const CIRCUIT_SOLVER_VERSION = "mna-backward-euler-1";
export interface CircuitState {
  version: "circuit-state-1";
  graphKey: string;
  timeSeconds: number;
  capacitorVoltagesVolts: Readonly<Record<string, number>>;
  inductorCurrentsAmps: Readonly<Record<string, number>>;
}
export interface CircuitSolution {
  solverVersion: typeof CIRCUIT_SOLVER_VERSION;
  analysis: "dc" | "transient";
  timeSeconds: number;
  nodeVoltagesVolts: Record<string, number>;
  branchVoltagesVolts: Record<string, number>;
  branchCurrentsAmps: Record<string, number>;
  branchPowersWatts: Record<string, number>;
  storedEnergyJoules: number;
  diagnostics: { maxKclResidualAmps: number; maxScaledMatrixResidual: number };
}
interface Element { component: CircuitComponent; p: string; n: string }
interface Compiled { graph: CircuitGraph; elements: Element[]; nodeIndex: Map<string, number>; graphKey: string }
interface System { a: number[][]; b: number[]; branches: Map<string, number> }
type Analysis = "dc" | "transient" | "initial";

function compile(graph: CircuitGraph): Compiled {
  const valid = validateCircuitGraph(graph);
  const terminals = new Map(valid.connections.map(c => [`${c.componentId}:${c.terminal}`, c.nodeId]));
  const elements = valid.components.map(component => ({ component, p: terminals.get(`${component.id}:p`)!, n: terminals.get(`${component.id}:n`)! }));
  const nodeIndex = new Map(valid.nodes.filter(n => n.id !== valid.ground).map((n, i) => [n.id, i]));
  const compiled = { graph: valid, elements, nodeIndex, graphKey: JSON.stringify(valid) };
  checkConnected(compiled, "transient"); return compiled;
}

/** Analysis-specific floating islands, including islands created by an open switch. */
function checkConnected(c: Compiled, analysis: Analysis) {
  const adjacent = new Map(c.graph.nodes.map(n => [n.id, [] as string[]]));
  for (const e of c.elements) {
    if (e.component.type === "voltmeter" || e.component.type === "switch" && !e.component.parameters.closed ||
        analysis === "dc" && e.component.type === "capacitor") continue;
    adjacent.get(e.p)!.push(e.n); adjacent.get(e.n)!.push(e.p);
  }
  const visited = new Set([c.graph.ground]), queue = [c.graph.ground];
  for (let i = 0; i < queue.length; i++) for (const node of adjacent.get(queue[i]!)!) if (!visited.has(node)) { visited.add(node); queue.push(node); }
  const floating = c.graph.nodes.filter(n => !visited.has(n.id)).map(n => n.id);
  if (floating.length) throw new CircuitError("DISCONNECTED_NODE", `Floating or disconnected nodes in ${analysis} analysis. Connect a physical reference path; no artificial ground leakage was added.`, { nodeIds: floating, analysis });
}

function assemble(c: Compiled, analysis: Analysis, state?: CircuitState, dt = 1, freeInitial?: ReadonlySet<string>): System {
  const branches = new Map<string, number>();
  for (const { component: e } of c.elements) if (e.type === "voltage_source" || e.type === "ammeter" ||
      (analysis === "initial" ? e.type === "capacitor" && !freeInitial?.has(e.id) ||
        e.type === "inductor" && freeInitial?.has(e.id) : e.type === "inductor")) branches.set(e.id, c.nodeIndex.size + branches.size);
  const size = c.nodeIndex.size + branches.size;
  if (size > CIRCUIT_LIMITS.unknowns) throw new CircuitError("CIRCUIT_LIMIT", "MNA exceeds 128 unknowns.");
  const a = Array.from({ length: size }, () => Array<number>(size).fill(0)), b = Array<number>(size).fill(0);
  const add = (i: number | undefined, j: number | undefined, value: number) => { if (i !== undefined && j !== undefined) a[i]![j] = a[i]![j]! + value; };
  const rhs = (i: number | undefined, value: number) => { if (i !== undefined) b[i] = b[i]! + value; };
  for (const { component: e, p, n } of c.elements) {
    const pi = c.nodeIndex.get(p), ni = c.nodeIndex.get(n), branch = branches.get(e.id);
    const conductance = (g: number) => { add(pi, pi, g); add(ni, ni, g); add(pi, ni, -g); add(ni, pi, -g); };
    const current = (i: number) => { rhs(pi, -i); rhs(ni, i); };
    const voltage = (v: number, resistance = 0) => { add(pi, branch, 1); add(ni, branch, -1); add(branch, pi, 1); add(branch, ni, -1); add(branch, branch, -resistance); rhs(branch, v); };
    switch (e.type) {
      case "resistor":
      case "bulb": conductance(1 / e.parameters.resistanceOhms); break;
      case "ammeter": voltage(0); break;
      case "voltmeter": break;
      case "switch": if (e.parameters.closed) conductance(1 / e.parameters.onResistanceOhms); break;
      case "voltage_source": {
        const time = state ? state.timeSeconds + (analysis === "transient" ? dt : 0) : 0;
        const { voltageVolts, amplitudeVolts = 0, frequencyHertz = 0, phaseRadians = 0 } = e.parameters;
        // The DC operating point describes the source's DC bias. A transient
        // stamps its instantaneous voltage using the same MNA branch equation.
        const ac = analysis !== "dc" && amplitudeVolts !== 0
          ? amplitudeVolts * Math.sin(2 * Math.PI * frequencyHertz * time + phaseRadians)
          : 0;
        voltage(voltageVolts + ac);
        break;
      }
      case "capacitor":
        if (analysis === "initial" && !freeInitial?.has(e.id)) voltage(state!.capacitorVoltagesVolts[e.id]!);
        else if (analysis === "transient") { const g = e.parameters.capacitanceFarads / dt; conductance(g); current(-g * state!.capacitorVoltagesVolts[e.id]!); }
        break;
      case "inductor":
        if (analysis === "initial" && !freeInitial?.has(e.id)) current(state!.inductorCurrentsAmps[e.id]!);
        else if (analysis === "initial") voltage(0);
        else if (analysis === "dc") voltage(0);
        else { const r = e.parameters.inductanceHenries / dt; voltage(-r * state!.inductorCurrentsAmps[e.id]!, r); }
        break;
    }
  }
  return { a, b, branches };
}

/** Equilibrated, pivoted dense elimination; no inverse, gmin or silent least-squares. */
function linear(system: System, consistencyOnly = false): { x: number[]; residual: number } {
  const { a: original, b: rhs } = system, size = rhs.length;
  const rowScale = original.map(row => Math.max(...row.map(Math.abs)) || 1);
  const a = original.map((row, i) => row.map(v => v / rowScale[i]!)), b = rhs.map((v, i) => v / rowScale[i]!);
  const columnScale = Array.from({ length: size }, (_, j) => Math.max(...a.map(row => Math.abs(row[j]!))) || 1);
  for (const row of a) for (let j = 0; j < size; j++) row[j] = row[j]! / columnScale[j]!;
  if (![...a.flat(), ...b].every(Number.isFinite)) throw new CircuitError("NUMERICAL_FAILURE", "Non-finite MNA coefficients; reduce the value or timestep range.");
  const initialRhsScale = Math.max(1, ...b.map(Math.abs)), pivots: number[] = []; let rank = 0;
  for (let j = 0; j < size && rank < size; j++) {
    let pivot = rank;
    for (let i = rank + 1; i < size; i++) if (Math.abs(a[i]![j]!) > Math.abs(a[pivot]![j]!)) pivot = i;
    if (Math.abs(a[pivot]![j]!) < 1e-12) continue;
    [a[rank], a[pivot]] = [a[pivot]!, a[rank]!]; [b[rank], b[pivot]] = [b[pivot]!, b[rank]!];
    for (let i = rank + 1; i < size; i++) {
      const ratio = a[i]![j]! / a[rank]![j]!; a[i]![j] = 0;
      for (let k = j + 1; k < size; k++) a[i]![k] = a[i]![k]! - ratio * a[rank]![k]!;
      b[i] = b[i]! - ratio * b[rank]!;
    }
    pivots.push(j); rank++;
  }
  if (consistencyOnly) {
    if (b.slice(rank).some(v => Math.abs(v) > 1e-10 * initialRhsScale)) throw new CircuitError("INCOMPATIBLE_CONFIGURATION", "Initial capacitor voltages or inductor currents conflict with source constraints or Kirchhoff's laws. An impulsive state change is not supported.");
    return { x: [], residual: 0 };
  }
  if (rank !== size) throw new CircuitError("SINGULAR_SYSTEM", "Circuit MNA is singular or too ill-conditioned. Check floating nodes, redundant/conflicting ideal voltage sources, ideal inductor loops and parameter scales.", { rank, unknowns: size });
  const y = Array<number>(size).fill(0);
  for (let i = size - 1; i >= 0; i--) {
    const j = pivots[i]!; let value = b[i]!;
    for (let k = j + 1; k < size; k++) value -= a[i]![k]! * y[k]!;
    y[j] = value / a[i]![j]!;
  }
  const x = y.map((value, j) => value / columnScale[j]!); let residual = 0;
  for (let i = 0; i < size; i++) {
    const row = original[i]!, terms = row.map((value, j) => value * x[j]!);
    const difference = Math.abs(terms.reduce((s, v) => s + v, 0) - rhs[i]!);
    residual = Math.max(residual, difference / Math.max(1e-30, Math.abs(rhs[i]!) + terms.reduce((s, v) => s + Math.abs(v), 0)));
  }
  if (!x.every(Number.isFinite) || !Number.isFinite(residual) || residual > 1e-8) throw new CircuitError("NUMERICAL_FAILURE", "The MNA solution failed its scaled residual check. Try less extreme values or a better-resolved timestep.");
  return { x, residual };
}

function stateFor(c: Compiled, timeSeconds = 0, prior?: CircuitState, old?: Compiled, dc?: CircuitSolution): CircuitState {
  const oldTypes = new Map(old?.elements.map(e => [e.component.id, e.component.type]));
  const capacitors: [string, number][] = [], inductors: [string, number][] = [];
  for (const { component: e } of c.elements) {
    if (e.type === "capacitor") capacitors.push([e.id, dc ? dc.branchVoltagesVolts[e.id]! : prior && oldTypes.get(e.id) === e.type ? prior.capacitorVoltagesVolts[e.id]! : e.parameters.initialVoltageVolts]);
    if (e.type === "inductor") inductors.push([e.id, dc ? dc.branchCurrentsAmps[e.id]! : prior && oldTypes.get(e.id) === e.type ? prior.inductorCurrentsAmps[e.id]! : e.parameters.initialCurrentAmps]);
  }
  return Object.freeze({ version: "circuit-state-1", graphKey: c.graphKey, timeSeconds, capacitorVoltagesVolts: Object.freeze(Object.fromEntries(capacitors)), inductorCurrentsAmps: Object.freeze(Object.fromEntries(inductors)) });
}
function checkState(c: Compiled, state: CircuitState) {
  if (!state || state.version !== "circuit-state-1" || state.graphKey !== c.graphKey || !Number.isFinite(state.timeSeconds) || state.timeSeconds < 0) throw new CircuitError("INVALID_STATE", "Transient state must belong to this exact graph and have a finite nonnegative time.");
  for (const [type, values] of [["capacitor", state.capacitorVoltagesVolts], ["inductor", state.inductorCurrentsAmps]] as const) {
    const ids = c.elements.filter(e => e.component.type === type).map(e => e.component.id);
    if (!values || Object.keys(values).length !== ids.length || ids.some(id => !Object.hasOwn(values, id) || !Number.isFinite(values[id]))) throw new CircuitError("INVALID_STATE", "Transient memory must contain exactly the finite capacitor voltages and inductor currents for this graph.");
  }
}
function initialCompatible(c: Compiled, state: CircuitState) { checkState(c, state); linear(assemble(c, "initial", state), true); }

function solve(c: Compiled, analysis: "dc" | "transient", state?: CircuitState, dt = 1): CircuitSolution {
  checkConnected(c, analysis); const system = assemble(c, analysis, state, dt), { x, residual } = linear(system);
  const nodeVoltagesVolts = Object.fromEntries(c.graph.nodes.map(n => [n.id, n.id === c.graph.ground ? 0 : x[c.nodeIndex.get(n.id)!]!]));
  const voltages: [string, number][] = [], currents: [string, number][] = [], powers: [string, number][] = [];
  const kcl = new Map(c.graph.nodes.map(n => [n.id, 0])), currentScale = new Map(kcl); let energy = 0;
  for (const { component: e, p, n } of c.elements) {
    const v = nodeVoltagesVolts[p]! - nodeVoltagesVolts[n]!; let i = 0;
    switch (e.type) {
      case "resistor":
      case "bulb": i = v / e.parameters.resistanceOhms; break;
      case "switch": i = e.parameters.closed ? v / e.parameters.onResistanceOhms : 0; break;
      case "voltage_source": i = x[system.branches.get(e.id)!]!; break;
      case "ammeter": i = x[system.branches.get(e.id)!]!; break;
      case "voltmeter": break;
      case "capacitor": i = analysis === "dc" ? 0 : e.parameters.capacitanceFarads / dt * (v - state!.capacitorVoltagesVolts[e.id]!); energy += .5 * e.parameters.capacitanceFarads * v * v; break;
      case "inductor": i = x[system.branches.get(e.id)!]!; energy += .5 * e.parameters.inductanceHenries * i * i; break;
    }
    voltages.push([e.id, v]); currents.push([e.id, i]); powers.push([e.id, v * i]);
    kcl.set(p, kcl.get(p)! + i); kcl.set(n, kcl.get(n)! - i);
    currentScale.set(p, currentScale.get(p)! + Math.abs(i)); currentScale.set(n, currentScale.get(n)! + Math.abs(i));
  }
  if ([...voltages, ...currents, ...powers].some(([, value]) => !Number.isFinite(value)) || !Number.isFinite(energy) || [...kcl].some(([id, value]) => Math.abs(value) > 1e-9 + 1e-8 * currentScale.get(id)!)) throw new CircuitError("NUMERICAL_FAILURE", "Computed branch results failed finite-value or Kirchhoff current checks. Adjust extreme values or timestep.");
  return { solverVersion: CIRCUIT_SOLVER_VERSION, analysis, timeSeconds: analysis === "dc" ? 0 : state!.timeSeconds + dt, nodeVoltagesVolts, branchVoltagesVolts: Object.fromEntries(voltages), branchCurrentsAmps: Object.fromEntries(currents), branchPowersWatts: Object.fromEntries(powers), storedEnergyJoules: energy, diagnostics: { maxKclResidualAmps: Math.max(...[...kcl.values()].map(Math.abs)), maxScaledMatrixResidual: residual } };
}

function timeStep(dt: number, time = 0) {
  if (!Number.isFinite(dt) || dt <= 0 || !Number.isFinite(time + dt) || time + dt <= time) throw new CircuitError("INVALID_PARAMETER", "Time increment must be finite, positive and representable at the current time.");
}

export class CircuitEngine {
  private compiled: Compiled;
  constructor(graph: CircuitGraph) { this.compiled = compile(graph); }
  get graph(): CircuitGraph { return this.compiled.graph; }
  solveDC(): CircuitSolution { return solve(this.compiled, "dc"); }

  /** Specified ICs default to zero; operating-point initialization is an explicit alternative. */
  createState(initialization: "specified" | "operating-point" = "specified"): CircuitState {
    if (initialization !== "specified" && initialization !== "operating-point") throw new CircuitError("INVALID_PARAMETER", "Unknown transient initialization mode.");
    const state = stateFor(this.compiled, 0, undefined, undefined, initialization === "operating-point" ? this.solveDC() : undefined);
    initialCompatible(this.compiled, state); return state;
  }

  /** Start a replacement experiment at t=0. Preserve explicit initial values.
   * If an unspecified default conflicts, solve the instantaneous circuit with
   * the new capacitors open and inductors shorted to find compatible values. */
  createReplacementState(unspecified: readonly string[]): CircuitState {
    try {
      return this.createState();
    } catch (error) {
      if (!(error instanceof CircuitError) || error.code !== "INCOMPATIBLE_CONFIGURATION" || !unspecified.length) throw error;
    }
    const graph = this.compiled;
    const defaults = stateFor(graph);
    const free = new Set(unspecified);
    const system = assemble(graph, "initial", defaults, 1, free);
    const { x } = linear(system);
    const voltages = { ...defaults.capacitorVoltagesVolts };
    const currents = { ...defaults.inductorCurrentsAmps };
    const voltage = (node: string) => node === graph.graph.ground ? 0 : x[graph.nodeIndex.get(node)!]!;
    for (const { component, p, n } of graph.elements) {
      if (!free.has(component.id)) continue;
      if (component.type === "capacitor") voltages[component.id] = voltage(p) - voltage(n);
      if (component.type === "inductor") currents[component.id] = x[system.branches.get(component.id)!]!;
    }
    const state = Object.freeze({ ...defaults, capacitorVoltagesVolts: Object.freeze(voltages), inductorCurrentsAmps: Object.freeze(currents) });
    initialCompatible(graph, state);
    return state;
  }
  step(state: CircuitState, timeStepSeconds: number): { state: CircuitState; solution: CircuitSolution } {
    initialCompatible(this.compiled, state); timeStep(timeStepSeconds, state.timeSeconds);
    const solution = solve(this.compiled, "transient", state, timeStepSeconds);
    return { solution, state: stateFor(this.compiled, solution.timeSeconds, undefined, undefined, solution) };
  }

  /** Atomic dynamic edit in the same engine; preserve only unchanged C/L memory.
   * A new C/L starts from its own explicit initial condition, never a guessed R state.
   * Edits are model changes, not a simulation of physical hot-swapping: removed
   * stored energy is not transferred to other parts. Same-type C/L edits preserve
   * voltage/current; a new initial condition requires an explicit createState().
   * Determinacy is preflighted at 1 ms; each real step checks its own conditioning.
   * A failed edit leaves both the graph and the caller's old state untouched.
   */
  replaceComponent<T extends CircuitComponentType>(componentId: string, type: T, parameters: Partial<CircuitParameters[T]> = {}, state?: CircuitState): CircuitState | undefined {
    if (state) checkState(this.compiled, state);
    const next = compile(replaceCircuitComponent(this.graph, componentId, type, parameters));
    const migrated = stateFor(next, state?.timeSeconds ?? 0, state, this.compiled);
    initialCompatible(next, migrated);
    // Ensure the edited transient system is determinate before installing it.
    solve(next, "transient", migrated, 1e-3);
    this.compiled = next; return state ? migrated : undefined;
  }
}

export function solveCircuitDC(graph: CircuitGraph): CircuitSolution { return new CircuitEngine(graph).solveDC(); }
/** Samples are accepted step endpoints (dt, 2dt, ...); no fictitious time-zero solve. */
export function simulateCircuit(graph: CircuitGraph, options: { durationSeconds: number; timeStepSeconds: number; initialization?: "specified" | "operating-point" }): { samples: CircuitSolution[]; finalState: CircuitState } {
  timeStep(options.durationSeconds); timeStep(options.timeStepSeconds);
  const ratio = options.durationSeconds / options.timeStepSeconds, nearest = Math.round(ratio);
  // Decimal SI timesteps can make an integral ratio round just above N.
  const steps = Math.abs(ratio - nearest) <= 8 * Number.EPSILON * Math.max(1, ratio) ? Math.max(1, nearest) : Math.ceil(ratio);
  if (!Number.isFinite(steps) || steps > CIRCUIT_LIMITS.samples) throw new CircuitError("CIRCUIT_LIMIT", "A simulation is limited to 10,000 accepted steps. Increase the timestep or shorten its duration.");
  const engine = new CircuitEngine(graph), count = (type: CircuitComponentType) => engine.graph.components.filter(c => c.type === type).length;
  const unknowns = engine.graph.nodes.length - 1 + count("voltage_source") + count("ammeter") + Math.max(count("inductor"), count("capacitor"));
  if (2 * steps * unknowns ** 3 > CIRCUIT_LIMITS.simulationWork) throw new CircuitError("CIRCUIT_LIMIT", "This dense simulation exceeds its work budget. Reduce the circuit or number of samples.");
  let state = engine.createState(options.initialization); const samples: CircuitSolution[] = [];
  for (let index = 1; index <= steps; index++) {
    const target = index === steps ? options.durationSeconds : Math.min(options.durationSeconds, index * options.timeStepSeconds), result = engine.step(state, target - state.timeSeconds);
    state = result.state; samples.push(result.solution);
  }
  return { samples, finalState: state };
}
