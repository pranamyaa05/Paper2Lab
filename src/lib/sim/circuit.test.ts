import { describe, expect, it } from "vitest";
import { CircuitEngine, simulateCircuit, solveCircuitDC } from "./circuit";
import { replaceUploadedComponent, solveUploadedCircuit } from "./uploadedCircuit";
import { editCircuitParameter } from "./circuitControls";
import {
  CIRCUIT_VERSION, CircuitError, createCircuitComponent as part, replaceCircuitComponent, validateCircuitGraph,
  type CircuitComponent, type CircuitGraph, type CircuitErrorCode,
} from "./circuitGraph";

function graph(...entries: [CircuitComponent, string, string][]): CircuitGraph {
  return { version: CIRCUIT_VERSION, ground: "gnd", nodes: [...new Set(["gnd", ...entries.flatMap(([, p, n]) => [p, n])])].map(id => ({ id })), components: entries.map(([c]) => c), connections: entries.flatMap(([c, p, n]) => [{ componentId: c.id, terminal: "p" as const, nodeId: p }, { componentId: c.id, terminal: "n" as const, nodeId: n }]) };
}
const resistor = (id: string, resistanceOhms: number) => part(id, "resistor", { resistanceOhms });
const source = (id: string, voltageVolts: number) => part(id, "voltage_source", { voltageVolts });
function errorCode(fn: () => unknown, code: CircuitErrorCode) {
  try { fn(); throw new Error("Expected a CircuitError"); } catch (error) { expect(error).toBeInstanceOf(CircuitError); expect((error as CircuitError).code).toBe(code); }
}

describe("uploaded component replacement initialization", () => {
  it("preserves wiring through R to L to C to R and starts a capacitor tied to a battery at the source voltage", () => {
    const circuit = graph([source("V1", 9), "a", "gnd"], [resistor("load", 100), "a", "gnd"]);
    const original = solveUploadedCircuit(circuit, "V1", "load");
    const inductor = replaceUploadedComponent(original, original, "load", "inductor", {});
    const capacitor = replaceUploadedComponent(inductor, original, "load", "capacitor", {});
    expect(capacitor.graph.connections).toEqual(circuit.connections);
    expect(capacitor.initialState.timeSeconds).toBe(0);
    expect(capacitor.initialState.inductorCurrentsAmps).toEqual({});
    expect(capacitor.initialState.capacitorVoltagesVolts.load).toBe(9);
    expect(capacitor.samples[0]!.branchCurrentsAmps.load).toBeCloseTo(0);
    const changed = editCircuitParameter(capacitor, "V1:voltageVolts", 6).circuit;
    expect(changed.initialState.capacitorVoltagesVolts.load).toBe(6);
    const restored = replaceUploadedComponent(changed, original, "load", "resistor", {});
    expect(restored.initialState.capacitorVoltagesVolts).toEqual({});
    expect(restored.samples[0]!.branchCurrentsAmps.load).toBeCloseTo(.06);
    expect(replaceUploadedComponent(restored, original, "load", "capacitor", {}).initialState.capacitorVoltagesVolts.load).toBe(6);
    errorCode(() => replaceUploadedComponent(inductor, original, "load", "capacitor", { initialVoltageVolts: 0 }), "INCOMPATIBLE_CONFIGURATION");
    expect(inductor.graph.components[1]!.type).toBe("inductor");
  });

  it("keeps a default series RC capacitor uncharged and uses the instantaneous source for a forced AC voltage", () => {
    const ac = part("V", "voltage_source", { voltageVolts: 2, amplitudeVolts: 4, frequencyHertz: 60, phaseRadians: Math.PI / 2 });
    const series = graph([ac, "a", "gnd"], [resistor("R", 100), "a", "b"], [resistor("load", 100), "b", "gnd"]);
    const first = solveUploadedCircuit(series, "V", "load");
    expect(replaceUploadedComponent(first, first, "load", "capacitor", {}).initialState.capacitorVoltagesVolts.load).toBe(0);
    const parallel = graph([ac, "a", "gnd"], [resistor("load", 100), "a", "gnd"]);
    const second = solveUploadedCircuit(parallel, "V", "load");
    expect(replaceUploadedComponent(second, second, "load", "capacitor", {}).initialState.capacitorVoltagesVolts.load).toBe(6);
  });
});

describe("validated reusable circuit graph", () => {
  it("has stable IDs, explicit terminals, SI parameters and immutable snapshots", () => {
    const original = graph([source("V1", 5), "a", "gnd"], [resistor("R1", 100), "a", "gnd"]), valid = validateCircuitGraph(original);
    expect(valid.components[1]!.terminals).toEqual(["p", "n"]); expect(Object.isFrozen(valid.components[1]!.parameters)).toBe(true); expect(Object.isFrozen(valid.components[1]!.terminals)).toBe(true);
    const replaced = replaceCircuitComponent(valid, "R1", "inductor", { inductanceHenries: .2 });
    expect(replaced.connections).toEqual(original.connections); expect(replaced.nodes).toEqual(original.nodes);
    expect(replaced.components[1]!.id).toBe("R1"); expect(replaced.components[1]!.type).toBe("inductor"); expect(valid.components[1]!.type).toBe("resistor");
  });
  it.each([0, -1, NaN, Infinity, "1000", undefined])("rejects invalid resistance %s", value => {
    errorCode(() => part("R1", "resistor", { resistanceOhms: value as number }), "INVALID_PARAMETER");
  });
  it.each(["capacitanceFarads", "inductanceHenries"] as const)("rejects nonpositive %s", key => {
    errorCode(() => key === "capacitanceFarads" ? part("C", "capacitor", { capacitanceFarads: 0 }) : part("L", "inductor", { inductanceHenries: -1 }), "INVALID_PARAMETER");
  });
  it("rejects non-SI extra parameters and unknown types rather than guessing", () => {
    errorCode(() => part("R", "resistor", { resistanceOhms: 10, resistanceKiloOhms: 1 } as never), "INVALID_PARAMETER");
    errorCode(() => part("D", "diode" as never), "UNSUPPORTED_COMPONENT");
    errorCode(() => part("S", "switch", { closed: "yes" as never }), "INVALID_PARAMETER");
  });
  it("rejects duplicate IDs, missing ground, missing terminals and invalid wiring", () => {
    const g = graph([resistor("R", 100), "a", "gnd"]);
    errorCode(() => validateCircuitGraph({ ...g, components: [...g.components, ...g.components] }), "INVALID_GRAPH");
    errorCode(() => validateCircuitGraph({ ...g, ground: "missing" }), "INVALID_GRAPH");
    errorCode(() => validateCircuitGraph({ ...g, connections: g.connections.slice(1) }), "INVALID_CONNECTION");
    errorCode(() => validateCircuitGraph({ ...g, connections: [...g.connections, g.connections[0]] }), "INVALID_CONNECTION");
    errorCode(() => validateCircuitGraph({ ...g, connections: g.connections.map(c => ({ ...c, nodeId: "missing" })) }), "INVALID_CONNECTION");
    errorCode(() => validateCircuitGraph({ ...g, connections: g.connections.map(c => ({ ...c, nodeId: "gnd" })) }), "INVALID_CONNECTION");
    errorCode(() => validateCircuitGraph({ ...g, components: [{ ...g.components[0], terminals: ["p", "x"] }] }), "INVALID_CONNECTION");
  });
});

describe("topology-independent DC modified nodal analysis", () => {
  it("obeys Ohm's law, source-current sign and power balance", () => {
    const s = solveCircuitDC(graph([source("V", 10), "a", "gnd"], [resistor("R", 200), "a", "gnd"]));
    expect(s.nodeVoltagesVolts.a).toBeCloseTo(10, 12); expect(s.branchCurrentsAmps.R).toBeCloseTo(.05, 12);
    expect(s.branchCurrentsAmps.V).toBeCloseTo(-.05, 12); expect(Object.values(s.branchPowersWatts).reduce((a, b) => a + b, 0)).toBeCloseTo(0, 12);
  });
  it("solves a branched ladder and satisfies KCL and KVL", () => {
    const s = solveCircuitDC(graph([source("V", 12), "a", "gnd"], [resistor("R1", 100), "a", "b"], [resistor("R2", 200), "b", "gnd"], [resistor("R3", 300), "b", "c"], [resistor("R4", 300), "c", "gnd"]));
    expect(s.nodeVoltagesVolts.b).toBeCloseTo(7.2, 12); expect(s.nodeVoltagesVolts.c).toBeCloseTo(3.6, 12);
    expect(s.branchCurrentsAmps.R1! - s.branchCurrentsAmps.R2! - s.branchCurrentsAmps.R3!).toBeCloseTo(0, 12);
    expect(12 - s.branchVoltagesVolts.R1! - s.branchVoltagesVolts.R2!).toBeCloseTo(0, 12); expect(s.diagnostics.maxKclResidualAmps).toBeLessThan(1e-12);
  });
  it("measures a school circuit without loading it in DC or transient analysis", () => {
    const g = graph([source("battery", 5), "a", "gnd"], [part("A", "ammeter"), "a", "b"],
      [resistor("R", 100), "b", "gnd"], [part("V", "voltmeter"), "b", "gnd"]);
    const engine = new CircuitEngine(g);
    for (const sample of [solveCircuitDC(g), engine.step(engine.createState(), .001).solution]) {
      expect(sample.branchCurrentsAmps.A).toBeCloseTo(.05, 12);
      expect(sample.branchCurrentsAmps.A).toBeCloseTo(sample.branchCurrentsAmps.R!, 12);
      expect(sample.branchCurrentsAmps.V).toBe(0);
      expect(sample.branchVoltagesVolts.A).toBeCloseTo(0, 12);
      expect(sample.branchVoltagesVolts.V).toBeCloseTo(5, 12);
      expect(sample.branchVoltagesVolts.V).toBeCloseTo(sample.branchVoltagesVolts.R!, 12);
      expect(sample.diagnostics.maxKclResidualAmps).toBeLessThan(1e-12);
    }
    const reversed = solveCircuitDC(graph([source("battery", 5), "a", "gnd"], [part("A", "ammeter"), "b", "a"],
      [resistor("R", 100), "b", "gnd"], [part("V", "voltmeter"), "gnd", "b"]));
    expect(reversed.branchCurrentsAmps.A).toBeCloseTo(-.05, 12);
    expect(reversed.branchVoltagesVolts.V).toBeCloseTo(-5, 12);
  });
  it("does not use voltmeters to ground floating nodes or resolve ideal shorts", () => {
    errorCode(() => solveCircuitDC(graph([source("battery", 5), "a", "gnd"], [part("V", "voltmeter"), "a", "floating"])), "DISCONNECTED_NODE");
    errorCode(() => solveCircuitDC(graph([source("battery", 5), "a", "gnd"], [part("A", "ammeter"), "a", "gnd"])), "SINGULAR_SYSTEM");
  });
  it("solves an unbalanced bridge that is not reducible to one series RLC loop", () => {
    const s = solveCircuitDC(graph([source("V", 10), "a", "gnd"], [resistor("R1", 100), "a", "b"], [resistor("R2", 100), "b", "gnd"], [resistor("R3", 200), "a", "c"], [resistor("R4", 300), "c", "gnd"], [resistor("bridge", 50), "b", "c"]));
    expect(s.nodeVoltagesVolts.b).toBeCloseTo(115 / 22, 12); expect(s.nodeVoltagesVolts.c).toBeCloseTo(60 / 11, 12);
    expect(s.branchCurrentsAmps.bridge).toBeCloseTo(-1 / 220, 12);
  });
  it("supports a non-grounded voltage source via MNA's extra branch unknown", () => {
    const s = solveCircuitDC(graph([source("V", 3), "a", "b"], [resistor("R1", 100), "a", "gnd"], [resistor("R2", 200), "b", "gnd"]));
    expect(s.nodeVoltagesVolts.a).toBeCloseTo(1, 12); expect(s.nodeVoltagesVolts.b).toBeCloseTo(-2, 12);
  });
  it("supports multiple independent sources", () => {
    const s = solveCircuitDC(graph([source("V1", 10), "a", "gnd"], [source("V2", 3), "b", "a"], [resistor("R", 1000), "b", "gnd"]));
    expect(s.nodeVoltagesVolts.b).toBeCloseTo(13, 12); expect(s.branchCurrentsAmps.R).toBeCloseTo(.013, 12);
  });
  it("opens capacitors and shorts inductors at a DC operating point", () => {
    const s = solveCircuitDC(graph([source("V", 6), "a", "gnd"], [resistor("R", 3), "a", "b"], [part("L", "inductor"), "b", "gnd"], [part("C", "capacitor"), "a", "gnd"]));
    expect(s.branchCurrentsAmps.C).toBe(0); expect(s.branchVoltagesVolts.L).toBeCloseTo(0, 12); expect(s.branchCurrentsAmps.L).toBeCloseTo(2, 12);
  });
  it("does not depend on component or connection ordering", () => {
    const g = graph([source("V", -5), "a", "gnd"], [resistor("R1", 10), "a", "b"], [resistor("R2", 40), "b", "gnd"]), first = solveCircuitDC(g);
    const shuffled = solveCircuitDC({ ...g, nodes: [...g.nodes].reverse(), components: [...g.components].reverse(), connections: [...g.connections].reverse() });
    for (const [id, voltage] of Object.entries(first.nodeVoltagesVolts)) expect(shuffled.nodeVoltagesVolts[id]).toBeCloseTo(voltage, 12);
  });
});

describe("backward-Euler scientific transients", () => {
  it("matches RC charging and the discrete backward-Euler response", () => {
    const g = graph([source("V", 5), "a", "gnd"], [resistor("R", 1000), "a", "b"], [part("C", "capacitor", { capacitanceFarads: 1e-6 }), "b", "gnd"]);
    const run = simulateCircuit(g, { durationSeconds: .001, timeStepSeconds: 1e-6 }), last = run.samples.at(-1)!;
    expect(last.nodeVoltagesVolts.b).toBeCloseTo(5 * (1 - 1.001 ** -1000), 10);
    expect(Math.abs(last.nodeVoltagesVolts.b! - 5 * (1 - Math.exp(-1)))).toBeLessThan(.001);
    expect(last.branchCurrentsAmps.R).toBeCloseTo(last.branchCurrentsAmps.C!, 10);
    expect(last.timeSeconds).toBe(.001); expect(run.samples[0]!.timeSeconds).toBe(1e-6);
  });
  it("matches RC discharging from a specified capacitor voltage", () => {
    const g = graph([resistor("R", 1000), "b", "gnd"], [part("C", "capacitor", { capacitanceFarads: 1e-6, initialVoltageVolts: 5 }), "b", "gnd"]);
    const last = simulateCircuit(g, { durationSeconds: .001, timeStepSeconds: 1e-6 }).samples.at(-1)!;
    expect(Math.abs(last.nodeVoltagesVolts.b! - 5 * Math.exp(-1))).toBeLessThan(.001); expect(last.branchCurrentsAmps.C).toBeLessThan(0);
  });
  it("matches RL current rise and inductor voltage", () => {
    const g = graph([source("V", 10), "a", "gnd"], [resistor("R", 5), "a", "b"], [part("L", "inductor", { inductanceHenries: .1 }), "b", "gnd"]);
    const last = simulateCircuit(g, { durationSeconds: .02, timeStepSeconds: .00002 }).samples.at(-1)!;
    expect(Math.abs(last.branchCurrentsAmps.L! - 2 * (1 - Math.exp(-1)))).toBeLessThan(.001);
    expect(last.branchVoltagesVolts.R! + last.branchVoltagesVolts.L!).toBeCloseTo(10, 11);
  });
  it("matches source-free RL decay with continuous initial inductor current", () => {
    const g = graph([resistor("R", 5), "a", "gnd"], [part("L", "inductor", { inductanceHenries: .1, initialCurrentAmps: 2 }), "a", "gnd"]);
    const last = simulateCircuit(g, { durationSeconds: .02, timeStepSeconds: .00002 }).samples.at(-1)!;
    expect(Math.abs(last.branchCurrentsAmps.L! - 2 * Math.exp(-1))).toBeLessThan(.001); expect(last.branchVoltagesVolts.L).toBeLessThan(0);
  });
  it("resolves independent RC and RL branches in the same graph", () => {
    const g = graph([source("V", 5), "a", "gnd"], [resistor("RC", 1000), "a", "b"], [part("C", "capacitor", { capacitanceFarads: 1e-6 }), "b", "gnd"], [resistor("RL", 5), "a", "c"], [part("L", "inductor", { inductanceHenries: .005 }), "c", "gnd"]);
    const last = simulateCircuit(g, { durationSeconds: .001, timeStepSeconds: 1e-6 }).samples.at(-1)!;
    expect(Math.abs(last.nodeVoltagesVolts.b! - 5 * (1 - Math.exp(-1)))).toBeLessThan(.001);
    expect(Math.abs(last.branchCurrentsAmps.L! - (1 - Math.exp(-1)))).toBeLessThan(.0002); expect(last.diagnostics.maxKclResidualAmps).toBeLessThan(1e-10);
  });
  it("converges toward the RC analytical solution as the step is reduced", () => {
    const g = graph([resistor("R", 1000), "a", "gnd"], [part("C", "capacitor", { capacitanceFarads: 1e-6, initialVoltageVolts: 5 }), "a", "gnd"]);
    const error = (dt: number) => Math.abs(simulateCircuit(g, { durationSeconds: .001, timeStepSeconds: dt }).samples.at(-1)!.nodeVoltagesVolts.a! - 5 / Math.E);
    expect(error(.00001)).toBeLessThan(error(.0001) / 8);
  });
  it("keeps a passive RLC network dissipative and satisfies KCL at every step", () => {
    const g = graph([resistor("R", 10), "a", "b"], [part("L", "inductor", { inductanceHenries: .01 }), "b", "gnd"], [part("C", "capacitor", { capacitanceFarads: .0001, initialVoltageVolts: 5 }), "a", "gnd"]);
    const run = simulateCircuit(g, { durationSeconds: .02, timeStepSeconds: .00002 }); let previous = .5 * .0001 * 25;
    for (const sample of run.samples) { expect(sample.storedEnergyJoules).toBeLessThanOrEqual(previous + 1e-12); previous = sample.storedEnergyJoules; expect(sample.diagnostics.maxKclResidualAmps).toBeLessThan(1e-10); }
    expect(previous).toBeLessThan(1e-8);
  });
  it("supports consistent parallel capacitors, and operating-point initialization", () => {
    const g = graph([source("V", 5), "a", "gnd"], [resistor("R", 1000), "a", "b"], [part("C1", "capacitor"), "b", "gnd"], [part("C2", "capacitor", { capacitanceFarads: 2e-6 }), "b", "gnd"]);
    const engine = new CircuitEngine(g), operating = engine.createState("operating-point");
    expect(operating.capacitorVoltagesVolts.C1).toBeCloseTo(5, 12); expect(engine.step(operating, .001).solution.branchCurrentsAmps.R).toBeCloseTo(0, 12);
    const last = simulateCircuit(g, { durationSeconds: .003, timeStepSeconds: .000003 }).samples.at(-1)!;
    expect(Math.abs(last.nodeVoltagesVolts.b! - 5 * (1 - Math.exp(-1)))).toBeLessThan(.001); expect(last.branchCurrentsAmps.C2! / last.branchCurrentsAmps.C1!).toBeCloseTo(2, 10);
  });
  it("accepts a matching ideal-source/capacitor initial voltage without rejecting redundant IC constraints", () => {
    const engine = new CircuitEngine(graph([source("V", 5), "a", "gnd"], [part("C", "capacitor", { initialVoltageVolts: 5 }), "a", "gnd"]));
    expect(engine.step(engine.createState(), .001).solution.branchCurrentsAmps.C).toBeCloseTo(0, 12);
  });
  it("uses a shorter final step to end exactly at the requested duration", () => {
    const run = simulateCircuit(graph([resistor("R", 10), "a", "gnd"]), { durationSeconds: 1, timeStepSeconds: .3 });
    expect(run.samples).toHaveLength(4); expect(run.finalState.timeSeconds).toBe(1);
  });
});

describe("dynamic component interchange and switch events", () => {
  it("reuses one engine and the same terminals for R → L → C → switch → voltage source", () => {
    const engine = new CircuitEngine(graph([source("V", 5), "a", "gnd"], [resistor("series", 100), "a", "b"], [resistor("replaceable", 200), "b", "gnd"]));
    let state = engine.createState(); const wiring = engine.graph.connections;
    state = engine.replaceComponent("replaceable", "inductor", { inductanceHenries: .1 }, state)!;
    expect(engine.step(state, .001).solution.branchCurrentsAmps.replaceable).toBeGreaterThan(0);
    state = engine.replaceComponent("replaceable", "capacitor", { capacitanceFarads: 1e-6 }, state)!;
    expect(state.capacitorVoltagesVolts.replaceable).toBe(0); expect(state.inductorCurrentsAmps).toEqual({});
    state = engine.replaceComponent("replaceable", "switch", { closed: true, onResistanceOhms: .1 }, state)!;
    expect(engine.step(state, .001).solution.nodeVoltagesVolts.b).toBeCloseTo(5 * .1 / 100.1, 12);
    state = engine.replaceComponent("replaceable", "voltage_source", { voltageVolts: 2 }, state)!;
    expect(engine.step(state, .001).solution.nodeVoltagesVolts.b).toBeCloseTo(2, 12); expect(engine.graph.connections).toEqual(wiring);
  });
  it("preserves untouched capacitor memory when another component is replaced", () => {
    const engine = new CircuitEngine(graph([source("V", 5), "a", "gnd"], [resistor("R", 1000), "a", "b"], [part("C", "capacitor"), "b", "gnd"]));
    const old = engine.step(engine.createState(), .001).state, migrated = engine.replaceComponent("R", "switch", { closed: true, onResistanceOhms: 100 }, old)!;
    expect(migrated.capacitorVoltagesVolts.C).toBe(old.capacitorVoltagesVolts.C); expect(migrated.timeSeconds).toBe(old.timeSeconds);
    errorCode(() => engine.step(old, .001), "INVALID_STATE"); expect(engine.step(migrated, .001).solution.nodeVoltagesVolts.b).toBeGreaterThan(old.capacitorVoltagesVolts.C!);
  });
  it("opens and closes a switch at a step boundary without leakage or resetting stored charge", () => {
    const engine = new CircuitEngine(graph([source("V", 5), "a", "gnd"], [part("S", "switch", { closed: true, onResistanceOhms: 1000 }), "a", "b"], [part("C", "capacitor"), "b", "gnd"], [resistor("bleed", 1000), "b", "gnd"]));
    const charged = engine.step(engine.createState(), .001).state, open = engine.replaceComponent("S", "switch", { closed: false }, charged)!;
    const discharge = engine.step(open, .001); expect(discharge.solution.branchCurrentsAmps.S).toBe(0);
    expect(discharge.state.capacitorVoltagesVolts.C).toBeLessThan(charged.capacitorVoltagesVolts.C!);
    const closed = engine.replaceComponent("S", "switch", { closed: true, onResistanceOhms: 1000 }, discharge.state)!;
    expect(engine.step(closed, .001).solution.branchCurrentsAmps.S).toBeGreaterThan(0);
  });
  it("rolls back a singular edit and keeps the previous engine/state usable", () => {
    const engine = new CircuitEngine(graph([source("V", 5), "a", "gnd"], [resistor("R", 100), "a", "gnd"])), state = engine.createState(), old = engine.graph;
    errorCode(() => engine.replaceComponent("R", "voltage_source", { voltageVolts: 5 }, state), "SINGULAR_SYSTEM");
    expect(engine.graph).toBe(old); expect(engine.step(state, .001).solution.branchCurrentsAmps.R).toBeCloseTo(.05, 12);
  });
  it("rejects opening an inductive current path that would require an unsupported voltage impulse", () => {
    const engine = new CircuitEngine(graph([source("V", 5), "a", "gnd"], [resistor("R", 10), "a", "b"], [part("L", "inductor", { inductanceHenries: .1 }), "b", "c"], [part("S", "switch", { closed: true }), "c", "gnd"]));
    const state = engine.step(engine.createState(), .001).state, original = engine.graph;
    expect(state.inductorCurrentsAmps.L).toBeGreaterThan(0);
    errorCode(() => engine.replaceComponent("S", "switch", { closed: false }, state), "INCOMPATIBLE_CONFIGURATION");
    expect(engine.graph).toBe(original); expect(engine.step(state, .001).solution.branchCurrentsAmps.L).toBeGreaterThan(state.inductorCurrentsAmps.L!);
  });
});

describe("safe rejection instead of invented circuit results", () => {
  it("rejects floating islands, unused nodes and switch-created islands", () => {
    errorCode(() => new CircuitEngine(graph([resistor("R", 10), "a", "b"])), "DISCONNECTED_NODE");
    const g = graph([resistor("R", 10), "a", "gnd"]);
    errorCode(() => new CircuitEngine({ ...g, nodes: [...g.nodes, { id: "unused" }] }), "DISCONNECTED_NODE");
    errorCode(() => new CircuitEngine(graph([part("S", "switch"), "a", "gnd"])), "DISCONNECTED_NODE");
  });
  it("rejects a DC-floating capacitive node even when its transient is supported", () => {
    const engine = new CircuitEngine(graph([part("C", "capacitor", { initialVoltageVolts: 3 }), "a", "gnd"]));
    errorCode(() => engine.solveDC(), "DISCONNECTED_NODE"); expect(engine.step(engine.createState(), .01).solution.nodeVoltagesVolts.a).toBeCloseTo(3, 12);
  });
  it.each([5, 6])("rejects redundant or conflicting parallel ideal sources (%s V)", v => {
    const g = graph([source("V1", 5), "a", "gnd"], [source("V2", v), "a", "gnd"]);
    errorCode(() => solveCircuitDC(g), "SINGULAR_SYSTEM");
  });
  it("rejects ideal inductor loops with indeterminate DC branch currents", () => {
    errorCode(() => solveCircuitDC(graph([part("L1", "inductor"), "a", "gnd"], [part("L2", "inductor"), "a", "gnd"])), "SINGULAR_SYSTEM");
  });
  it("rejects initial capacitor/source voltage conflicts and incompatible series-inductor currents", () => {
    const capacitive = new CircuitEngine(graph([source("V", 5), "a", "gnd"], [part("C", "capacitor"), "a", "gnd"]));
    errorCode(() => capacitive.createState(), "INCOMPATIBLE_CONFIGURATION");
    const inductive = new CircuitEngine(graph([part("L1", "inductor", { initialCurrentAmps: 1 }), "a", "b"], [part("L2", "inductor", { initialCurrentAmps: 2 }), "b", "gnd"], [resistor("R", 100), "a", "gnd"]));
    errorCode(() => inductive.createState(), "INCOMPATIBLE_CONFIGURATION");
  });
  it("rejects non-finite, nonpositive or unrepresentable time increments and excessive runs", () => {
    const engine = new CircuitEngine(graph([resistor("R", 10), "a", "gnd"])), state = engine.createState();
    for (const dt of [0, -1, NaN, Infinity]) errorCode(() => engine.step(state, dt), "INVALID_PARAMETER");
    errorCode(() => engine.step({ ...state, timeSeconds: 1e20 }, .001), "INVALID_PARAMETER");
    errorCode(() => engine.step({ ...state, capacitorVoltagesVolts: { unknown: 2 } }, .001), "INVALID_STATE");
    errorCode(() => simulateCircuit(engine.graph, { durationSeconds: 100, timeStepSeconds: 1e-6 }), "CIRCUIT_LIMIT");
  });
  it("rejects numerically overflowing companion coefficients without returning NaN results", () => {
    const engine = new CircuitEngine(graph([source("V", 5), "a", "gnd"], [resistor("R", 100), "a", "b"], [part("C", "capacitor"), "b", "gnd"]));
    const state = engine.createState(); errorCode(() => engine.step(state, Number.MIN_VALUE), "NUMERICAL_FAILURE");
    expect(engine.step(state, .001).solution.nodeVoltagesVolts.b).toBeGreaterThan(0);
  });
});
