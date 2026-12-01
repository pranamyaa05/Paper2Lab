import { expect, it } from 'vitest';
import * as THREE from 'three';
import { defaults } from './types';
import { indicator, pendulum, neuron } from './models';
import { atProbe, sampleAt } from './sampling';
import { angleFromPoint } from '../components/lab/interactionMath';
import { overBeaker } from '../labState';
it('uses signed angle and angular velocity as initial conditions, conserving energy',()=>{
  const p={...defaults.pendulum,angle:-35,initialVelocity:.7,damping:0};const r=pendulum(p);
  expect(r.series[0].value).toBeCloseTo(-35);expect(r.series[0].secondary).toBe(.7);
  expect(Number(r.summary.initialEnergy)).toBeCloseTo(.5*p.mass*p.length**2*.7**2+p.mass*p.gravity*p.length*(1-Math.cos(-35*Math.PI/180)),8);
  expect(Math.abs(Number(r.summary.finalEnergy)-Number(r.summary.initialEnergy))).toBeLessThan(1e-6);
});
it('includes a downward crossing at the initial instant, matching the SciPy event convention',()=>{
  const r=pendulum({...defaults.pendulum,angle:0,initialVelocity:-.7,damping:.1});
  const first=r.series.findIndex((row,i)=>i>0&&r.series[i-1].value>0&&row.value<=0);
  const a=r.series[first-1],b=r.series[first],crossing=a.t+(b.t-a.t)*a.value/(a.value-b.value);
  expect(Number(r.summary.measuredPeriod)).toBeCloseTo(crossing,3);
});
it('interpolates a trajectory without recomputing it and reads a spatial probe',()=>{
  const r=pendulum(defaults.pendulum),point=sampleAt(r,.02);
  expect(point.value).toBeCloseTo((r.series[0].value+r.series[1].value)/2,10);
  expect(sampleAt(r,-10).t).toBe(0);expect(sampleAt(r,999).t).toBe(24);
  const n=neuron({...defaults.neuron,stimulusPosition:12,stimulusDuration:2.125});
  const p=sampleAt(n,15.05),probe=atProbe(p,9);
  expect(probe.value).toBe(p.state![9]);expect(probe.secondary).toBe(p.recoveryState![9]);
  expect(n.summary.propagated).toBe(true);
});
it('handles stimulus duration in the differential equation',()=>{
  expect(neuron({...defaults.neuron,stimulus:1,stimulusDuration:.25}).summary.spikes).toBe(0);
  expect(Number(neuron({...defaults.neuron,stimulus:1,stimulusDuration:3}).summary.spikes)).toBeGreaterThan(0);
});
it('replays discrete titration amounts without interpolating unperformed doses',()=>{
  const r=indicator({...defaults.indicator,additions:[{reagent:'base',volume:25,concentration:.01},{reagent:'base',volume:.05,concentration:.01}]});
  expect(sampleAt(r,1).value).toBe(7);
  expect(sampleAt(r,2).hydrogen!*sampleAt(r,2).hydroxide!).toBeCloseTo(1e-14,20);
});
it('maps a ray-plane grab into a bounded scientific release angle and checks dosing alignment',()=>{
  expect(angleFromPoint(new THREE.Vector3(1,.75,0))).toBeCloseTo(45);
  expect(angleFromPoint(new THREE.Vector3(-1,.75,0))).toBeCloseTo(-45);
  expect(angleFromPoint(new THREE.Vector3(1,2,0))).toBe(85);
  expect(overBeaker([0,2.5,0])).toBe(true);
  expect(overBeaker([1.4,2.5,0])).toBe(false);
  expect(overBeaker([0,1.5,0])).toBe(false);
});
