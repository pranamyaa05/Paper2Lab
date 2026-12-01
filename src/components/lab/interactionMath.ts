import * as THREE from 'three';
import type { XYZ } from '../../labState';
export const apparatusPlane=new THREE.Plane(new THREE.Vector3(0,0,1),0);
export function angleFromPoint(point:THREE.Vector3,pivotY=1.75):number { return Math.max(-85,Math.min(85,Math.atan2(point.x,pivotY-point.y)*180/Math.PI)); }
export function pipetteFromPoint(point:THREE.Vector3,offset:THREE.Vector3):XYZ { return [Math.max(-2.8,Math.min(2.8,point.x-offset.x)),Math.max(.5,Math.min(3.35,point.y-offset.y+1.15)),0]; }
