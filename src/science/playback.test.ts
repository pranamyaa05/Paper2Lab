import { expect, it } from 'vitest';
import { frameDelta, neuronPhase } from './playback';
import { REST } from './models';
it('never advances to negative time on a first animation frame', () => {
  expect(frameDelta(100, 100.6, 1)).toBe(0);
  expect(frameDelta(200, 100, 2)).toBe(.2);
  expect(frameDelta(10000, 100, 1)).toBe(.1);
});
it('labels computed resting, rising, falling, and recovering states', () => {
  const resting = {t:0,value:REST,secondary:(REST+.7)/.8};
  expect(neuronPhase(resting)).toBe('Resting');
  expect(neuronPhase({t:6,value:1,secondary:0},resting)).toBe('Depolarization');
  expect(neuronPhase({t:7,value:.8,secondary:.2},{t:6,value:1,secondary:0})).toBe('Repolarization');
  expect(neuronPhase({t:20,value:-2,secondary:.8})).toBe('Recovery');
});
