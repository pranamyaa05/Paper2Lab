import { describe, expect, it } from "vitest";
import { specFromTemplate } from "@/labs/templates";
import { localAnswer } from "@/lib/ask";
import { formatScienceFormula } from "@/lib/formula";
import { parseOfflinePack } from "@/lib/savedLabs";

describe("formatScienceFormula", () => {
  it("converts raw LaTeX operators, fractions, Greek symbols, and subscripts to readable math", () => {
    expect(formatScienceFormula(String.raw`F_e \times L_e = F_l \times L_l`)).toBe("Fₑ × Lₑ = Fₗ × Lₗ");
    expect(formatScienceFormula(String.raw`\theta = \frac{F_e}{F_l}`)).toBe("θ = Fₑ / Fₗ");
    expect(formatScienceFormula(String.raw`MA = L_{effort} / L_{load}`)).toBe("MA = L_effort / L_load");
  });
});

describe("parseOfflinePack", () => {
  it("validates a bundled offline pack including attached_to parts and attribution", async () => {
    const raw = JSON.stringify({
      format: "paper2lab-offline-pack",
      version: 1,
      exportedAt: "2026-12-01T12:00:00Z",
      values: { effort_force: 25 },
      spec: {
        template: "generic",
        subject: "biology",
        title: "Human Brain",
        source: "repository",
        attribution: "OpenStax Anatomy and Physiology 2e",
        modelUrl: "/models/biology/brain-educational.glb",
        parts: [
          { id: "cerebrum_right", name: "Right cerebral hemisphere", attached_to: undefined },
          { id: "cerebellum", name: "Cerebellum" },
        ],
        params: [{ id: "effort_force", label: "Effort", min: 1, max: 50, step: 1, value: 25 }],
        equations: [],
      },
    });
    const parsed = await parseOfflinePack(raw);
    expect(parsed.spec.source).toBe("offline");
    expect(parsed.spec.modelUrl).toBe("/models/biology/brain-educational.glb");
    expect(parsed.values.effort_force).toBe(25);
  });
});

describe("localAnswer simulation control", () => {
  it("triggers reverse on dc-motor when asked to reverse the battery or current", () => {
    const motor = specFromTemplate("dc-motor", "sample");
    const res = localAnswer(motor, { voltage: 6, field: 0.5, turns: 20 }, "reverse the battery please");
    expect(res.confident).toBe(true);
    expect(res.actions).toContainEqual({ type: "trigger", action: "reverse" });
  });

  it("flips signed polarity/direction parameter on generic AI labs when reversed", () => {
    const genericMotor = {
      template: "generic" as const,
      subject: "physics" as const,
      title: "Custom DC Motor",
      concept: "Torque on current loop",
      summary: "",
      intro: "",
      source: "ai" as const,
      parts: [{ id: "coil", name: "Coil", short: "", narration: "" }],
      params: [
        { id: "voltage", label: "Voltage", unit: "V", min: 0, max: 12, step: 0.5, value: 6 },
        { id: "direction", label: "Polarity", min: -1, max: 1, step: 2, value: 1 },
      ],
      equations: ["τ = N B I A"],
    };
    const res = localAnswer(genericMotor, { voltage: 6, direction: 1 }, "reverse the current");
    expect(res.confident).toBe(true);
    expect(res.actions).toContainEqual({ type: "set", param: "direction", value: -1 });
  });
});
