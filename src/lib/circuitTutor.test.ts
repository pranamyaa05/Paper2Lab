import { describe, expect, it } from "vitest";
import type { LabSpec } from "@/labs/types";
import { askDiagram } from "./ask";
import { circuitCommand, validateReplacement } from "./circuitTutor";
import { bindUploadedSeriesCircuit, replaceUploadedComponent } from "./sim/uploadedCircuit";
import { circuitParameterCommand, editCircuitParameter } from "./sim/circuitControls";

const diagram = (second = false): LabSpec => ({
  title: "RL Series Circuit", concept: "AC series circuit", template: "generic", subject: "physics",
  source: "ai", model: "data:model/gltf-binary;base64,AA==", equations: [], params: [], summary: "", intro: "",
  parts: [
    { id: "source", name: "AC voltage source", narration: "", short: "" },
    { id: "load", name: "Resistor", narration: "", short: "" },
    { id: "coilA", name: "Inductor", narration: "", short: "" },
    ...(second ? [{ id: "coilB", name: "Inductor", narration: "", short: "" }] : []),
    { id: "leads", name: "Connecting wires", narration: "", short: "" },
  ],
});

describe("uploaded circuit replacement", () => {
  it("produces an executable local action without contacting the tutor", async () => {
    const spec = diagram(), circuit = bindUploadedSeriesCircuit(spec)!;
    const answer = await askDiagram(spec, {}, "Replace the inductor with a capacitor.", "en", [], circuit);
    expect(answer).toMatchObject({ answer: "", via: "local", actions: [{ type: "replace_component", target_id: "coilA", new_component_type: "capacitor" }] });
  });

  it("re-solves sinusoidal series RL and RC, keeps IDs and connections, and restores the original parameters", () => {
    const rl = bindUploadedSeriesCircuit(diagram())!;
    const rc = replaceUploadedComponent(rl, rl, "coilA", "capacitor", {});
    const reversed = replaceUploadedComponent(rc, rl, "coilA", "inductor", {});
    expect(rc.graph.connections).toEqual(rl.graph.connections);
    expect(rc.topology).toBe("Series RC · AC");
    expect(rl.phaseDegrees).toBeGreaterThan(0);
    expect(rc.phaseDegrees).toBeLessThan(0);
    expect(reversed.graph).toEqual(rl.graph);
    const omega = 2 * Math.PI * 60;
    for (const [circuit, reactance] of [[rl, omega * .1], [rc, -1 / (omega * 1e-6)]] as const) {
      const resist = 100;
      const last = circuit.samples.at(-1)!;
      const expected = -5 * reactance / (resist ** 2 + reactance ** 2);
      expect(circuit.impedanceOhms).toBeCloseTo(Math.hypot(resist, reactance), 10);
      expect(Math.abs(last.branchCurrentsAmps.coilA! / expected - 1)).toBeLessThan(.04);
      expect(last.branchVoltagesVolts.source).toBeCloseTo(0, 10);
      expect(last.diagnostics.maxKclResidualAmps).toBeLessThan(1e-9);
    }
  });

  it("uses the same validated setting and units for chat and the controls", async () => {
    const spec = diagram(), circuit = bindUploadedSeriesCircuit(spec)!;
    const setting = await askDiagram(spec, {}, "Set resistance to 220 ohms.", "en", [], circuit);
    expect(setting).toMatchObject({ answer: "", via: "local", actions: [{ type: "set", param: "load:resistanceOhms", value: 220 }] });
    expect(circuitParameterCommand("Adjust inductance to 0.12 H.", circuit)).toEqual({ type: "set", param: "coilA:inductanceHenries", value: 120 });
    expect(circuitParameterCommand("Set resistance to 40 volts.", circuit)).toContain("compatible");
    expect(circuitParameterCommand("Set resistance to 220 Ω.", bindUploadedSeriesCircuit(diagram(true))!)).toMatchObject({ value: 220 });
    expect(circuitParameterCommand("Set inductance to 20 mH.", bindUploadedSeriesCircuit(diagram(true))!)).toContain("More than one");
    const edit = editCircuitParameter(circuit, "load:resistanceOhms", 220).circuit;
    expect(edit.graph.connections).toEqual(circuit.graph.connections);
    expect(edit.impedanceOhms).toBeCloseTo(Math.hypot(220, .1 * 2 * Math.PI * 60), 10);
    expect(edit.meanAcPowerWatts).toBeCloseTo((5 / edit.impedanceOhms!) ** 2 * 220 / 2, 10);
    expect(() => editCircuitParameter(circuit, "load:resistanceOhms", -5)).toThrow("must be between");
  });

  it("requests an explicit ID for similar labels and refuses missing or unsupported parts", () => {
    const circuit = bindUploadedSeriesCircuit(diagram(true))!;
    expect(circuitCommand("Replace the inductor with a capacitor.", circuit)).toContain("coilA, coilB");
    expect(circuitCommand("Replace coilB with a capacitor.", circuit)).toMatchObject({ target_id: "coilB" });
    expect(circuitCommand("Replace X99 with a capacitor.", circuit)).toContain("couldn't find");
    expect(circuitCommand("Replace coilA with a transformer.", circuit)).toContain("not a supported replacement");
    expect(circuitCommand("Replace coilA with a bulb.", circuit)).toMatchObject({ target_id: "coilA", new_component_type: "bulb" });
    expect(circuitCommand("Replace coilA with a switch.", circuit)).toMatchObject({ target_id: "coilA", new_component_type: "switch" });
    expect(circuitCommand("Replace coilA with a capacitor.")).toContain("no supported circuit graph");
    expect(circuitCommand("What if I replace the inductor with a capacitor?", circuit)).toBeNull();
    expect(bindUploadedSeriesCircuit({ ...diagram(), title: "Parallel circuit" })).toBeNull();
  });

  it("rejects invented IDs, unknown fields, invalid values and circuits that lose their only source", () => {
    const circuit = bindUploadedSeriesCircuit(diagram())!;
    const action = { type: "replace_component", target_id: "coilA", new_component_type: "capacitor" };
    expect(() => validateReplacement({ ...action, target_id: "unknown" }, circuit)).toThrow("does not belong");
    expect(() => validateReplacement({ ...action, command: "python" }, circuit)).toThrow("unsupported fields");
    expect(() => validateReplacement({ ...action, parameters: { capacitanceFarads: -1 } }, circuit)).toThrow("Invalid capacitanceFarads");
    expect(() => replaceUploadedComponent(circuit, circuit, "source", "resistor", {})).toThrow("single voltage source");
  });

  it("supports bulb illumination and opening/closing a switch to stop or restore current", () => {
    const circuit = bindUploadedSeriesCircuit(diagram())!;
    const withBulb = replaceUploadedComponent(circuit, circuit, "load", "bulb", { resistanceOhms: 60 });
    const withSwitch = replaceUploadedComponent(withBulb, withBulb, "coilA", "switch", { closed: true, onResistanceOhms: 0.01 });
    expect(Math.max(...withSwitch.samples.map((s) => Math.abs(s.branchCurrentsAmps.load ?? 0)))).toBeGreaterThan(0);

    const openCmd = circuitParameterCommand("open the switch", withSwitch);
    expect(openCmd).toEqual({ type: "set", param: "coilA:closed", value: 0 });
    const opened = editCircuitParameter(withSwitch, "coilA:closed", 0).circuit;
    expect(opened.samples.every((s) => s.branchCurrentsAmps.load === 0 && s.branchPowersWatts.load === 0)).toBe(true);

    const closeCmd = circuitParameterCommand("close the switch", opened);
    expect(closeCmd).toEqual({ type: "set", param: "coilA:closed", value: 1 });
    const closed = editCircuitParameter(opened, "coilA:closed", 1).circuit;
    expect(Math.max(...closed.samples.map((s) => s.branchPowersWatts.load ?? 0))).toBeGreaterThan(0);
  });
});
