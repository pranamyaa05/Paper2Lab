import { memo, useMemo, type FormEvent } from "react";
import { Pause, Play, RotateCcw } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { LabSwitch, TubeSlider } from "@/components/ui/lab";
import type { CircuitSolution } from "@/lib/sim/circuit";
import type { CircuitControl } from "@/lib/sim/circuitControls";
import type { CircuitComponent, CircuitComponentType } from "@/lib/sim/circuitGraph";
import { COMPONENT_NAMES, uploadedPartName, type UploadedCircuit } from "@/lib/sim/uploadedCircuit";

export interface CircuitPlaybackState {
  time: number; duration: number; playing: boolean; speed: number;
  run: () => void; pause: () => void; reset: () => void;
  seek: (time: number) => void; setSpeed: (speed: number) => void;
}

function format(value: number | undefined | null, digits = 4) {
  return value == null ? "—" : Number(value.toPrecision(digits)).toString();
}

export function ExperimentTransport({ playback, ready, millisecondReplay = false }: {
  playback: Omit<CircuitPlaybackState, "seek" | "duration"> & Partial<Pick<CircuitPlaybackState, "seek" | "duration">>;
  ready: boolean; millisecondReplay?: boolean;
}) {
  const { time, duration, playing, speed, seek } = playback;
  return <section aria-label="Simulation playback" className="glass-panel flex flex-wrap items-center gap-2 rounded-2xl p-2.5">
    <Button size="sm" variant="glassSky" disabled={!ready} onClick={playing ? playback.pause : playback.run}>
      {playing ? <Pause /> : <Play />} {playing ? "Pause" : "Run"}
    </Button>
    <Button size="sm" disabled={!ready} onClick={playback.reset}><RotateCcw /> Reset</Button>
    <output className="min-w-[5.5rem] font-mono text-sm font-bold tabular-nums text-ink" data-testid="simulation-time">{millisecondReplay ? `${(time * 1000).toFixed(2)} ms` : `${time.toFixed(2)} s`}</output>
    {seek && duration !== undefined && <input type="range" min={0} max={duration} step={duration / 700 || 1} value={time}
      aria-label="Simulation timeline" className="min-w-[5rem] flex-1 accent-sky-deep" disabled={!ready} onChange={event => seek(event.target.valueAsNumber)} />}
    <select aria-label="Playback speed" value={speed} onChange={event => playback.setSpeed(Number(event.target.value))} className="rounded-lg bg-white/75 px-2 py-1 text-xs font-bold">
      <option value={.5}>0.5×</option><option value={1}>1×</option><option value={2}>2×</option>
    </select>
    {millisecondReplay && <span className="w-full text-xs text-muted-foreground">The replay slows the recorded simulation so each cycle is visible.</span>}
  </section>;
}

const SWAP_TYPES: CircuitComponentType[] = ["resistor", "bulb", "inductor", "capacitor", "switch"];

export function CircuitParametersPanel({
  controls,
  components,
  busy,
  ready,
  onChange,
  onSwap,
}: {
  controls: CircuitControl[];
  components?: readonly CircuitComponent[];
  busy: boolean;
  ready: boolean;
  onChange: (id: string, value: number) => void;
  onSwap?: (partId: string, newType: CircuitComponentType) => void;
}) {
  function apply(event: FormEvent<HTMLFormElement>, id: string) {
    event.preventDefault();
    const field = event.currentTarget.elements.namedItem("value");
    if (field instanceof HTMLInputElement && field.value.trim()) onChange(id, field.valueAsNumber);
  }
  const byId = useMemo(() => new Map((components ?? []).map(c => [c.id, c])), [components]);
  return <fieldset disabled={busy || !ready} className="space-y-4 disabled:opacity-70">
    <legend className="mb-2 font-display text-base font-extrabold text-ink">Experiment settings</legend>
    {controls.map((control, index) => {
      const comp = byId.get(control.partId);
      const swappable = comp && comp.type !== "voltage_source" && comp.type !== "ammeter" && comp.type !== "voltmeter" && onSwap;
      if (control.field === "closed") {
        const closed = control.value >= 0.5;
        return (
          <div key={control.id} className="flex items-center justify-between gap-3 rounded-xl bg-white/65 p-3">
            <div>
              <span className="text-sm font-bold text-ink">{control.label}</span>
              <p className="text-xs font-semibold text-ink/60">{closed ? "Closed — current flows" : "Open — circuit broken (0 A)"}</p>
            </div>
            <LabSwitch on={closed} label={control.label} onChange={next => onChange(control.id, next ? 1 : 0)} />
          </div>
        );
      }
      return (
        <div key={control.id} className="rounded-xl bg-white/65 p-2.5 space-y-2">
          {swappable && (
            <div className="flex items-center justify-between gap-2 text-xs">
              <span className="font-bold text-ink/70">Component ({comp.id})</span>
              <select
                aria-label={`Swap ${comp.id} component`}
                value={comp.type}
                onChange={e => onSwap(comp.id, e.target.value as CircuitComponentType)}
                className="rounded-lg border border-slate-200 bg-white px-2 py-1 text-xs font-bold text-ink"
              >
                {SWAP_TYPES.map(t => (
                  <option key={t} value={t}>{COMPONENT_NAMES[t]}</option>
                ))}
              </select>
            </div>
          )}
          <TubeSlider {...control} display={`${format(control.value)} ${control.unit}`} tone={index} onChange={value => onChange(control.id, value)} />
          <form className="mt-1 flex items-center gap-2" onSubmit={event => apply(event, control.id)}>
            <input key={control.value} name="value" type="number" required step="any" min={control.min} max={control.max}
              defaultValue={Number(control.value.toPrecision(10))} aria-label={`${control.label} value`}
              className="w-24 rounded-lg border border-slate-200 bg-white px-2 py-1 text-xs tabular-nums" />
            <span className="text-xs text-ink/65">{control.unit}</span>
            <Button type="submit" size="sm" aria-label={`Apply ${control.label.toLowerCase()}`}>Apply</Button>
          </form>
        </div>
      );
    })}
  </fieldset>;
}

export function CircuitMeasurements({ circuit, sample, highlight, onProbe }: {
  circuit: UploadedCircuit; sample?: CircuitSolution | undefined; highlight: string | null; onProbe: (id: string) => void;
}) {
  const part = circuit.graph.components.find(component => component.id === (highlight ?? circuit.probeId))
    ?? circuit.graph.components.find(component => component.id === circuit.probeId)!;
  const ammeter = circuit.graph.components.find(component => component.type === "ammeter");
  const voltmeter = circuit.graph.components.find(component => component.type === "voltmeter");
  const load = ammeter ?? circuit.graph.components.find(component => component.id !== circuit.sourceId)!;
  return <section className="space-y-2 rounded-2xl bg-white/60 p-3 text-sm" aria-label="Circuit measurements">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h3 className="font-display text-base font-extrabold text-ink" data-testid="circuit-topology">{circuit.topology}</h3>
      <label className="text-xs font-semibold">Voltage probe
        <select aria-label="Measure component" className="ml-1 max-w-40 rounded-lg border border-slate-200 bg-white p-1" value={part.id} onChange={event => onProbe(event.target.value)}>
          {circuit.graph.components.map(p => <option key={p.id} value={p.id}>{uploadedPartName(circuit, p)} ({p.id})</option>)}
        </select>
      </label>
    </div>
    <dl className="grid grid-cols-2 gap-2">
      {[
        ["Source voltage", format(sample?.branchVoltagesVolts[circuit.sourceId]), "V", "source-voltage"],
        [`${uploadedPartName(circuit, part)} voltage`, format(sample?.branchVoltagesVolts[part.id]), "V", "voltage"],
        [ammeter ? "Ammeter reading" : "Circuit current", format(sample?.branchCurrentsAmps[load.id]), "A", "current"],
        ...(voltmeter ? [["Voltmeter reading", format(sample?.branchVoltagesVolts[voltmeter.id]), "V", "voltmeter"]] : []),
        ["Instantaneous source power", format(sample && -sample.branchPowersWatts[circuit.sourceId]!), "W", "power"],
        ...(!voltmeter || circuit.impedanceOhms !== null ? [
          ["Series impedance |Z|", format(circuit.impedanceOhms), "Ω", "impedance"],
          ["Steady-state phase", format(circuit.phaseDegrees), "°", "phase"],
          ["Mean AC power", format(circuit.meanAcPowerWatts), "W", "mean-power"],
        ] : []),
        ["Solver sample", format(sample && sample.timeSeconds * 1000), "ms", "sample-time"],
      ].map(([name, value, unit, id]) => <div key={id} className="rounded-xl bg-white/70 px-2 py-1.5">
        <dt className="text-xs font-semibold text-ink/65">{name}</dt>
        <dd data-testid={`circuit-${id}`} className="font-mono text-sm font-bold tabular-nums text-ink">{value}{value !== "—" ? ` ${unit}` : ""}</dd>
      </div>)}
    </dl>
    {(ammeter || voltmeter) && <p className="text-xs text-muted-foreground">Meter readings use the polarity of their connected terminals.</p>}
    {!sample && <p className="text-xs text-muted-foreground">Run or seek to inspect a calculated sample.</p>}
  </section>;
}

export type Curve = { id: string; label: string; color: string; points: number[] };
const palette = ["#246287", "#a34776", "#a0672e", "#437c61", "#68519b", "#665340", "#69713d"];

export const ExperimentTrace = memo(function ExperimentTrace({ title, unit, times, curves, time, onSeek, xLabel, chartId }: {
  title: string; unit: string; times: number[]; curves: Curve[]; time: number; onSeek?: (time: number) => void;
  xLabel?: string; chartId?: string;
}) {
  const width = 660, height = 165, left = 72, right = 14, top = 12, bottom = 31;
  const start = xLabel ? times[0]! : 0;
  const range = times.at(-1)! - start;
  const drawing = useMemo(() => {
    let min = 0, max = 0;
    for (const line of curves) for (const value of line.points) { min = Math.min(min, value); max = Math.max(max, value); }
    if (min === max) { min = -1; max = 1; }
    const y = (value: number) => height - bottom - (height - top - bottom) * (value - min) / (max - min);
    const lines = curves.map(line => line.points.map((value, i) =>
      `${(left + (width - right - left) * (times[i]! - start) / range).toFixed(2)},${y(value).toFixed(2)}`).join(" "));
    return { y, lines, ticks: [min, min < 0 && max > 0 ? 0 : min + (max - min) / 2, max] };
  }, [curves, times, start, range]);
  const cursor = left + (width - right - left) * Math.max(0, Math.min(1, (time - start) / range));
  return <div className="rounded-xl bg-white/75 p-2 md:p-3">
    <p className="font-display text-sm font-bold text-ink">{title} <span className="text-ink/60">({unit})</span></p>
    <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label={`${title} by ${xLabel ?? "time"}`}
      data-testid={chartId ?? (unit === "A" ? "circuit-current-graph" : "circuit-voltage-graph")} className={`block w-full ${onSeek ? "cursor-crosshair" : ""}`}
      onPointerDown={onSeek && (event => {
        const box = event.currentTarget.getBoundingClientRect();
        const x = (event.clientX - box.left) / box.width * width;
        onSeek(start + Math.max(0, Math.min(1, (x - left) / (width - left - right))) * range);
      })}>
      {drawing.ticks.map(value => <g key={value}>
        <line x1={left} x2={width - right} y1={drawing.y(value)} y2={drawing.y(value)} stroke="#c9d6e1" />
        <text x={left - 6} y={drawing.y(value) + 4} textAnchor="end" fill="#45566f" fontSize="12">{format(value, 3)}</text>
      </g>)}
      {curves.map((line, index) => <polyline key={line.id} points={drawing.lines[index]} opacity={.93} fill="none" stroke={line.color} strokeWidth="2" />)}
      <line x1={cursor} x2={cursor} y1={top} y2={height - bottom} stroke="#2e455e" strokeWidth="1.2" strokeDasharray="4 3" data-testid="trace-cursor" />
      {[0, .25, .5, .75, 1].map(fraction => <text key={fraction} x={left + (width - left - right) * fraction}
        y={height - bottom + 16} textAnchor={fraction === 1 ? "end" : "middle"} fill="#45566f" fontSize="12">{format((start + fraction * range) * (xLabel ? 1 : 1000), 3)}</text>)}
      <text x={width / 2} y={height - 2} textAnchor="middle" fill="#45566f" fontSize="11">{xLabel ?? "Time (ms)"}</text>
    </svg>
    <div className="flex flex-wrap gap-x-3 gap-y-1 text-xs font-semibold text-ink/70">
      {curves.map(line => <span key={line.id} className="inline-flex items-center gap-1">
        <span style={{ backgroundColor: line.color }} className="inline-block h-0.5 w-3" />{line.label}</span>)}
    </div>
  </div>;
});

export function CircuitGraphs({ circuit, playback }: { circuit: UploadedCircuit; playback: CircuitPlaybackState }) {
  const { times, voltages, currents } = useMemo(() => {
    const list = circuit.graph.components;
    const ammeter = list.find(part => part.type === "ammeter");
    const voltmeter = list.find(part => part.type === "voltmeter");
    const load = ammeter ?? list.find(part => part.id !== circuit.sourceId)!;
    return {
      times: circuit.samples.map(point => point.timeSeconds),
      voltages: list.map((part, index) => ({ id: part.id, color: palette[index]!,
        label: part.id === circuit.sourceId ? "Source voltage" : `${uploadedPartName(circuit, part)} voltage`,
        points: circuit.samples.map(point => point.branchVoltagesVolts[part.id]!) })),
      currents: [
        { id: load.id, label: ammeter ? "Ammeter current" : "Series current", color: "#a34776",
          points: circuit.samples.map(point => point.branchCurrentsAmps[load.id]!) },
        ...(voltmeter ? [{ id: voltmeter.id, label: "Voltmeter branch current", color: "#68519b",
          points: circuit.samples.map(point => point.branchCurrentsAmps[voltmeter.id]!) }] : []),
      ],
    };
  }, [circuit]);
  return <section className="glass-panel space-y-2 rounded-2xl p-3" aria-label="Circuit graphs">
    <h3 className="font-display text-base font-extrabold text-ink">Waveforms</h3>
    <ExperimentTrace title="Source and component voltage" unit="V" times={times} curves={voltages} time={playback.time} onSeek={playback.seek} />
    <ExperimentTrace title="Circuit current" unit="A" times={times} curves={currents} time={playback.time} onSeek={playback.seek} />
    <p className="text-xs text-muted-foreground">Click a graph or move the timeline to inspect the same instant in both traces and the 3D circuit.</p>
  </section>;
}

export function circuitExplanation(circuit: UploadedCircuit) {
  const types = new Set(circuit.graph.components.map(part => part.type));
  if (types.has("voltmeter")) return {
    equations: ["Σ I = 0 at each junction", "V = V(p) − V(n)", "Iᵥ = 0", "Vₐ = 0"],
    summary: "The ideal ammeter measures current in the main path. The ideal voltmeter reads the potential difference across its two leads without drawing current.",
  };
  const ac = circuit.phaseDegrees !== null;
  const equations = ["Vₛ = sum of series voltage drops"];
  if (types.has("resistor")) equations.push("Vᵣ = R I");
  if (types.has("bulb")) equations.push("V_bulb = R_bulb I,  P = I² R_bulb");
  if (types.has("inductor")) equations.push("Vₗ = L dI/dt");
  if (types.has("capacitor")) equations.push("I = C dV꜀/dt");
  if (ac) {
    const term = types.has("inductor") ? types.has("capacitor") ? "ωL − 1/(ωC)" : "ωL"
      : types.has("capacitor") ? "−1/(ωC)" : "0";
    equations.push(`|Z| = √(R² + (${term || "0"})²), ω = 2πf`);
  }
  const phase = circuit.phaseDegrees;
  const open = circuit.graph.components.some(part => part.type === "switch" && !part.parameters.closed);
  const summary = open ? "The open switch breaks the current path. The solver shows zero series current."
    : phase === null ? "Follow how voltage and current change over time."
    : phase > .01 ? `Current lags the source voltage by ${format(phase, 3)}° in steady state.`
    : phase < -.01 ? `Current leads the source voltage by ${format(-phase, 3)}° in steady state.`
    : "Current and source voltage are in phase in steady state.";
  return { equations, summary };
}

export function circuitNarration(type: CircuitComponentType): string {
  switch (type) {
    case "resistor": return "The resistor limits current and dissipates energy.";
    case "bulb": return "The glass light bulb glows bright yellow with power P = I²R when the switch is closed and turns off when open.";
    case "inductor": return "The inductor stores energy in a magnetic field and opposes changes in current.";
    case "capacitor": return "The capacitor stores electric charge and opposes changes in voltage.";
    case "voltage_source": return "The voltage source drives the circuit.";
    case "switch": return "The switch opens or closes the current path.";
    case "ammeter": return "The ideal ammeter measures current through this branch with zero voltage drop.";
    case "voltmeter": return "The ideal voltmeter measures the voltage between its leads and draws zero current.";
  }
}
