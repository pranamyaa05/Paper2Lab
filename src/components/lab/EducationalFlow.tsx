import {useEffect,useMemo,useRef} from 'react';
import {useFrame,useThree} from '@react-three/fiber';
import * as THREE from 'three';
/** A teaching arrow between source mesh centers, never a physiological trajectory. */
export default function EducationalFlow({root,from,to,playing}:{root:React.RefObject<THREE.Group|null>;from:string;to:string;playing:boolean}){
 const{invalidate}=useThree(),time=useRef(0),arrow=useRef<THREE.Mesh>(null);
 const line=useMemo(()=>new THREE.Line(new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(),new THREE.Vector3()]),new THREE.LineDashedMaterial({color:'#dfbf7e',dashSize:.06,gapSize:.035,depthTest:false})),[]);
 useEffect(()=>{invalidate();},[from,to,playing,invalidate]);
 useEffect(()=>()=>{line.geometry.dispose();(line.material as THREE.Material).dispose();},[line]);
 useFrame((_,dt)=>{
  const a=root.current?.getObjectByName(from),b=root.current?.getObjectByName(to);if(!a||!b||!arrow.current){line.visible=false;return;}
  const start=new THREE.Box3().setFromObject(a).getCenter(new THREE.Vector3()),end=new THREE.Box3().setFromObject(b).getCenter(new THREE.Vector3());
  const attr=line.geometry.getAttribute('position') as THREE.BufferAttribute;attr.setXYZ(0,start.x,start.y,start.z);attr.setXYZ(1,end.x,end.y,end.z);attr.needsUpdate=true;line.computeLineDistances();line.geometry.computeBoundingSphere();line.visible=true;
  if(playing){time.current+=dt*.45;invalidate();}
  arrow.current.position.lerpVectors(start,end,time.current%1);arrow.current.quaternion.setFromUnitVectors(new THREE.Vector3(0,1,0),end.clone().sub(start).normalize());
 });
 return <><primitive object={line}/><mesh ref={arrow} renderOrder={20}><coneGeometry args={[.045,.14,12]}/><meshBasicMaterial color="#ebc781" depthTest={false}/></mesh></>;
}
