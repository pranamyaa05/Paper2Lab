import { REST } from './models';
import type { Point } from './types';
export function frameDelta(now: number, previous: number, speed: number): number {
  return Math.max(0, Math.min((now - previous) / 1000, 0.1)) * speed;
}
export function neuronPhase(point: Point, previous?: Point): string {
  const restingV = (REST + 0.7) / 0.8;
  if (Math.abs(point.value - REST) < 0.08 && Math.abs(point.secondary - restingV) < 0.08) return 'Resting';
  if (point.value > 0) return previous && point.value < previous.value ? 'Repolarization' : 'Depolarization';
  if (point.value < REST - 0.08 || point.secondary > restingV + .15) return 'Recovery';
  return 'Subthreshold response';
}
