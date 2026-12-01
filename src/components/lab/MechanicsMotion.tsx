import {useEffect} from 'react';
import {useFrame,useThree} from '@react-three/fiber';
import type * as THREE from 'three';
import type {MechanicsId,MechanicsPoint} from '../../scientific/mechanics';
export default function MechanicsMotion({root,id,point}:{root:React.RefObject<THREE.Group|null>;id:MechanicsId;point:MechanicsPoint}){
 const{invalidate}=useThree();useEffect(()=>{invalidate();},[point,invalidate]);
 useFrame(()=>{
  const group=root.current;if(!group)return;const d=id==='spring_mass'?.8*Math.tanh(point.displacement/.8):point.displacement;
  if(id==='spring_mass'){
   const mass=group.getObjectByName('mass'),spring=group.getObjectByName('spring');
   if(mass)mass.position.y=(mass.userData.diagramBasePosition?.y??-.75)-d;
   if(spring){spring.scale.y=1+d/1.6;spring.position.y=1.1*(1-spring.scale.y);}
  }else{
   for(const[name,sign]of [['mass1',1],['mass2',-1]] as const){const part=group.getObjectByName(name);if(part)part.position.y=(part.userData.diagramBasePosition?.y??-2)+sign*d;}
   for(const[name,sign]of [['rope_left',1],['rope_right',-1]]as const){const part=group.getObjectByName(name);if(part){part.scale.y=(1.75-sign*d)/1.75;part.position.y=(part.userData.diagramBasePosition?.y??-.875)+sign*d/2;}}
  }
 });return null;
}
