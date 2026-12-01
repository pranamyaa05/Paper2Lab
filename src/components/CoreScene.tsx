import {useCallback,useEffect,useMemo,useRef,useState} from 'react';
import {Canvas,useFrame,useThree,type ThreeEvent} from '@react-three/fiber';
import {ContactShadows,Environment,Lightformer,OrbitControls} from '@react-three/drei';
import * as THREE from 'three';
import Asset from './lab/Asset';
import FrameReady from './lab/FrameReady';
import {SceneLabel} from './lab/SceneLabel';
import {buildThreeScene,disposeScene} from '../core/geometry';
import type {CorePlan,CoreParameters,CellParameters,CircuitParameters,MotorState} from '../core/types';

type Mode='loading'|'glb'|'procedural';
function SceneState({plan,params,motor,root,outer,selected,hover,focus,reset}:{plan:CorePlan;params:CoreParameters;motor?:MotorState;root:React.RefObject<THREE.Group|null>;outer:React.RefObject<HTMLDivElement|null>;selected:string;hover:string;focus:string;reset:number}){
 const{camera,controls,invalidate,scene}=useThree(),goal=useRef<{eye:THREE.Vector3;target:THREE.Vector3}|null>(null),initialReset=useRef(reset);
 useEffect(()=>{invalidate();},[params,motor,selected,hover,invalidate]);
 useEffect(()=>{
  if(reset===initialReset.current)return;initialReset.current=reset;
  goal.current={eye:new THREE.Vector3(...plan.camera as [number,number,number]),target:new THREE.Vector3(0,plan.id==='dc_motor'?-.1:0,0)};invalidate();
 },[reset,plan,invalidate]);
 useEffect(()=>{
  if(!focus||!root.current||!controls)return;
  const object=root.current.getObjectByName(focus.split(':')[0]);if(!object)return;
  const box=new THREE.Box3().setFromObject(object);if(box.isEmpty())return;
  const target=box.getCenter(new THREE.Vector3()),extent=box.getSize(new THREE.Vector3()).length();
  const orbit=controls as unknown as{target:THREE.Vector3};const direction=camera.position.clone().sub(orbit.target).normalize();
  goal.current={target,eye:target.clone().addScaledVector(direction,Math.max(2,Math.min(6,extent*1.6)))};invalidate();
 },[focus,camera,controls,invalidate,root]);
 useFrame((_,dt)=>{
  const group=root.current;if(!group)return;
  if(outer.current){outer.current.dataset.canvasId=scene.uuid;outer.current.dataset.camera=camera.position.toArray().map(n=>n.toFixed(4)).join(',');}
  if(plan.id==='dc_motor'){
   for(const name of ['RotorMotion','CommutatorMotion','shaft']){const part=group.getObjectByName(name);if(part)part.rotation.z=motor?.angle??0;}
   if(outer.current){outer.current.dataset.rotorAngle=String(motor?.angle??0);outer.current.dataset.omega=String(motor?.omega??0);}
  }else if(plan.id==='electrical_circuit'){
   const p=params as CircuitParameters,blade=group.getObjectByName('SwitchBlade'),r2=group.getObjectByName('resistor_2');
   const series=group.getObjectByName('WireSeries'),parallel=group.getObjectByName('WireParallel');
   if(blade)blade.rotation.z=p.closed?0:.85;if(series)series.visible=p.mode==='series';if(parallel)parallel.visible=p.mode==='parallel';if(r2)r2.position.set(...(p.mode==='series'?[1.6,.55,1]:[0,.55,.8]) as [number,number,number]);
   if(outer.current){outer.current.dataset.topology=p.mode;outer.current.dataset.switch=p.closed?'closed':'open';}
  }else{
   const p=params as CellParameters;
   for(const part of plan.components){const obj=group.getObjectByName(part.id);if(!obj)continue;
    if(!obj.userData.basePosition)obj.userData.basePosition=obj.position.clone();obj.position.copy(obj.userData.basePosition);obj.visible=!p.hidden.includes(part.id);
    if(p.exploded&&obj.visible){const center=new THREE.Box3().setFromObject(obj).getCenter(new THREE.Vector3());if(center.length()<.2)center.set(part.id==='cytoplasm'?0:1,part.id==='cytoplasm'?-1:1,0);obj.position.addScaledVector(center.normalize(),.65);}
   }
   if(outer.current)outer.current.dataset.exploded=String(p.exploded);
  }
  for(const part of plan.components){const obj=group.getObjectByName(part.id);obj?.traverse(child=>{if(!(child instanceof THREE.Mesh))return;for(const mat of Array.isArray(child.material)?child.material:[child.material])if(mat instanceof THREE.MeshStandardMaterial){mat.emissive.set(part.id===selected?'#876839':part.id===hover?'#4c615e':'#000000');mat.emissiveIntensity=part.id===selected?.18:part.id===hover?.12:0;}});}
  if(outer.current)for(const part of plan.components){const obj=group.getObjectByName(part.id);if(!obj)continue;const point=new THREE.Box3().setFromObject(obj).getCenter(new THREE.Vector3()).project(camera);const rect=outer.current.getBoundingClientRect();outer.current.setAttribute('data-hit-'+part.id.replaceAll('_','-'),`${(point.x+1)*rect.width/2},${(1-point.y)*rect.height/2}`);}
  if(goal.current&&controls){const orbit=controls as unknown as{target:THREE.Vector3;update:()=>void};const alpha=1-Math.exp(-8*dt);camera.position.lerp(goal.current.eye,alpha);orbit.target.lerp(goal.current.target,alpha);orbit.update();if(camera.position.distanceTo(goal.current.eye)<.005)goal.current=null;else invalidate();}
 });return null;
}

export default function CoreScene({plan,params,motor,selected,onSelect,focus='',assetUrl,onRendered,onMode}:{plan:CorePlan;params:CoreParameters;motor?:MotorState;selected:string;onSelect:(id:string)=>void;focus?:string;assetUrl?:string|null;onRendered?:()=>void;onMode?:(mode:Mode)=>void}){
 const outer=useRef<HTMLDivElement>(null),root=useRef<THREE.Group|null>(null),[mode,setMode]=useState<Mode>(assetUrl===null?'procedural':'loading'),[hover,setHover]=useState(''),[reset,setReset]=useState(0);
 const fallback=useMemo(()=>buildThreeScene(plan.nodes),[plan]);
 useEffect(()=>()=>{disposeScene(fallback);document.body.style.cursor='';},[fallback]);
 const install=useCallback((group:THREE.Group)=>{root.current=group;group.traverse(object=>{if(object instanceof THREE.Mesh){for(const material of Array.isArray(object.material)?object.material:[object.material])if(material instanceof THREE.MeshStandardMaterial){material.envMapIntensity=.6;material.side=THREE.DoubleSide;if(material.transparent)material.depthWrite=false;}}});},[]);
 const status=useCallback((s:string)=>{const next=s==='glb'?'glb':'procedural';setMode(next);onMode?.(next);},[onMode]);
 useEffect(()=>{if(mode==='procedural')install(fallback);},[mode,fallback,install]);
 const ids=useMemo(()=>new Set(plan.components.map(c=>c.id)),[plan]);
 function component(event:ThreeEvent<PointerEvent|MouseEvent>){let object:THREE.Object3D|null=event.object;while(object&&!ids.has(object.name))object=object.parent;return object?.name??'';}
 const current=plan.components.find(c=>c.id===(hover||selected));
 return <div ref={outer} className="scene core-scene" data-testid="core-scene" data-experiment={plan.id} data-asset-mode={mode} data-selected={selected}>
  <div className="scene-topline"><span className="canvas-tag">INTERACTIVE 3D LAB</span><span className="scene-dimension">{plan.solver_id?'SI units · calculated state':'Sectioned educational anatomy · relative scale'}</span></div>
  <Canvas shadows frameloop="demand" dpr={[1,1.5]} camera={{position:plan.camera as [number,number,number],fov:42}} gl={{antialias:true,powerPreference:'high-performance'}}>
   <color attach="background" args={['#152034']}/><ambientLight intensity={.55}/><hemisphereLight args={['#edf5ec','#354151',1.15]}/><directionalLight position={[3,6,5]} intensity={2.3} castShadow shadow-mapSize={[1024,1024]} shadow-bias={-.0003} shadow-normalBias={.025} shadow-camera-near={1} shadow-camera-far={25}/><pointLight position={[-4,1,3]} intensity={12} color="#a3c5d6"/>
   <Environment frames={1} resolution={64}><Lightformer intensity={2} color="#e9e5cf" scale={[4,4,1]} position={[-4,4,3]}/></Environment>
   <group onClick={event=>{const id=component(event);if(id){event.stopPropagation();onSelect(id);}}} onPointerOver={event=>{const id=component(event);if(id){event.stopPropagation();setHover(id);document.body.style.cursor='pointer';}}} onPointerOut={()=>{setHover('');document.body.style.cursor='';}}>
    {assetUrl===null?<primitive object={fallback} dispose={null}/>:<Asset name={plan.id} sourceUrl={assetUrl??plan.asset_url} update={install} onStatus={status} fallback={<primitive object={fallback} dispose={null}/>}/>}</group>
   {plan.id==='dc_motor'&&<><SceneLabel position={[-1.45,.6,.3]} text="N"/><SceneLabel position={[1.45,.6,.3]} text="S"/></>}
   {plan.id==='electrical_circuit'&&<><SceneLabel position={[1.6,1,-.4]} text="R₁"/><SceneLabel position={(params as CircuitParameters).mode==='series'?[1.6,1,1]:[0,1,.8]} text="R₂"/></>}
   <ContactShadows frames={1} position={[0,plan.id==='electrical_circuit'?-.04:-1.6,0]} opacity={.25} scale={10} blur={2.5}/>
   <OrbitControls makeDefault enableDamping enablePan minDistance={1.3} maxDistance={18} target={[0,plan.id==='dc_motor'?-.1:0,0]}/>
   <SceneState plan={plan} params={params} motor={motor} root={root} outer={outer} selected={selected} hover={hover} focus={focus} reset={reset}/>
   <FrameReady available={mode!=='loading'} requiredObject={plan.components[0].id} onRendered={onRendered}/>
  </Canvas>
  {current&&<div className="core-hover-label">{current.label}</div>}
  <div className="scene-bottom"><span>Drag to orbit · scroll to zoom · click a component · {mode==='glb'?'Blender GLB loaded':mode==='loading'?'Loading model…':'Three.js teaching fallback'}</span><button type="button" className="scene-tool" aria-label="Reset camera" onClick={()=>setReset(n=>n+1)}>↻</button></div>
 </div>;
}
