export type ExperimentId = 'pendulum' | 'indicator' | 'neuron';
export interface PendulumParams { length: number; mass: number; gravity: number; angle: number; damping: number; initialVelocity: number; }
export interface Addition { reagent: 'acid' | 'base'; volume: number; concentration: number; }
export interface IndicatorParams { initialVolume: number; initialConcentration: number; additions: Addition[]; }
export interface NeuronParams { stimulus: number; myelinated: boolean; paired: boolean; interval: number; stimulusDuration: number; stimulusPosition: number; }
export type Parameters = PendulumParams | IndicatorParams | NeuronParams;
export interface Point {
  t: number;
  value: number;
  secondary: number;
  kinetic?: number;
  potential?: number;
  energy?: number;
  comparison?: number;
  state?: number[];
  recoveryState?: number[];
  hydrogen?: number;
  hydroxide?: number;
  volume?: number;
  fraction?: number;
  acidMmol?: number;
  baseMmol?: number;
}
export interface Simulation {
  experiment: ExperimentId;
  parameters: Parameters;
  series: Point[];
  summary: Record<string, number | string | boolean | null>;
  engine: string;
}
export const defaults = {
  pendulum: { length: 1.5, mass: 1, gravity: 9.81, angle: 35, damping: 0.025, initialVelocity: 0 } as PendulumParams,
  indicator: { initialVolume: 25, initialConcentration: 0.01, additions: [] } as IndicatorParams,
  neuron: { stimulus: 1.8, myelinated: true, paired: false, interval: 8, stimulusDuration: 2, stimulusPosition: 0 } as NeuronParams,
};
