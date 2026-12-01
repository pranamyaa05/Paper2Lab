import { expect, it } from 'vitest';
import fixtures from './reference-fixtures.json';
import { simulate } from './models';
import type { ExperimentId, Parameters } from './types';
it('browser fallback agrees with independently integrated SciPy/Python reference cases', () => {
  for (const fixture of fixtures) {
    const result = simulate(fixture.experiment as ExperimentId, fixture.parameters as unknown as Parameters);
    for (const sample of fixture.samples) {
      const actual = result.series.reduce((a,b) => Math.abs(a.t-sample.t) < Math.abs(b.t-sample.t) ? a : b);
      expect(actual.value).toBeCloseTo(sample.value, fixture.experiment === 'neuron' ? 1 : 4);
      if ('state' in sample && sample.state && actual.state) for (let i=0;i<24;i++) expect(actual.state[i]).toBeCloseTo(sample.state[i],1);
    }
    if (fixture.experiment === 'neuron') {
      expect(result.summary.spikes).toBe(fixture.summary.spikes);
      expect(result.summary.propagated).toBe(fixture.summary.propagated);
      expect(Number(result.summary.transit)).toBeCloseTo(Number(fixture.summary.transit),0);
    }
  }
});
