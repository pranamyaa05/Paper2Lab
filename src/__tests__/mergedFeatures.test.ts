import { describe, expect, it } from "vitest";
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
