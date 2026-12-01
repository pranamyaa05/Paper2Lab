import { create } from 'zustand';
import { defaults, type ExperimentId, type Parameters, type Simulation, type Point } from './science/types';
import { simulate } from './science/models';
import { validParameters, normalizeParameters } from './science/validation';
import type { LabAction } from './labState';
import { sampleAt } from './science/sampling';
export interface Snapshot { id: string; experiment: ExperimentId; name: string; parameters: Parameters; result: Simulation; created: string; actions?: LabAction[]; cursor?: number; probe?: number; state?:Point; modelVersion?:string; indicatorPresent?:boolean; }
interface LabStore {
  snapshots: Snapshot[];
  save: (experiment: ExperimentId, result: Simulation, actions?: LabAction[], cursor?: number, probe?: number, indicatorPresent?: boolean) => void;
  remove: (id: string) => void;
}
function restore(): Snapshot[] {
  try {
    const parsed = JSON.parse(localStorage.getItem('paper2lab-notebook') || '[]');
    return Array.isArray(parsed) ? parsed.filter(s => s && typeof s.id === 'string' && typeof s.name === 'string' && typeof s.created === 'string' && s.experiment in defaults).slice(0, 9).map(s => { const parameters=normalizeParameters(s.experiment,s.parameters); return { ...s, parameters, actions:Array.isArray(s.actions) ? s.actions.filter((a:LabAction) => a && validParameters(s.experiment,normalizeParameters(s.experiment,a.parameters))).slice(0,40) : [], result:simulate(s.experiment,parameters) }; }) : [];
  } catch { return []; }
}
export const useLabStore = create<LabStore>((set) => ({
  snapshots: restore(),
  save: (experiment, result, actions=[], cursor=0, probe=0, indicatorPresent=true) => set(state => {
    const snapshots = [{ id: crypto.randomUUID(), experiment, name: `Run ${state.snapshots.filter(s => s.experiment === experiment).length + 1}`, parameters: structuredClone(result.parameters), result: structuredClone(result), created: new Date().toISOString(), actions:structuredClone(actions), cursor, probe, state:sampleAt(result,cursor), modelVersion:'lab-v2', indicatorPresent }, ...state.snapshots].slice(0, 9);
    try { localStorage.setItem('paper2lab-notebook', JSON.stringify(snapshots.map(({ result: _, ...metadata }) => metadata))); } catch { /* Session notebook still works when storage is unavailable. */ }
    return { snapshots };
  }),
  remove: id => set(state => {
    const snapshots = state.snapshots.filter(s => s.id !== id);
    try { localStorage.setItem('paper2lab-notebook', JSON.stringify(snapshots.map(({ result: _, ...metadata }) => metadata))); } catch { /* Session only. */ }
    return { snapshots };
  }),
}));
