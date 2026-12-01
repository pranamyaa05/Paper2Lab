import type { ExperimentId } from './types';
export interface Experiment {
  id: ExperimentId; subject: string; title: string; subtitle: string; description: string;
  color: string; tag: string; equation: string; assumptions: string[]; challenge: string;
  question: string; answers: string[]; correct: number; explanation: string;
  presets: { name: string; values: Record<string, number | boolean> }[];
  source: { label: string; url: string };
}
export const experiments: Experiment[] = [
  {
    id: 'pendulum', subject: 'Physics', title: 'The rhythm of gravity', subtitle: 'Nonlinear pendulum',
    description: 'Find out what really makes a pendulum tick. Change gravity, stretch the string, and follow the energy.',
    color: '#e5b36b', tag: 'Motion & energy', equation: 'θ̈ = −(g / L) sin θ − bθ̇',
    assumptions: ['Point mass; ideal massless rigid suspension and fixed pivot. Slack-string dynamics and apparatus collisions are not modeled.', 'Linear angular damping b (s⁻¹); uniform gravitational field.', '24 seconds integrated numerically. The small-angle curve is undamped and includes the initial angular velocity.', 'Period is measured between the first two downward zero crossings; large damping or complete rotations can prevent an oscillation-period measurement.'],
    challenge: 'Try the Moon preset. Can you explain why the same pendulum takes longer to swing?',
    question: 'Double the bob’s mass. What happens to its period?', answers: ['It stays the same', 'It doubles', 'It halves'], correct: 0,
    explanation: 'Mass cancels from the equation of motion. It changes energy, but not the ideal pendulum’s period.',
    presets: [{ name: 'Earth', values: { gravity: 9.81 } }, { name: 'Moon', values: { gravity: 1.62 } }, { name: 'Jupiter', values: { gravity: 24.79 } }, { name: 'Large angle', values: { angle: 75, damping: 0 } }],
    source: { label: 'OpenStax · Pendulums', url: 'https://openstax.org/books/university-physics-volume-1/pages/15-4-pendulums' },
  },
  {
    id: 'indicator', subject: 'Chemistry', title: 'A drop changes everything', subtitle: 'Phenolphthalein titration',
    description: 'Turn an invisible reaction into visible evidence. Add precise drops, find the endpoint, and reverse the color.',
    color: '#e691b3', tag: 'Reactions & equilibrium', equation: '[H⁺] − [OH⁻] = (nHCl − nNaOH) / V',
    assumptions: ['Fully dissociated HCl and NaOH; additive volumes; instantaneous uniform mixing at 25 °C.', 'Kw = 10⁻¹⁴. Water autoionization is included at equivalence.', 'Dilute 0.0001–0.01 mol/L reagents only. Activity corrections, heat and CO₂ are omitted.', 'Trace indicator; illustrative pink fraction with apparent pKa 9.4. Color intensity is not a calibrated absorbance. High-pH fading is outside this range.'],
    challenge: 'Use 24 mL base, then 0.05 mL steps near 25 mL. Can you find the first persistent pink?',
    question: 'At exact HCl–NaOH equivalence, what color is phenolphthalein?', answers: ['Colorless', 'Bright pink', 'Blue'], correct: 0,
    explanation: 'At 25 °C, equal strong-acid and strong-base amounts give pH 7. Phenolphthalein becomes visibly pink only in the alkaline transition range.',
    presets: [], source: { label: 'NIH · Phenolphthalein properties', url: 'https://pubchem.ncbi.nlm.nih.gov/compound/Phenolphthalein' },
  },
  {
    id: 'neuron', subject: 'Neuroscience', title: 'An idea in motion', subtitle: 'Excitable neuron cable',
    description: 'Cross the firing threshold. Watch an impulse emerge, propagate through the axon, and recover for the next signal.',
    color: '#a0b2ec', tag: 'Signals & systems', equation: 'u̇ = u − u³/3 − v + I + DΔu; v̇ = (u + 0.7 − 0.8v) / 12.5',
    assumptions: ['24 coupled FitzHugh–Nagumo compartments with sealed ends. An adjustable current pulse starts at t = 5 in three adjacent compartments at the selected location.', 'u and v, current and time are dimensionless model units; these are not measured millivolts or milliseconds.', 'Myelin is represented only by increased effective coupling (D = 1.5 vs 0.5). This is not a biophysical model of saltatory conduction.', 'Geometry, dendrites and synapse are illustrative. Recovery emerges from v; no detailed ion channels, neurotransmitters or human conduction speeds are modeled.'],
    challenge: 'Compare weak and strong pulses. Then send a second pulse during recovery and see whether it fires.',
    question: 'A second pulse arrives during recovery. What should you expect?', answers: ['Firing may be suppressed', 'Always two identical spikes', 'The signal moves backward'], correct: 0,
    explanation: 'The slow recovery variable temporarily opposes excitation. The result depends on pulse strength and spacing; the simulation computes it.',
    presets: [{ name: 'Below threshold', values: { stimulus: 0.15, paired: false } }, { name: 'Single impulse', values: { stimulus: 1.8, paired: false } }, { name: 'Recovery test', values: { stimulus: 1.8, paired: true, interval: 8 } }],
    source: { label: 'FitzHugh & Izhikevich · Model reference', url: 'https://www.scholarpedia.org/article/FitzHugh-Nagumo_model' },
  },
];
export const experimentById = (id: ExperimentId) => experiments.find(e => e.id === id)!;
