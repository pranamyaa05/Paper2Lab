import { defaults, type ExperimentId, type Parameters, type PendulumParams, type IndicatorParams, type NeuronParams, type Simulation, type Point } from './types';

export function rk4(y: number[], t: number, h: number, f: (t: number, y: number[]) => number[]): number[] {
  const a = f(t, y), b = f(t + h / 2, y.map((v, i) => v + h * a[i] / 2));
  const c = f(t + h / 2, y.map((v, i) => v + h * b[i] / 2));
  const d = f(t + h, y.map((v, i) => v + h * c[i]));
  return y.map((v, i) => v + h * (a[i] + 2 * b[i] + 2 * c[i] + d[i]) / 6);
}

export function pendulum(p: PendulumParams): Simulation {
  const { length: L, mass: m, gravity: g, damping: b } = p;
  const theta0 = p.angle * Math.PI / 180, h = 0.01;
  const T0 = 2 * Math.PI * Math.sqrt(L / g);
  const series: Point[] = [], crossings: number[] = theta0 === 0 && (p.initialVelocity ?? 0) < 0 ? [0] : [];
  let y = [theta0, p.initialVelocity ?? 0], previous = theta0, previousT = 0;
  for (let i = 0; i <= 2400; i++) {
    const t = i * h, [theta, omega] = y;
    const kinetic = 0.5 * m * L * L * omega * omega, potential = m * g * L * (1 - Math.cos(theta));
    if (previous > 0 && theta <= 0) crossings.push(previousT + (t - previousT) * previous / (previous - theta));
    if (i % 4 === 0) series.push({ t, value: theta * 180 / Math.PI, secondary: omega, kinetic, potential, energy: kinetic + potential, comparison: (theta0 * Math.cos(Math.sqrt(g / L) * t) + (p.initialVelocity ?? 0) / Math.sqrt(g / L) * Math.sin(Math.sqrt(g / L) * t)) * 180 / Math.PI });
    previous = theta; previousT = t;
    y = rk4(y, t, h, (_, [a, w]) => [w, -g / L * Math.sin(a) - b * w]);
  }
  const period = crossings.length >= 2 ? crossings[1] - crossings[0] : null;
  const initialEnergy = series[0].energy!;
  return { experiment: 'pendulum', parameters: p, series, engine: 'Browser · RK4', summary: { smallAnglePeriod: T0, measuredPeriod: period, initialEnergy, finalEnergy: series.at(-1)!.energy!, periodDifference: period ? (period / T0 - 1) * 100 : null } };
}

export function phFromExcess(excess: number): number {
  // Stable positive root of [H+]² - excess[H+] - Kw = 0, including equivalence.
  const root = Math.sqrt(excess * excess + 4e-14);
  const hydrogen = excess >= 0 ? (excess + root) / 2 : 2e-14 / (root - excess);
  return -Math.log10(hydrogen);
}
export function indicator(p: IndicatorParams): Simulation {
  let volume = p.initialVolume, acid = p.initialVolume / 1000 * p.initialConcentration, base = 0;
  const series: Point[] = [];
  function record(t: number) {
    const ph = phFromExcess((acid - base) / (volume / 1000));
    const fraction = 1 / (1 + Math.pow(10, 9.4 - ph));
    series.push({ t, value: ph, secondary: (base - acid) * 1000, volume, fraction, acidMmol: acid * 1000, baseMmol: base * 1000, hydrogen: 10 ** -ph, hydroxide: 10 ** (ph - 14) });
  }
  record(0);
  for (const a of p.additions) {
    volume += a.volume;
    if (a.reagent === 'acid') acid += a.volume / 1000 * a.concentration;
    else base += a.volume / 1000 * a.concentration;
    record(volume - p.initialVolume);
  }
  const last = series.at(-1)!;
  return { experiment: 'indicator', parameters: p, series, engine: 'Browser · charge balance', summary: { ph: last.value, volume, acidMmol: acid * 1000, baseMmol: base * 1000, hydrogen: last.hydrogen!, hydroxide: last.hydroxide!, fraction: last.fraction!, color: last.value < 8.2 ? 'Colorless' : last.value < 10 ? 'Pale pink' : 'Pink', excessMmol: (base - acid) * 1000 } };
}

export const REST = -1.199408035244035;
export function neuron(p: NeuronParams): Simulation {
  const n = 24, h = 0.025, D = p.myelinated ? 1.5 : 0.5;
  const duration = p.stimulusDuration ?? 2, origin = p.stimulusPosition ?? 0;
  const edges = [5, 5 + duration, ...(p.paired ? [5 + p.interval, 5 + p.interval + duration] : [])];
  let y = [...Array(n).fill(REST), ...Array(n).fill((REST + 0.7) / 0.8)];
  const series: Point[] = [], arrivals: (number | null)[] = Array(n).fill(null);
  let spikes = 0, prev = REST;
  let current = 0;
  const f = (_: number, z: number[]) => {
    const dy = new Array(2 * n);
    for (let i = 0; i < n; i++) {
      const u = z[i], v = z[n + i];
      const lap = z[Math.max(0, i - 1)] + z[Math.min(n - 1, i + 1)] - 2 * u;
      dy[i] = u - u * u * u / 3 - v + D * lap + (i >= origin && i < origin + 3 ? current : 0);
      dy[n + i] = (u + 0.7 - 0.8 * v) / 12.5;
    }
    return dy;
  };
  for (let k = 0; k <= 4000; k++) {
    const t = k * h;
    for (let j = 0; j < n; j++) if (y[j] > 0 && arrivals[j] === null) arrivals[j] = t;
    if (prev <= 0 && y[origin] > 0) spikes++;
    prev = y[origin];
    if (k % 4 === 0) series.push({ t, value: y[origin], secondary: y[n + origin], comparison: y[n - 1], state: y.slice(0, n), recoveryState: y.slice(n) });
    const stops = [...edges.filter(edge => edge > t + 1e-10 && edge < t + h - 1e-10), t + h].sort((a,b) => a-b);
    let start = t;
    for (const end of stops) {
      const middle = (start + end) / 2;
      current = ((middle >= 5 && middle < 5 + duration) || (p.paired && middle >= 5 + p.interval && middle < 5 + p.interval + duration)) ? p.stimulus : 0;
      y = rk4(y, start, end - start, f); start = end;
    }
  }
  const terminal = arrivals[n - 1], first = arrivals[origin];
  return { experiment: 'neuron', parameters: p, series, engine: 'Browser · RK4 cable', summary: { spikes, propagated: terminal !== null, arrival: terminal, transit: terminal !== null && first !== null ? terminal - first : null, coupling: D, peak: Math.max(...series.map(d => d.value)), resting: REST, compartments: n } };
}

export function simulate(id: ExperimentId, p: Parameters = defaults[id]): Simulation {
  if (id === 'pendulum') return pendulum(p as PendulumParams);
  if (id === 'indicator') return indicator(p as IndicatorParams);
  return neuron(p as NeuronParams);
}
