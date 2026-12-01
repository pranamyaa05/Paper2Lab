import {useCallback,useEffect,useMemo,useRef,useState} from 'react';
import {Canvas,useFrame,useThree,type ThreeEvent} from '@react-three/fiber';
import {ContactShadows,Environment,Lightformer,OrbitControls} from '@react-three/drei';
import * as THREE from 'three';
import Asset from './lab/Asset';
import FrameReady from './lab/FrameReady';
import {SceneLabel} from './lab/SceneLabel';
import {buildThreeScene,disposeScene} from '../core/geometry';
import type {DiagramBundle,GeneratedViewState,MeshNode} from '../diagramStore';

type Part=MeshNode&{label:string};
type FocusRequest={id:string;nonce:number}|null;
function AssemblyState({root,parts,view,hover,focus,reset,revision,outer}:{root:React.RefObject<THREE.Group|null>;parts:Part[];view:GeneratedViewState;hover:string;focus:FocusRequest;reset:number;revision:number;outer:React.RefObject<HTMLDivElement|null>}){
 const{camera,controls,invalidate,scene,size}=useThree(),goal=useRef<{eye:THREE.Vector3;target:THREE.Vector3}|null>(null),resetBefore=useRef(reset);
 useEffect(()=>{invalidate();},[view,hover,revision,invalidate]);
 useEffect(()=>{
  if(resetBefore.current===reset)return;resetBefore.current=reset;
  goal.current={eye:new THREE.Vector3(0,1.1,5.8),target:new THREE.Vector3()};invalidate();
 },[reset,invalidate]);
 useEffect(()=>{
  if(!focus){goal.current=null;return;}if(!root.current||!controls)return;
  const object=root.current.getObjectByName(focus.id);if(!object)return;
  const box=new THREE.Box3().setFromObject(object);if(box.isEmpty())return;
  const point=box.getCenter(new THREE.Vector3()),extent=box.getSize(new THREE.Vector3()).length(),orbit=controls as unknown as{target:THREE.Vector3};
  goal.current={target:point,eye:point.clone().add(camera.position.clone().sub(orbit.target).normalize().multiplyScalar(Math.max(1.7,Math.min(6,extent*1.8))))};invalidate();
 },[focus,revision,camera,controls,invalidate,root]);
 useFrame((_,dt)=>{
  const group=root.current;if(!group)return;
  for(const part of parts){
   const object=group.getObjectByName(part.id);if(!object)continue;
   object.visible=!view.hidden_component_ids.includes(part.id);
   if(object.userData.diagramBasePosition){object.position.copy(object.userData.diagramBasePosition);if(view.exploded&&object.userData.diagramExplodeOffset)object.position.add(object.userData.diagramExplodeOffset);}
   object.traverse(child=>{if(child instanceof THREE.Mesh)for(const mat of Array.isArray(child.material)?child.material:[child.material])if(mat instanceof THREE.MeshStandardMaterial){mat.emissive.set(part.id===view.selected_component_id?'#896b3d':part.id===hover?'#647874':'#000000');mat.emissiveIntensity=.18;}});
   if(outer.current&&object.visible){const projected=new THREE.Box3().setFromObject(object).getCenter(new THREE.Vector3()).project(camera);outer.current.setAttribute('data-pick-'+part.id.replaceAll('_','-'),`${(projected.x+1)*size.width/2},${(1-projected.y)*size.height/2}`);}
  }
  if(outer.current){outer.current.dataset.canvasId=scene.uuid;outer.current.dataset.camera=camera.position.toArray().map(v=>v.toFixed(4)).join(',');outer.current.dataset.exploded=String(view.exploded);outer.current.dataset.hiddenCount=String(view.hidden_component_ids.length);}
  if(goal.current&&controls){const orbit=controls as unknown as{target:THREE.Vector3;update:()=>void};const a=1-Math.exp(-8*dt);camera.position.lerp(goal.current.eye,a);orbit.target.lerp(goal.current.target,a);orbit.update();if(camera.position.distanceTo(goal.current.eye)<.005)goal.current=null;else invalidate();}
 });return null;
}

export default function GeneratedScene({bundle,onRendered,onViewChange,initialViewState}:{bundle:DiagramBundle;onRendered:()=>void;onViewChange?:(view:GeneratedViewState)=>void;initialViewState?:GeneratedViewState}){
 const[view,setView]=useState<GeneratedViewState>(()=>initialViewState??bundle.view_state??{hidden_component_ids:[],exploded:false,selected_component_id:null});
 const[focus,setFocus]=useState<FocusRequest>(null),[reset,setReset]=useState(0),[asset,setAsset]=useState<'loading'|'glb'|'fallback'>(bundle.render.kind==='glb'?'loading':'fallback'),[hover,setHover]=useState(''),[revision,setRevision]=useState(0);
 const root=useRef<THREE.Group|null>(null),outer=useRef<HTMLDivElement>(null);
 const nodes=useMemo(()=>bundle.render.nodes??[],[bundle.render.nodes]),parts=useMemo(()=>nodes.filter((n):n is Part=>!!n.label),[nodes]),ids=useMemo(()=>new Set(parts.map(p=>p.id)),[parts]);
 const fallback=useMemo(()=>buildThreeScene(nodes),[nodes]);
 useEffect(()=>()=>{disposeScene(fallback);document.body.style.cursor='';},[fallback]);
 useEffect(()=>{onViewChange?.(view);},[view,onViewChange]);
 const install=useCallback((group:THREE.Group)=>{
  root.current=group;
  const box=new THREE.Box3().setFromObject(group),size=box.getSize(new THREE.Vector3()),center=box.getCenter(new THREE.Vector3()),scale=3.5/Math.max(size.x,size.y,size.z,.001);
  if(!group.userData.diagramNormalized){group.scale.multiplyScalar(scale);group.position.addScaledVector(center,-scale);group.userData.diagramNormalized=true;}
  group.updateWorldMatrix(true,true);const whole=new THREE.Box3().setFromObject(group).getCenter(new THREE.Vector3());
  const structural=new Set(bundle.scene_spec?.components.filter(c=>c.geometry==='group').map(c=>c.id)??parts.filter(p=>p.kind==='group').map(p=>p.id));
  for(const part of parts){const object=group.getObjectByName(part.id);if(!object||object.userData.diagramBasePosition)continue;object.userData.diagramBasePosition=object.position.clone();
   if(!structural.has(part.id)&&object.parent){const center=new THREE.Box3().setFromObject(object).getCenter(new THREE.Vector3()),direction=center.clone().sub(whole);if(direction.length()>.02){const a=object.parent.worldToLocal(center.clone()),b=object.parent.worldToLocal(center.clone().addScaledVector(direction.normalize(),.45));object.userData.diagramExplodeOffset=b.sub(a);}}
  }
  group.traverse(object=>{if(object instanceof THREE.Mesh)for(const mat of Array.isArray(object.material)?object.material:[object.material])if(mat instanceof THREE.MeshStandardMaterial){mat.envMapIntensity=.6;mat.side=THREE.DoubleSide;if(mat.transparent)mat.depthWrite=false;}});
  setRevision(v=>v+1);
 },[bundle.scene_spec,parts]);
 useEffect(()=>{if(bundle.render.kind!=='glb')install(fallback);},[bundle.render.kind,fallback,install]);
 const status=useCallback((s:string)=>setAsset(s==='glb'?'glb':'fallback'),[]);
 function select(id:string){setView(previous=>({...previous,selected_component_id:id,hidden_component_ids:previous.hidden_component_ids.filter(part=>part!==id)}));setFocus({id,nonce:performance.now()});}
 function semantic(event:ThreeEvent<MouseEvent|PointerEvent>){let object:THREE.Object3D|null=event.object;while(object&&!ids.has(object.name))object=object.parent;return object?.name??'';}
 const current=parts.find(p=>p.id===view.selected_component_id),hovered=parts.find(p=>p.id===hover);
 const readOnly=bundle.scene_spec;
 return <div className="generated-lab"><div ref={outer} className="scene generated-scene" data-testid="generated-scene" data-render-kind={bundle.render.kind} data-asset-mode={bundle.render.kind==='glb'?asset:'procedural'} data-selected={view.selected_component_id??''}>
  <div className="scene-topline"><span className="canvas-tag">INTERACTIVE 3D EXPLORATION</span><span className="scene-dimension">Visualization only &middot; inferred geometry</span></div>
  <Canvas frameloop="demand" shadows dpr={[1,1.5]} camera={{position:[0,1.1,5.8],fov:42}}><color attach="background" args={['#152034']}/><ambientLight intensity={.55}/><hemisphereLight args={['#dfedff','#35444d',1]}/><directionalLight position={[3,5,4]} intensity={2.3} castShadow shadow-bias={-.0003} shadow-normalBias={.02}/>
   <Environment frames={1} resolution={64}><Lightformer intensity={2} color="#e8f0ec" scale={[4,3,1]} position={[-3,4,3]}/></Environment>
   <group onClick={e=>{const id=semantic(e);if(id){e.stopPropagation();select(id);}}} onPointerOver={e=>{const id=semantic(e);if(id){e.stopPropagation();setHover(id);document.body.style.cursor='pointer';}}} onPointerOut={()=>{setHover('');document.body.style.cursor='';}}>
    {bundle.render.kind==='glb'?<Asset name="generated" sourceUrl={bundle.render.asset_url!} update={install} onStatus={status} fallback={null}/>:<primitive object={fallback} dispose={null}/>}
   </group>
   {current&&root.current&&<SceneLabel position={new THREE.Box3().setFromObject(root.current.getObjectByName(current.id)??root.current).getCenter(new THREE.Vector3()).add(new THREE.Vector3(0,.4,0)).toArray() as [number,number,number]} text={current.label} kind="secondary"/>}
   <ContactShadows frames={1} position={[0,-1.3,0]} opacity={.25} scale={8} blur={2.5} resolution={128}/><OrbitControls makeDefault enableDamping enablePan minDistance={1} maxDistance={14}/>
   <AssemblyState root={root} parts={parts} view={view} hover={hover} focus={focus} reset={reset} revision={revision} outer={outer}/>
   <FrameReady available={bundle.render.kind!=='glb'||asset==='glb'} requiredObject={parts[0]?.id} onRendered={onRendered}/>
  </Canvas>
  {hovered&&<div className="core-hover-label">{hovered.label}</div>}
  <div className="scene-bottom"><span>Drag to rotate &middot; scroll to zoom &middot; right-drag to pan &middot; click to inspect</span><button type="button" className="scene-tool" aria-label="Reset generated scene" onClick={()=>{setFocus(null);setReset(v=>v+1);}}>Reset</button></div>
  {bundle.render.kind==='glb'&&asset==='fallback'&&<div className="neuron-asset-notice" role="alert">Generated GLB could not be loaded. No successful render is claimed.</div>}
 </div>
 <section className="panel apparatus-panel"><h3>Inspect the structure</h3><div className="anatomy-options">{parts.map(n=><button type="button" key={n.id} className={n.id===view.selected_component_id?'active':''} onClick={()=>select(n.id)}>{n.label}</button>)}</div>
  <p className="diagram-guide" role="status">{current?`${current.label}: ${current.explanation??'Interpreted component; geometry and hidden depth are approximate.'}`:'Select a component to focus the camera and read its description.'}</p>
  <div className="generic-view-tools"><button type="button" className="button outline small" aria-pressed={view.exploded} onClick={()=>{setFocus(null);setView(v=>({...v,exploded:!v.exploded}));}}>{view.exploded?'Restore assembly':'Explode components'}</button><button type="button" className="text-button" onClick={()=>setView(v=>({...v,hidden_component_ids:[]}))}>Show all components</button></div>
  <div className="generic-visibility">{parts.map(p=><label key={p.id}><input type="checkbox" aria-label={`Show ${p.label}`} checked={!view.hidden_component_ids.includes(p.id)} onChange={()=>{setFocus(null);setView(v=>({...v,selected_component_id:v.selected_component_id===p.id?null:v.selected_component_id,hidden_component_ids:v.hidden_component_ids.includes(p.id)?v.hidden_component_ids.filter(id=>id!==p.id):[...v.hidden_component_ids,p.id]}));}}/>{p.label}</label>)}</div>
  <p>{bundle.render.annotation}</p>
 </section>
 <section className="panel apparatus-panel"><h3>Diagram guide</h3><p>Local structural guide. {readOnly?'Interpretation and geometry came from the uploaded image; the scientific notes below have not been independently validated.':''}</p>
  <p>{bundle.analysis.components.map(c=>c.label).join(' · ')}. {bundle.analysis.uncertainty}</p>
  {readOnly?.scientific_principles.length? <><h4>Interpreted scientific principles</h4><ul>{readOnly.scientific_principles.map((p,i)=><li key={i}>{p}</li>)}</ul></>:null}
  {readOnly?.uncertain_details.length?<><h4>Uncertain or inferred details</h4><ul>{readOnly.uncertain_details.map((p,i)=><li key={i}>{p}</li>)}</ul></>:null}
  <p>No dynamical solver is attached to this visualization. Measurements, hidden depth and material properties are approximate. The existing AI lab partner remains available in the equation-driven experiment labs.</p><a className="text-button" href="#/library">Open equation-driven labs and lab partner</a>
 </section></div>;
}
