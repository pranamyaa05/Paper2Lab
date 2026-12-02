import { memo, useMemo } from "react";
import type { LabSpec, ParamValues } from "@/labs/types";
import { solvePulley } from "@/lib/sim/pulley";
import { runningState, toRpm } from "@/lib/sim/motor";
import { conductionVelocity } from "@/lib/sim/neuron";
import { osmosisState } from "@/lib/sim/cell";
import { phenolphthaleinColor } from "@/lib/sim/phenolphthalein";
import { cellCurrent, gasVolumes } from "@/lib/sim/electrolysis";
import { ExperimentTrace, type Curve } from "./CircuitMeasurements";
import { safeCompile } from "@/lib/expr";

const points = (min: number, max: number) => Array.from({ length: 57 }, (_, index) => min + index * (max - min) / 56);
const indicatorSamples = points(0, 14).map(pH => phenolphthaleinColor(pH));

export const TemplateGraph = memo(function TemplateGraph({ spec, values, simulationTime }: {
  spec: LabSpec; values: ParamValues; simulationTime: number;
}) {
  const data = useMemo(() => {
    const v = (id: string) => values[id] ?? spec.params.find(parameter => parameter.id === id)!.value;
    function response(id: string, xLabel: string, title: string, unit: string, series: [string, (x: number) => number][]) {
      const parameter = spec.params.find(parameter => parameter.id === id)!;
      return chart(xLabel, title, unit, points(parameter.min, parameter.max), v(id), series);
    }
    function chart(xLabel: string, title: string, unit: string, times: number[], time: number, series: [string, (x: number) => number][]) {
      const curves: Curve[] = series.map(([label, sample], index) => ({
        id: label, label, color: index ? "#a34776" : "#246287", points: times.map(sample),
      }));
      return { title, unit, times, time, curves, xLabel, chartId: "template-graph" };
    }
    switch (spec.template) {
      case "generic": {
        const readout = spec.readouts?.find(readout => spec.params.some(param =>
          String(readout.formula).split(/[^\w]+/).includes(param.id)));
        const param = readout && spec.params.find(param => String(readout.formula).split(/[^\w]+/).includes(param.id));
        if (!param || !readout) return null;
        const evaluate = safeCompile(readout.formula, NaN);
        return response(param.id, `${param.label}${param.unit ? ` (${param.unit})` : ""}`, readout.label,
          readout.unit ?? "", [[readout.label, value => evaluate({ ...values, [param.id]: value, t: simulationTime })]]);
      }
      case "pulley-incline":
        return response("m", "Hanging mass (kg)", "Signed acceleration", "m/s²", [["Positive moves the hanging mass down",
          m => solvePulley({ M: v("M"), m, thetaDeg: v("theta"), mu: v("mu") }).acceleration]]);
      case "dc-motor":
        return response("voltage", "Battery voltage (V)", "Steady rotation speed", "rpm", [["Motor speed",
          voltage => toRpm(runningState({ voltage, field: v("field"), turns: v("turns") }).omega)]]);
      case "neuron":
        return response("diameter", "Axon diameter (µm)", "Predicted conduction speed", "m/s", [[v("myelin") >= .5 ? "Myelinated axon" : "Unmyelinated axon",
          diameter => conductionVelocity(v("myelin") >= .5, diameter)]]);
      case "animal-cell":
        return response("outside", "External osmolarity (mOsm/L)", "Equilibrium cell volume", "% of normal", [["Osmosis model",
          outside => 100 * osmosisState(outside).ratio]]);
      case "electrolysis": {
        const current = cellCurrent(v("voltage"), v("conc"));
        return chart("Reaction time (s)", "Predicted gas production at current settings", "mL", points(0, 60), 0,
          [["Hydrogen", time => gasVolumes(current, time).h2mL], ["Oxygen", time => gasVolumes(current, time).o2mL]]);
      }
      default:
        return null;
    }
  }, [spec, values, simulationTime]);
  if (spec.template === "phenolphthalein") {
    const pH = values.pH ?? 9;
    return <section className="glass-panel rounded-2xl p-3" aria-label="Indicator colour response">
      <h3 className="font-display font-bold text-ink">Phenolphthalein colour by pH</h3>
      <div className="relative my-3 flex h-6 overflow-hidden rounded-full border border-slate-300"
        role="img" aria-label={`At pH ${pH}, the indicator is ${phenolphthaleinColor(pH).label.toLowerCase()}`} data-testid="template-graph">
        {indicatorSamples.map(({ label }, index) => <span key={index} className="flex-1"
          style={{ backgroundColor: label === "Pink" ? "#e55a9f" : label === "Orange" ? "#e2974d" : "#f3f8fc" }} />)}
        <i data-testid="trace-cursor" className="absolute inset-y-0 w-0.5 bg-slate-900" style={{ left: `${100 * pH / 14}%` }} />
      </div>
      <div className="flex justify-between text-xs text-muted-foreground"><span>pH 0</span><span>7</span><span>14</span></div>
    </section>;
  }
  if (!data) return null;
  return <section className="glass-panel rounded-2xl p-2" aria-label="Experiment graph">
    <ExperimentTrace {...data} time={spec.template === "electrolysis" ? simulationTime * 10 : data.time} />
  </section>;
});
