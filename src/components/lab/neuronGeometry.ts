import * as THREE from 'three';
import spec from '../../../shared/neuron-anatomy.json';

const dense: THREE.Vector3[] = [];
for (const segment of spec.axonBezier) {
  const [a,b,c,d] = segment.map(p => new THREE.Vector3(...p as [number,number,number]));
  for (let i=dense.length?1:0;i<=128;i++) {
    const t=i/128,s=1-t;
    dense.push(a.clone().multiplyScalar(s**3).addScaledVector(b,3*s*s*t).addScaledVector(c,3*s*t*t).addScaledVector(d,t**3));
  }
}
const distances=[0];
for(let i=1;i<dense.length;i++)distances.push(distances[i-1]+dense[i].distanceTo(dense[i-1]));
export const axonLength=distances.at(-1)!;
export const axonPath=Array.from({length:257},(_,i)=>{
  const distance=i/256*axonLength;
  let j=1;while(j<distances.length-1&&distances[j]<distance)j++;
  return dense[j-1].clone().lerp(dense[j],(distance-distances[j-1])/(distances[j]-distances[j-1]));
});
export function axonPoint(s:number) {
  const p=THREE.MathUtils.clamp(s,0,1)*256,i=Math.min(255,Math.floor(p));
  return axonPath[i].clone().lerp(axonPath[i+1],p-i);
}
export function axonTangent(s:number) { return axonPoint(s+1/256).sub(axonPoint(s-1/256)).normalize(); }
export function nearestAxonArc(point:THREE.Vector3) {
  let best=Infinity,arc=0;
  for(let i=0;i<256;i++) {
    const a=axonPath[i],delta=axonPath[i+1].clone().sub(a);
    const t=THREE.MathUtils.clamp(point.clone().sub(a).dot(delta)/delta.lengthSq(),0,1);
    const distance=point.distanceToSquared(a.clone().addScaledVector(delta,t));
    if(distance<best){best=distance;arc=(i+t)/256;}
  }
  return arc;
}
export function activityAt(values:readonly number[],s:number) {
  const p=THREE.MathUtils.clamp(s,0,1)*(values.length-1),a=Math.floor(p),b=Math.min(values.length-1,a+1);
  return THREE.MathUtils.lerp(values[a],values[b],p-a);
}
export function neuronWorld(point:THREE.Vector3) { return point.clone().multiplyScalar(spec.displayScale).add(new THREE.Vector3(...spec.displayOffset as [number,number,number])); }
export const internodes=spec.internodes;
export type NeuronView='activity'|'anatomy'|'cutaway'|'synapse';
