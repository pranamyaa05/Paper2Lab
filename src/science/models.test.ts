import { describe, expect, it } from 'vitest';
import { indicator, neuron, pendulum, phFromExcess, REST } from './models';
import { defaults } from './types';

describe('nonlinear pendulum', () => {
  it('matches the independent small-angle period reference', () => {
    const r = pendulum({ ...defaults.pendulum, length: 1, angle: 1, damping: 0 });
    expect(r.summary.measuredPeriod).toBeCloseTo(2 * Math.PI / Math.sqrt(9.81), 4);
  });
  it('conserves energy without damping and dissipates with damping', () => {
    const r = pendulum({ ...defaults.pendulum, damping: 0 });
    const energy = r.series.map(p => p.energy!);
    expect(Math.max(...energy) - Math.min(...energy)).toBeLessThan(1e-6);
    const d = pendulum({ ...defaults.pendulum, damping: 0.2 });
    expect(Number(d.summary.finalEnergy)).toBeLessThan(Number(d.summary.initialEnergy) * .02);
  });
  it('mass changes energy but not period', () => {
    const a = pendulum(defaults.pendulum), b = pendulum({ ...defaults.pendulum, mass: 4 });
    expect(a.summary.measuredPeriod).toBe(b.summary.measuredPeriod);
    expect(b.summary.initialEnergy).toBeCloseTo(4 * Number(a.summary.initialEnergy), 8);
  });
  it('handles a stationary pendulum', () => {
    const r = pendulum({ ...defaults.pendulum, angle: 0 });
    expect(r.summary.measuredPeriod).toBeNull();
    expect(r.series.every(p => p.value === 0 && p.energy === 0)).toBe(true);
  });
});

describe('indicator charge balance', () => {
  it('includes autoionization and is symmetric about pH 7', () => {
    expect(phFromExcess(0)).toBe(7);
    expect(phFromExcess(.01)).toBeCloseTo(2, 8);
    expect(phFromExcess(-.01)).toBeCloseTo(12, 8);
    expect(phFromExcess(1e-10) + phFromExcess(-1e-10)).toBeCloseTo(14, 12);
  });
  it('is colorless at equivalence and conserves volume and amount', () => {
    const r = indicator({ ...defaults.indicator, additions: [{ reagent:'base',volume:25,concentration:.01 }] });
    expect(r.summary.ph).toBe(7); expect(r.summary.volume).toBe(50); expect(r.summary.color).toBe('Colorless');
    expect(r.summary.acidMmol).toBe(.25); expect(r.summary.baseMmol).toBe(.25);
  });
  it('turns pink with slight excess base and reverses with acid', () => {
    const additions = [{ reagent:'base' as const,volume:25.05,concentration:.01 }];
    const pink = indicator({ ...defaults.indicator, additions });
    expect(pink.summary.color).toBe('Pale pink');
    const reversed = indicator({ ...defaults.indicator, additions:[...additions,{ reagent:'acid',volume:.1,concentration:.01 }] });
    expect(reversed.summary.color).toBe('Colorless');
    expect(reversed.series[1].volume).toBeCloseTo(50.05);
  });
});

describe('excitable cable', () => {
  it('stays at equilibrium without stimulation', () => {
    const r = neuron({ ...defaults.neuron, stimulus:0 });
    expect(Math.max(...r.series.map(p => Math.abs(p.value - REST)))).toBeLessThan(1e-8);
  });
  it('distinguishes weak pulses and propagating excitation', () => {
    const weak = neuron({ ...defaults.neuron, stimulus:.15 }), strong = neuron(defaults.neuron);
    expect(weak.summary.spikes).toBe(0); expect(weak.summary.propagated).toBe(false);
    expect(strong.summary.spikes).toBe(1); expect(strong.summary.propagated).toBe(true);
    const arrivals = Array.from({length:21},(_,i) => strong.series.find(p => p.state![i+3] > 0)!.t);
    expect(arrivals.every((t,i) => i === 0 || t > arrivals[i-1])).toBe(true);
  });
  it('demonstrates recovery and coupling-dependent transit', () => {
    expect(neuron({ ...defaults.neuron, paired:true,interval:8 }).summary.spikes).toBe(1);
    expect(neuron({ ...defaults.neuron, paired:true,interval:40 }).summary.spikes).toBe(2);
    const fast = neuron(defaults.neuron), slow = neuron({ ...defaults.neuron, myelinated:false });
    expect(Number(slow.summary.transit)).toBeGreaterThan(Number(fast.summary.transit));
  });
});
