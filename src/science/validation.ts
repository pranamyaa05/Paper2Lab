import { defaults, type ExperimentId, type Parameters } from './types';
const finite = (v: unknown, min: number, max: number) => typeof v === 'number' && Number.isFinite(v) && v >= min && v <= max;
export function validParameters(id: ExperimentId, p: unknown): p is Parameters {
  if (!p || typeof p !== 'object') return false;
  const v = p as Record<string, unknown>;
  if (id === 'pendulum') return finite(v.length, .3, 3) && finite(v.mass, .1, 5) && finite(v.gravity, 1, 25) && finite(v.angle, -85, 85) && finite(v.damping, 0, .5) && finite(v.initialVelocity, -2, 2);
  if (id === 'neuron') return finite(v.stimulus, 0, 3) && typeof v.myelinated === 'boolean' && typeof v.paired === 'boolean' && finite(v.interval, 2, 45) && finite(v.stimulusDuration, .25, 5) && finite(v.stimulusPosition, 0, 21) && Number.isInteger(v.stimulusPosition) && (!v.paired || Number(v.interval) >= Number(v.stimulusDuration));
  if (id !== 'indicator' || !finite(v.initialVolume, 10, 100) || !finite(v.initialConcentration, .0001, .01) || !Array.isArray(v.additions) || v.additions.length > 200) return false;
  return v.additions.every(a => a && ['acid','base'].includes(a.reagent) && finite(a.volume, .01, 50) && finite(a.concentration, .0001, .01)) && Number(v.initialVolume) + v.additions.reduce((s,a) => s + a.volume, 0) <= 250;
}
export function normalizeParameters(id: ExperimentId, value: unknown): Parameters {
  const parameters = { ...structuredClone(defaults[id]), ...(value && typeof value === 'object' ? value : {}) };
  return validParameters(id, parameters) ? parameters : structuredClone(defaults[id]);
}
