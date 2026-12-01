import { create } from 'zustand';
import type { Addition, Parameters, Point } from './science/types';
export type XYZ = [number, number, number];
export interface LabAction { id: string; kind: 'initial' | 'parameters' | 'dose' | 'release' | 'stimulus' | 'inspect' | 'apparatus'; description: string; parameters: Parameters; time: number; at: string; probe: number; state?:Point; engine?:string; tool?:{position:XYZ;contents:Addition|null;reagent:Addition['reagent'];concentration:number;dose:number;indicatorPresent?:boolean}; }
interface Apparatus {
  reagent: Addition['reagent']; concentration: number; dose: number; position: XYZ;
  contents: Addition | null; selected: string; probe: number; indicatorPresent: boolean;
  configure: (change: Partial<Pick<Apparatus,'reagent'|'concentration'|'dose'>>) => void;
  move: (position: XYZ) => void; fill: () => void; empty: () => void;
  setIndicator: (present: boolean) => void;
  select: (name: string) => void; setProbe: (probe: number) => void; reset: () => void;
}
const initial = { reagent: 'base' as const, concentration: .01, dose: 1, position: [1.45,2.45,0] as XYZ, contents: null, selected: '', probe: 0, indicatorPresent: true };
export const useApparatus = create<Apparatus>((set,get) => ({
  ...initial,
  configure: change => set({ ...change, contents: null }), move: position => set({position}),
  fill: () => { const s=get(); set({contents:{reagent:s.reagent,volume:s.dose,concentration:s.concentration},selected:'Pipette'}); },
  empty: () => set({contents:null}), select: selected => set({selected}),
  setIndicator: indicatorPresent => set({indicatorPresent}),
  setProbe: probe => set({probe:Math.max(0,Math.min(23,Math.round(probe))),selected:`AxonSegment_${String(Math.round(probe)).padStart(2,'0')}`}),
  reset: () => set({ ...initial, position: [...initial.position] }),
}));
export function overBeaker(position: XYZ) { return Math.abs(position[0]) <= .62 && Math.abs(position[2]) < .55 && position[1] >= 2.22 && position[1] <= 3.35; }
export const anatomy: Record<string,{title:string; description:string; position:XYZ}> = {
  Dendrites:{title:'Dendrites',description:'Branching inputs receive signals. Here the branches are anatomical context; dendritic integration is not modeled.',position:[-3.5,.5,0]},
  Soma:{title:'Cell body',description:'The soma supports the neuron. The simulated excitable cable begins at the axon; the soma geometry has no independent membrane model.',position:[-2.65,0,0]},
  AxonHillock:{title:'Axon hillock',description:'The default stimulus acts on the first three axon compartments. You can move this model electrode along the cable.',position:[-1.9,0,0]},
  Myelin:{title:'Myelin sheath',description:'Insulating sheath in anatomy. This reduced model represents its effect only through a larger coupling coefficient, not detailed saltatory conduction.',position:[.5,0,0]},
  NodeOfRanvier:{title:'Node of Ranvier',description:'An exposed gap between myelin internodes. The continuous axon carries the computed FHN state here. These enlarged anatomical gaps do not introduce special ion channels or a saltatory conduction model.',position:[.2,.1,0]},
  Terminal:{title:'Axon terminals',description:'The distal cable potential is computed. Synaptic vesicles and the receiving membrane are illustrative; neurotransmitter chemistry is not simulated.',position:[4.08,.83,0]},
};
