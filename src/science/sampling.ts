import type { Point, Simulation } from './types';
export function sampleAt(result: Simulation, time: number): Point {
  const rows = result.series;
  if (result.experiment === 'indicator') return rows[Math.max(0, Math.min(rows.length - 1, Math.round(time)))];
  const t = Math.max(rows[0].t, Math.min(rows.at(-1)!.t, Number.isFinite(time) ? time : 0));
  let low = 0, high = rows.length - 1;
  while (low + 1 < high) { const mid = (low + high) >> 1; if (rows[mid].t <= t) low = mid; else high = mid; }
  const a = rows[low], b = rows[high], f = b.t === a.t ? 0 : (t - a.t) / (b.t - a.t);
  const out: Point = { ...a, t };
  for (const key of ['value','secondary','kinetic','potential','energy','comparison'] as const) {
    if (typeof a[key] === 'number' && typeof b[key] === 'number') out[key] = a[key]! + (b[key]! - a[key]!) * f;
  }
  if (a.state && b.state) out.state = a.state.map((v,i) => v + (b.state![i]-v)*f);
  if (a.recoveryState && b.recoveryState) out.recoveryState = a.recoveryState.map((v,i) => v + (b.recoveryState![i]-v)*f);
  return out;
}
export function atProbe(point: Point, probe: number): Point {
  return point.state ? { ...point, value: point.state[probe], secondary: point.recoveryState?.[probe] ?? point.secondary } : point;
}
