import { expect, it } from 'vitest';
import * as THREE from 'three';
import { activityAt, axonLength, axonPath, axonPoint, nearestAxonArc, neuronWorld } from './neuronGeometry';

it('uses a curved axon with arc-length spacing independent of 24 compartments',()=>{
  expect(axonPath).toHaveLength(257);
  expect(axonPoint(0).toArray()).toEqual([-1.82,-.03,0]);
  expect(axonPoint(1).distanceTo(new THREE.Vector3(2.9,.16,0))).toBeLessThan(1e-6);
  expect(axonLength).toBeCloseTo(5.182524136751072,6);
  const steps=axonPath.slice(1).map((p,i)=>p.distanceTo(axonPath[i]));
  expect(Math.max(...steps)/Math.min(...steps)).toBeLessThan(1.01);
  expect(Math.abs(axonPoint(.5).y)).toBeGreaterThan(.05);
});
it('raycast locations map back to the same curved cable coordinate, including myelin surface offsets',()=>{
  for(const s of [0,.17,.5,.73,1])expect(nearestAxonArc(axonPoint(s))).toBeCloseTo(s,5);
  expect(nearestAxonArc(axonPoint(.4).add(new THREE.Vector3(0,0,.05)))).toBeCloseTo(.4,1);
  expect(neuronWorld(axonPoint(0)).x).toBeCloseTo(-1.82*.92);
});
it('interpolates potential between compartments without inventing a spike or changing the source array',()=>{
  const values=Array.from({length:24},(_,i)=>i===11?2:-1.2),before=[...values];
  expect(activityAt(values,11/23)).toBe(2);
  expect(activityAt(values,10.5/23)).toBeCloseTo(.4);
  expect(activityAt(values,-1)).toBe(-1.2);
  expect(activityAt(values,2)).toBe(-1.2);
  expect(values).toEqual(before);
});
