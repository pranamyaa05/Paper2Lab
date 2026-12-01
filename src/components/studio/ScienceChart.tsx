import { BarChart3, Download } from "lucide-react";
import { useMemo, useState } from "react";
import { safeCompile } from "@/lib/expr";
import { osmosisState, respiration } from "@/lib/sim/cell";
import { cellCurrent, gasVolumes } from "@/lib/sim/electrolysis";
import { runningState, steadyOmega, toRpm } from "@/lib/sim/motor";
import { RESTING_MV, THRESHOLD_MV, conductionVelocity, firesActionPotential } from "@/lib/sim/neuron";
import { phenolphthaleinColor } from "@/lib/sim/phenolphthalein";
import { solvePulley } from "@/lib/sim/pulley";
import type { LabSpec, ParamValues } from "@/labs/types";

interface Series {
  label: string;
  unit: string;
  color: string;
  points: Array<{ x: number; y: number }>;
  currentY?: number;
}

interface ChartModel {
  title: string;
  xLabel: string;
  xMin: number;
  xMax: number;
  currentX?: number;
  series: Series[];
  yNote?: string;
}

const COLORS = ["#0284c7", "#db2777", "#d97706", "#059669"] as const;
const pickColor = (i: number): string => COLORS[i % COLORS.length] ?? "#0284c7";

function buildTemplateChart(spec: LabSpec, values: ParamValues): ChartModel | null {
  switch (spec.template) {
    case "pulley-incline": {
      const M = values.M ?? 2;
      const m = values.m ?? 3;
      const theta = values.theta ?? 30;
      const mu = values.mu ?? 0.1;
      const xs = Array.from({ length: 28 }, (_, i) => 5 + (55 * i) / 27);
      const accelPts = xs.map((x) => ({ x, y: solvePulley({ M, m, thetaDeg: x, mu }).acceleration }));
      const tensionPts = xs.map((x) => ({ x, y: solvePulley({ M, m, thetaDeg: x, mu }).tension }));
      const cur = solvePulley({ M, m, thetaDeg: theta, mu });
      return {
        title: "Acceleration & Tension vs Incline θ",
        xLabel: "Incline θ (°)",
        xMin: 5,
        xMax: 60,
        currentX: theta,
        series: [
          { label: "a (m/s²)", unit: "m/s²", color: pickColor(0), points: accelPts, currentY: cur.acceleration },
          { label: "Tension (N)", unit: "N", color: pickColor(1), points: tensionPts, currentY: cur.tension },
        ],
      };
    }
    case "dc-motor": {
      const V = values.voltage ?? 6;
      const field = values.field ?? 0.5;
      const turns = values.turns ?? 20;
      const xs = Array.from({ length: 25 }, (_, i) => (12 * i) / 24);
      const rpmPts = xs.map((v) => ({
        x: v,
        y: v > 0 && field > 0 ? toRpm(steadyOmega({ voltage: v, field, turns })) : 0,
      }));
      const curPts = xs.map((v) => ({
        x: v,
        y: v > 0 && field > 0 ? runningState({ voltage: v, field, turns }).current * 100 : 0,
      }));
      const curRun = runningState({ voltage: V, field, turns });
      const active = V > 0 && field > 0;
      return {
        title: "Speed (rpm) & Current (×0.01 A) vs Voltage",
        xLabel: "Voltage (V)",
        xMin: 0,
        xMax: 12,
        currentX: V,
        series: [
          {
            label: "Speed (rpm)",
            unit: "rpm",
            color: pickColor(0),
            points: rpmPts,
            currentY: active ? toRpm(curRun.omega) : 0,
          },
          {
            label: "Current ×100 (cA)",
            unit: "cA",
            color: pickColor(2),
            points: curPts,
            currentY: active ? curRun.current * 100 : 0,
          },
        ],
      };
    }
    case "neuron": {
      const stimulus = values.stimulus ?? 20;
      const myelin = (values.myelin ?? 1) >= 0.5;
      const diameter = values.diameter ?? 10;
      const fires = firesActionPotential(stimulus);
      const peak = fires ? 35 : RESTING_MV + stimulus;
      const xs = Array.from({ length: 36 }, (_, i) => (i / 35) * 6); // ms
      const pts = xs.map((t) => {
        if (t < 0.8) return { x: t, y: RESTING_MV };
        if (fires) {
          if (t < 1.8) return { x: t, y: RESTING_MV + ((peak - RESTING_MV) * (t - 0.8)) };
          if (t < 3.0) return { x: t, y: peak - ((peak - -82) * (t - 1.8)) / 1.2 };
          const decay = Math.exp(-(t - 3.0) * 1.4);
          return { x: t, y: RESTING_MV - 12 * decay };
        }
        const bump = stimulus * Math.exp(-Math.pow((t - 1.5) / 0.9, 2));
        return { x: t, y: RESTING_MV + bump };
      });
      const speed = conductionVelocity(myelin, diameter);
      return {
        title: `Action Potential Waveform (${speed.toFixed(1)} m/s)`,
        xLabel: "Time (ms)",
        xMin: 0,
        xMax: 6,
        currentX: 1.8,
        series: [{ label: "Membrane (mV)", unit: "mV", color: fires ? pickColor(1) : pickColor(0), points: pts, currentY: pts[11]?.y }],
        yNote: `Threshold ${THRESHOLD_MV} mV`,
      };
    }
    case "animal-cell": {
      const outside = values.outside ?? 300;
      const energy = values.energy ?? 40;
      const xs = Array.from({ length: 26 }, (_, i) => 100 + (500 * i) / 25);
      const volPts = xs.map((c) => ({ x: c, y: osmosisState(c).ratio * 100 }));
      const atpRate = respiration(energy).atpPerSec / 1e6;
      return {
        title: `Cell Volume % vs Osmolarity (ATP: ${atpRate.toFixed(1)}M/s)`,
        xLabel: "Outside Osmolarity (mOsm/L)",
        xMin: 100,
        xMax: 600,
        currentX: outside,
        series: [
          {
            label: "Volume (%)",
            unit: "%",
            color: pickColor(3),
            points: volPts,
            currentY: osmosisState(outside).ratio * 100,
          },
        ],
      };
    }
    case "phenolphthalein": {
      const ph = values.pH ?? 9;
      const xs = Array.from({ length: 29 }, (_, i) => i * 0.5);
      const absorbance = (p: number) => (p >= 8 && p < 11 ? 95 * Math.sin(((p - 8) / 3) * Math.PI * 0.8 + 0.3) : p < 3.5 ? 55 : 4);
      return {
        title: `Color Intensity across pH (${phenolphthaleinColor(ph).label})`,
        xLabel: "Solution pH",
        xMin: 0,
        xMax: 14,
        currentX: ph,
        series: [
          {
            label: "Color absorbance (%)",
            unit: "%",
            color: pickColor(1),
            points: xs.map((x) => ({ x, y: absorbance(x) })),
            currentY: absorbance(ph),
          },
        ],
      };
    }
    case "electrolysis": {
      const voltage = values.voltage ?? 6;
      const conc = values.conc ?? 0.5;
      const current = cellCurrent(voltage, conc);
      const xs = Array.from({ length: 25 }, (_, i) => i * 2.5);
      return {
        title: `Gas Volume vs Time (I = ${current.toFixed(2)} A)`,
        xLabel: "Time (s)",
        xMin: 0,
        xMax: 60,
        currentX: 30,
        series: [
          {
            label: "H₂ gas (mL)",
            unit: "mL",
            color: pickColor(0),
            points: xs.map((s) => ({ x: s, y: gasVolumes(current, s).h2mL })),
            currentY: gasVolumes(current, 30).h2mL,
          },
          {
            label: "O₂ gas (mL)",
            unit: "mL",
            color: pickColor(1),
            points: xs.map((s) => ({ x: s, y: gasVolumes(current, s).o2mL })),
            currentY: gasVolumes(current, 30).o2mL,
          },
        ],
      };
    }
    default:
      return null;
  }
}

function buildGenericChart(spec: LabSpec, values: ParamValues, xParamId: string): ChartModel | null {
  const param = spec.params.find((p) => p.id === xParamId) ?? spec.params[0];
  if (!param || param.max <= param.min) return null;
  const xs = Array.from({ length: 25 }, (_, i) => param.min + ((param.max - param.min) * i) / 24);
  const currentX = values[param.id] ?? param.value;
  const series: Series[] = [];

  for (const [idx, r] of (spec.readouts ?? []).entries()) {
    const fn = safeCompile(r.formula);
    if (!fn) continue;
    const points = xs.map((x) => {
      const v = { ...values, [param.id]: x };
      const y = fn(v);
      return { x, y: Number.isFinite(y) ? y : 0 };
    });
    const cy = fn({ ...values, [param.id]: currentX });
    series.push({
      label: r.unit ? `${r.label} (${r.unit})` : r.label,
      unit: r.unit ?? "",
      color: pickColor(idx),
      points,
      currentY: Number.isFinite(cy) ? cy : 0,
    });
    if (series.length >= 3) break;
  }

  // If AI didn't include readouts (e.g., parameter-only or kinetic parts), plot amplitude curve
  if (series.length === 0) {
    for (const part of spec.parts) {
      if (!part.motion?.amplitude || typeof part.motion.amplitude !== "string") continue;
      const fn = safeCompile(part.motion.amplitude);
      if (!fn) continue;
      const points = xs.map((x) => {
        const y = fn({ ...values, [param.id]: x });
        return { x, y: Number.isFinite(y) ? y : 0 };
      });
      const cy = fn({ ...values, [param.id]: currentX });
      series.push({
        label: `${part.name} response`,
        unit: "",
        color: pickColor(series.length),
        points,
        currentY: Number.isFinite(cy) ? cy : 0,
      });
      if (series.length >= 2) break;
    }
  }

  if (series.length === 0) return null;
  return {
    title: `Response vs ${param.label}`,
    xLabel: param.unit ? `${param.label} (${param.unit})` : param.label,
    xMin: param.min,
    xMax: param.max,
    currentX,
    series,
  };
}

export function ScienceChart({ spec, values }: { spec: LabSpec; values: ParamValues }) {
  const numericParams = useMemo(() => spec.params.filter((p) => p.kind !== "toggle" && p.max > p.min), [spec.params]);
  const [xParamId, setXParamId] = useState<string>(() => numericParams[0]?.id ?? "");

  const model = useMemo(() => {
    const builtIn = buildTemplateChart(spec, values);
    if (builtIn) return builtIn;
    return buildGenericChart(spec, values, xParamId || numericParams[0]?.id || "");
  }, [spec, values, xParamId, numericParams]);

  if (!model || model.series.length === 0) return null;

  const W = 320;
  const H = 148;
  const padL = 36;
  const padR = 12;
  const padT = 12;
  const padB = 26;
  const plotW = W - padL - padR;
  const plotH = H - padT - padB;

  const allY = model.series.flatMap((s) => s.points.map((p) => p.y));
  let yMin = Math.min(...allY);
  let yMax = Math.max(...allY);
  if (Math.abs(yMax - yMin) < 1e-6) {
    yMin -= 1;
    yMax += 1;
  }
  const yPad = (yMax - yMin) * 0.1;
  yMin -= yPad;
  yMax += yPad;

  const mapX = (x: number) => padL + ((x - model.xMin) / Math.max(1e-9, model.xMax - model.xMin)) * plotW;
  const mapY = (y: number) => padT + plotH - ((y - yMin) / Math.max(1e-9, yMax - yMin)) * plotH;

  const exportCsv = () => {
    const headers = [model.xLabel, ...model.series.map((s) => s.label)];
    const rows = (model.series[0]?.points ?? []).map((pt, i) => [
      pt.x.toFixed(4),
      ...model.series.map((s) => (s.points[i]?.y ?? 0).toFixed(4)),
    ]);
    const csv = [headers.join(","), ...rows.map((r) => r.join(","))].join("\n");
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `${spec.title.toLowerCase().replace(/[^a-z0-9]+/g, "-")}-graph.csv`;
    a.click();
    URL.revokeObjectURL(a.href);
  };

  return (
    <div className="rounded-2xl bg-white/55 p-3 ring-1 ring-ink/8">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="flex items-center gap-1.5 text-[10px] font-extrabold uppercase tracking-[0.18em] text-muted-foreground">
          <BarChart3 className="size-3.5 text-sky-deep" /> Live Graph
        </p>
        <div className="flex items-center gap-1.5">
          {spec.template === "generic" && numericParams.length > 1 && (
            <select
              aria-label="Graph X-axis parameter"
              value={xParamId || numericParams[0]?.id}
              onChange={(e) => setXParamId(e.target.value)}
              className="rounded-full bg-white/80 px-2 py-0.5 text-[11px] font-bold text-ink ring-1 ring-ink/10"
            >
              {numericParams.map((p) => (
                <option key={p.id} value={p.id}>
                  vs {p.label}
                </option>
              ))}
            </select>
          )}
          <button
            type="button"
            onClick={exportCsv}
            title="Download CSV data"
            className="inline-flex items-center gap-1 rounded-full bg-white/80 px-2 py-0.5 text-[11px] font-bold text-ink/70 hover:text-ink ring-1 ring-ink/10"
          >
            <Download className="size-3" /> CSV
          </button>
        </div>
      </div>

      <p className="mt-1 text-xs font-bold text-ink">{model.title}</p>

      <svg viewBox={`0 0 ${W} ${H}`} className="mt-1.5 w-full overflow-visible" role="img" aria-label={model.title}>
        {/* Horizontal grid lines */}
        {[0, 0.5, 1].map((f) => {
          const y = padT + plotH * f;
          const val = yMax - (yMax - yMin) * f;
          return (
            <g key={f}>
              <line x1={padL} x2={W - padR} y1={y} y2={y} stroke="rgba(15,23,42,0.1)" strokeDasharray="2 3" />
              <text x={padL - 5} y={y + 3} textAnchor="end" fontSize="9" fill="rgba(15,23,42,0.55)">
                {Math.abs(val) >= 100 ? val.toFixed(0) : val.toFixed(1)}
              </text>
            </g>
          );
        })}

        {/* Vertical axis + X min/max */}
        <line x1={padL} x2={padL} y1={padT} y2={padT + plotH} stroke="rgba(15,23,42,0.22)" />
        <line x1={padL} x2={W - padR} y1={padT + plotH} y2={padT + plotH} stroke="rgba(15,23,42,0.22)" />
        <text x={padL} y={H - 7} fontSize="9" fill="rgba(15,23,42,0.55)">
          {model.xMin}
        </text>
        <text x={padL + plotW / 2} y={H - 7} textAnchor="middle" fontSize="9" fontWeight="700" fill="rgba(15,23,42,0.7)">
          {model.xLabel}
        </text>
        <text x={W - padR} y={H - 7} textAnchor="end" fontSize="9" fill="rgba(15,23,42,0.55)">
          {model.xMax}
        </text>

        {/* Live X marker */}
        {model.currentX !== undefined && (
          <line
            x1={mapX(model.currentX)}
            x2={mapX(model.currentX)}
            y1={padT}
            y2={padT + plotH}
            stroke="rgba(2,132,199,0.35)"
            strokeWidth="1.5"
            strokeDasharray="3 3"
          />
        )}

        {/* Curves + current point markers */}
        {model.series.map((s) => {
          const d = s.points
            .map((p, idx) => `${idx === 0 ? "M" : "L"}${mapX(p.x).toFixed(1)},${mapY(p.y).toFixed(1)}`)
            .join(" ");
          return (
            <g key={s.label}>
              <path d={d} fill="none" stroke={s.color} strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
              {model.currentX !== undefined && s.currentY !== undefined && (
                <circle
                  cx={mapX(model.currentX)}
                  cy={mapY(s.currentY)}
                  r="4"
                  fill={s.color}
                  stroke="#ffffff"
                  strokeWidth="1.5"
                />
              )}
            </g>
          );
        })}
      </svg>

      {/* Legend */}
      <div className="mt-1 flex flex-wrap gap-x-3 gap-y-1 text-[11px] font-semibold text-ink/75">
        {model.series.map((s) => (
          <span key={s.label} className="inline-flex items-center gap-1">
            <span className="inline-block size-2 rounded-full" style={{ backgroundColor: s.color }} />
            {s.label}
            {s.currentY !== undefined ? `: ${Math.abs(s.currentY) >= 100 ? s.currentY.toFixed(0) : s.currentY.toFixed(2)}` : ""}
          </span>
        ))}
        {model.yNote && <span className="text-ink/50">· {model.yNote}</span>}
      </div>
    </div>
  );
}
