import {useCallback,useEffect,useMemo,useRef,useState} from 'react';
import {Canvas,useFrame,useThree,type ThreeEvent} from '@react-three/fiber';
import {ContactShadows,Environment,Lightformer,OrbitControls} from '@react-three/drei';
import * as THREE from 'three';
import Asset from './lab/Asset';
import FrameReady from './lab/FrameReady';
import {SceneLabel} from './lab/SceneLabel';
import {buildThreeScene,disposeScene} from '../core/geometry';
import type {DiagramBundle,GeneratedViewState,MeshNode} from '../diagramStore';
import EducationalFlow from './lab/EducationalFlow';
import MolecularCalculations from './MolecularCalculations';
import MechanicsMotion from './lab/MechanicsMotion';
import type {EducationalGroup} from '../scientific/types';
import type {MechanicsId,MechanicsPoint} from '../scientific/mechanics';

type Part=MeshNode&{label:string};
type ControlPart={id:string;label:string;explanation?:string;members?:string[]};
type FocusRequest={id:string;nonce:number}|null;
function AssemblyState({root,parts,view,hover,focus,reset,revision,outer,groups}:{root:React.RefObject<THREE.Group|null>;parts:Part[];view:GeneratedViewState;hover:string;focus:FocusRequest;reset:number;revision:number;outer:React.RefObject<HTMLDivElement|null>;groups:EducationalGroup[]}){
 const{camera,controls,invalidate,scene,size}=useThree(),goal=useRef<{eye:THREE.Vector3;target:THREE.Vector3}|null>(null),resetBefore=useRef(reset);
 useEffect(()=>{invalidate();},[view,hover,revision,invalidate]);
 useEffect(()=>{
  if(resetBefore.current===reset)return;resetBefore.current=reset;
  goal.current={eye:new THREE.Vector3(0,1.1,5.8),target:new THREE.Vector3()};invalidate();
 },[reset,invalidate]);
 useEffect(()=>{
  if(!focus){goal.current=null;return;}if(!root.current||!controls)return;
  const members=groups.find(g=>g.id===focus.id)?.members??[focus.id],box=new THREE.Box3();for(const id of members){const object=root.current.getObjectByName(id);if(object)box.union(new THREE.Box3().setFromObject(object));}if(box.isEmpty())return;
  const point=box.getCenter(new THREE.Vector3()),extent=box.getSize(new THREE.Vector3()).length(),orbit=controls as unknown as{target:THREE.Vector3};
  goal.current={target:point,eye:point.clone().add(camera.position.clone().sub(orbit.target).normalize().multiplyScalar(Math.max(1.7,Math.min(6,extent*1.8))))};invalidate();
 },[focus,revision,camera,controls,invalidate,root,groups]);
 useFrame((_,dt)=>{
  const group=root.current;if(!group)return;
  for(const part of parts){
   const object=group.getObjectByName(part.id);if(!object)continue;
   object.visible=!view.hidden_component_ids.some(id=>id===part.id||groups.find(g=>g.id===id)?.members.includes(part.id));
   if(object.userData.diagramBasePosition){object.position.copy(object.userData.diagramBasePosition);if(view.exploded&&object.userData.diagramExplodeOffset)object.position.add(object.userData.diagramExplodeOffset);}
   const selected=!!groups.find(g=>g.id===view.selected_component_id)?.members.includes(part.id)||part.id===view.selected_component_id||!!(view.selected_component_id&&group.getObjectByName(view.selected_component_id)?.getObjectByName(part.id)),over=!!groups.find(g=>g.id===hover)?.members.includes(part.id)||part.id===hover||!!(hover&&group.getObjectByName(hover)?.getObjectByName(part.id));
   object.traverse(child=>{if(child instanceof THREE.Mesh)for(const mat of Array.isArray(child.material)?child.material:[child.material])if(mat instanceof THREE.MeshStandardMaterial){mat.emissive.set(selected?'#896b3d':over?'#647874':'#000000');mat.emissiveIntensity=.18;}});
   if(outer.current&&object.visible){const projected=new THREE.Box3().setFromObject(object).getCenter(new THREE.Vector3()).project(camera);outer.current.setAttribute('data-pick-'+part.id.replaceAll('_','-'),`${(projected.x+1)*size.width/2},${(1-projected.y)*size.height/2}`);}
  }
  if(outer.current){outer.current.dataset.canvasId=scene.uuid;outer.current.dataset.camera=camera.position.toArray().map(v=>v.toFixed(4)).join(',');outer.current.dataset.exploded=String(view.exploded);outer.current.dataset.hiddenCount=String(view.hidden_component_ids.length);}
  if(goal.current&&controls){const orbit=controls as unknown as{target:THREE.Vector3;update:()=>void};const a=1-Math.exp(-8*dt);camera.position.lerp(goal.current.eye,a);orbit.target.lerp(goal.current.target,a);orbit.update();if(camera.position.distanceTo(goal.current.eye)<.005)goal.current=null;else invalidate();}
 });return null;
}

export default function GeneratedScene({bundle,onRendered,onViewChange,initialViewState,mechanics}:{bundle:DiagramBundle;onRendered:()=>void;onViewChange?:(view:GeneratedViewState)=>void;initialViewState?:GeneratedViewState;mechanics?:{id:MechanicsId;point:MechanicsPoint}}){
 const[view,setView]=useState<GeneratedViewState>(()=>initialViewState??bundle.view_state??{hidden_component_ids:[],exploded:false,selected_component_id:null});
 const[focus,setFocus]=useState<FocusRequest>(null),[reset,setReset]=useState(0),[asset,setAsset]=useState<'loading'|'glb'|'fallback'>(bundle.render.kind==='glb'?'loading':'fallback'),[hover,setHover]=useState(''),[revision,setRevision]=useState(0);
 const[processStep,setProcessStep]=useState(0),[flowPlaying,setFlowPlaying]=useState(false);
 const root=useRef<THREE.Group|null>(null),outer=useRef<HTMLDivElement>(null),previousUrl=useRef(bundle.render.asset_url);const[detail,setDetail]=useState(false);
 useEffect(()=>{if(previousUrl.current===bundle.render.asset_url)return;previousUrl.current=bundle.render.asset_url;if(bundle.render.kind==='glb'){setAsset('loading');root.current=null;}setFocus(null);setView(bundle.view_state??{hidden_component_ids:[],exploded:false,selected_component_id:null});},[bundle.render.asset_url]);
 const nodes=useMemo(()=>{
  const original=bundle.render.nodes??[];
  if(bundle.asset?.subject==='biology'){const roots=new Set(bundle.asset.components.filter(c=>['heart','whole_organ'].includes(c.id)).map(c=>c.mesh_id));return [...original].sort((a,b)=>Number(roots.has(b.id))-Number(roots.has(a.id)));}
  if(!bundle.asset?.molecular_data||view.molecule_style!=='space_filling')return original;
  return original.filter(n=>n.kind==='sphere').map(n=>({...n,radius:n.vdw_radius??n.radius}));
 },[bundle.render.nodes,bundle.asset?.molecular_data,view.molecule_style]),parts=useMemo(()=>nodes.filter((n):n is Part=>!!n.label),[nodes]),ids=useMemo(()=>new Set(parts.map(p=>p.id)),[parts]);
 const groups=useMemo(()=>bundle.asset?.educational_groups??[],[bundle.asset?.educational_groups]),biology=bundle.asset?.subject==='biology',mode=view.education_mode??'beginner';
 const visibleGroups=useMemo(()=>groups.filter(g=>g.modes.includes(mode)),[groups,mode]);
 const teaching=biology&&!detail;
 const controls:ControlPart[]=teaching?visibleGroups.map(g=>({id:g.members.length===1?g.members[0]:g.id,label:g.label,explanation:g.explanation,members:g.members})):parts;
 const controlFor=(id:string)=>controls.find(p=>p.id===id||groups.find(g=>g.id===id&&g.members.length===1)?.members[0]===p.id);
 const fallback=useMemo(()=>buildThreeScene(nodes),[nodes]);
 useEffect(()=>()=>{disposeScene(fallback);document.body.style.cursor='';},[fallback]);
 useEffect(()=>{onViewChange?.(view);},[view,onViewChange]);
 const install=useCallback((group:THREE.Group)=>{
  root.current=group;
  const box=new THREE.Box3().setFromObject(group),size=box.getSize(new THREE.Vector3()),center=box.getCenter(new THREE.Vector3()),scale=(bundle.render.mechanics?2.4:3.5)/Math.max(size.x,size.y,size.z,.001);
  if(!group.userData.diagramNormalized){group.scale.multiplyScalar(scale);group.position.addScaledVector(center,-scale);group.userData.diagramNormalized=true;}
  group.updateWorldMatrix(true,true);const whole=new THREE.Box3().setFromObject(group).getCenter(new THREE.Vector3());
  const structural=new Set(bundle.scene_spec?.components.filter(c=>c.geometry==='group').map(c=>c.id)??(bundle.asset?[]:parts.filter(p=>p.kind==='group').map(p=>p.id)));
  for(const part of parts){const object=group.getObjectByName(part.id);if(!object||object.userData.diagramBasePosition)continue;object.userData.diagramBasePosition=object.position.clone();
   if(!structural.has(part.id)&&object.parent){const center=new THREE.Box3().setFromObject(object).getCenter(new THREE.Vector3()),direction=center.clone().sub(whole);if(direction.length()>.02){const a=object.parent.worldToLocal(center.clone()),b=object.parent.worldToLocal(center.clone().addScaledVector(direction.normalize(),.45));object.userData.diagramExplodeOffset=b.sub(a);}}
  }
  group.traverse(object=>{if(object instanceof THREE.Mesh)for(const mat of Array.isArray(object.material)?object.material:[object.material])if(mat instanceof THREE.MeshStandardMaterial){mat.envMapIntensity=.6;mat.side=THREE.DoubleSide;if(mat.transparent)mat.depthWrite=false;}});
  setRevision(v=>v+1);
 },[bundle.scene_spec,bundle.asset,bundle.render.mechanics,parts]);
 useEffect(()=>{if(bundle.render.kind!=='glb')install(fallback);},[bundle.render.kind,fallback,install]);
 const status=useCallback((s:string)=>setAsset(s==='glb'?'glb':'fallback'),[]);
 function select(id:string){setView(previous=>({...previous,selected_component_id:id,hidden_component_ids:previous.hidden_component_ids.filter(part=>part!==id&&!groups.find(g=>g.id===part)?.members.some(member=>controls.find(c=>c.id===id)?.members?.includes(member))&&!root.current?.getObjectByName(part)?.getObjectByName(id))}));if(view.focus_on_select!==false)setFocus({id,nonce:performance.now()});}
 function semantic(event:ThreeEvent<MouseEvent|PointerEvent>){let object:THREE.Object3D|null=event.object;while(object&&!ids.has(object.name))object=object.parent;const id=object?.name??'';return teaching?(visibleGroups.find(g=>g.members.includes(id))?.id??''):id;}
 const current=controlFor(view.selected_component_id??''),hovered=controlFor(hover);
 const readOnly=bundle.scene_spec;
 const process=bundle.asset?.process_steps??[],step=process[processStep],meshFor=(id:string)=>bundle.asset?.components.find(c=>c.id===id)?.mesh_id??'';
 return <div className="generated-lab"><div ref={outer} className="scene generated-scene" data-testid="generated-scene" data-render-kind={bundle.render.kind} data-asset-mode={bundle.render.kind==='glb'?asset:'procedural'} data-education-mode={mode} data-education-labels={teaching?controls.length:0} data-selected={view.selected_component_id??''} data-molecule-style={view.molecule_style??'ball_stick'} data-process={flowPlaying?'educational-flow':'paused'}>
  <div className="scene-topline"><span className="canvas-tag">INTERACTIVE 3D EXPLORATION</span><span className="scene-dimension">{mechanics?'Ideal mechanics · calculated motion':bundle.asset?bundle.asset.molecular_data?`${bundle.asset.molecular_data.coordinate_dimension}D source coordinates · structure only`:bundle.asset.subject==='biology'?bundle.asset.visualization_kind==='simplified_procedural'?'Simplified educational anatomy':'Source anatomy · educational view':'Authored teaching apparatus':'Visualization only · inferred geometry'}</span></div>
  <Canvas frameloop="demand" shadows dpr={[1,1.5]} camera={{position:[0,1.1,5.8],fov:42}}><color attach="background" args={['#152034']}/><ambientLight intensity={.55}/><hemisphereLight args={['#dfedff','#35444d',1]}/><directionalLight position={[3,5,4]} intensity={2.3} castShadow shadow-bias={-.0003} shadow-normalBias={.02}/>
   <Environment frames={1} resolution={64}><Lightformer intensity={2} color="#e8f0ec" scale={[4,3,1]} position={[-3,4,3]}/></Environment>
   <group onClick={e=>{const id=semantic(e);if(id){e.stopPropagation();select(id);}}} onPointerOver={e=>{const id=semantic(e);if(id){e.stopPropagation();setHover(id);document.body.style.cursor='pointer';}}} onPointerOut={()=>{setHover('');document.body.style.cursor='';}}>
    {bundle.render.kind==='glb'?<Asset name="generated" sourceUrl={bundle.render.asset_url!} expectedHash={bundle.asset?.sha256} update={install} onStatus={status} fallback={null}/>:<primitive object={fallback} dispose={null}/>}
   </group>
   {current&&!teaching&&view.show_anatomy_labels!==false&&root.current&&<SceneLabel position={new THREE.Box3().setFromObject(root.current.getObjectByName(current.id)??root.current).getCenter(new THREE.Vector3()).add(new THREE.Vector3(0,.4,0)).toArray() as [number,number,number]} text={current.label} kind="secondary"/>}
   <ContactShadows frames={1} position={[0,-1.3,0]} opacity={.25} scale={8} blur={2.5} resolution={128}/><OrbitControls makeDefault enableDamping enablePan minDistance={1} maxDistance={14}/>
   <AssemblyState root={root} parts={parts} view={view} hover={hover} focus={focus} reset={reset} revision={revision} outer={outer} groups={groups}/>
   {step&&<EducationalFlow root={root} from={meshFor(step.component)} to={meshFor(step.next)} playing={flowPlaying}/>}
   {mechanics&&<MechanicsMotion root={root} id={mechanics.id} point={mechanics.point}/>}
   <FrameReady available={bundle.render.kind!=='glb'||asset==='glb'} requiredObject={parts[0]?.id} onRendered={onRendered} revision={bundle.render.asset_url??undefined}/>
  </Canvas>
  {teaching&&view.show_anatomy_labels!==false&&controls.map((p,i)=><button type="button" key={p.id} aria-label={`Label ${p.label}`} onClick={()=>select(p.id)} onMouseEnter={()=>setHover(p.id)} onMouseLeave={()=>setHover('')} style={{position:'absolute',top:65+Math.floor(i/2)*44,[i%2?'right':'left']:12,zIndex:2,maxWidth:'43%',padding:'6px 10px',borderRadius:6,border:'1px solid #9daea4',background:'#eef5ed',color:'#203c32'}}>{p.label}</button>)}
  {hovered&&<div className="core-hover-label">{hovered.label}</div>}
  <div className="scene-bottom"><span>Drag to rotate &middot; scroll to zoom &middot; right-drag to pan &middot; click to inspect</span><button type="button" className="scene-tool" aria-label="Reset generated scene" onClick={()=>{setFocus(null);setReset(v=>v+1);}}>Reset</button></div>
  {bundle.render.kind==='glb'&&asset==='fallback'&&<div className="neuron-asset-notice" role="alert">Generated GLB could not be loaded. No successful render is claimed.</div>}
 </div>
 <section className="panel apparatus-panel"><h3>Inspect the structure</h3>{biology&&<><label>Learning view <select aria-label="Anatomy learning view" value={mode} onChange={e=>{setFocus(null);setView(v=>({...v,education_mode:e.target.value as 'beginner'|'advanced',selected_component_id:null,hidden_component_ids:[]}));}}><option value="beginner">Simple anatomy</option><option value="advanced">Advanced anatomy</option></select></label><label><input type="checkbox" aria-label="Show anatomy labels" checked={view.show_anatomy_labels!==false} onChange={e=>setView(v=>({...v,show_anatomy_labels:e.target.checked}))}/>Show anatomy labels</label><label><input type="checkbox" checked={view.focus_on_select!==false} onChange={e=>setView(v=>({...v,focus_on_select:e.target.checked}))}/>Focus camera on selection</label><label><input type="checkbox" aria-label="Detailed source parts" checked={detail} onChange={e=>setDetail(e.target.checked)}/>Detailed source parts</label>{!groups.length&&<p>Simple anatomical regions have no verified mesh mapping for this source. Open detailed source parts to inspect its identified meshes; no independent region segmentation is claimed.</p>}</>}<div className="anatomy-options">{controls.map(n=><button type="button" key={n.id} className={n.id===current?.id?'active':''} onClick={()=>select(n.id)}>{n.label}</button>)}</div>
  {bundle.asset?.subject==='biology'&&<div><h4>Recognized diagram labels</h4>{bundle.analysis.components.map(c=>{const node=bundle.component_bindings[c.id]?.node;return <span key={c.id}><button type="button" aria-label={`Inspect diagram ${c.label}`} disabled={!node} onClick={()=>node&&select(node)}>{c.label}</button>{!node&&<small> Not present or not identifiable in source model. </small>}</span>;})}</div>}
  {bundle.asset?.molecular_data&&<label>Molecular display<select aria-label="Molecular display" value={view.molecule_style??'ball_stick'} onChange={e=>setView(v=>({...v,molecule_style:e.target.value as 'ball_stick'|'space_filling'}))}><option value="ball_stick">Ball and stick</option><option value="space_filling">Space filling</option></select></label>}
  <p className="diagram-guide" role="status">{current?`${current.label}: ${current.explanation??'Interpreted component; geometry and hidden depth are approximate.'}`:'Select a component to focus the camera and read its description.'}</p>
  <div className="generic-view-tools">{current&&<button type="button" className="button outline small" onClick={()=>setFocus({id:current.id,nonce:performance.now()})}>Focus selected part</button>}{!mechanics&&<button type="button" className="button outline small" aria-pressed={view.exploded} onClick={()=>{setFocus(null);setView(v=>({...v,exploded:!v.exploded}));}}>{view.exploded?'Restore assembly':'Explode components'}</button>}<button type="button" className="text-button" onClick={()=>setView(v=>({...v,hidden_component_ids:[]}))}>Show all components</button></div>
  <div className="generic-visibility">{controls.map(p=><label key={p.id}><input type="checkbox" aria-label={`Show ${p.label}`} checked={!view.hidden_component_ids.includes(p.id)} onChange={()=>{setFocus(null);setView(v=>({...v,selected_component_id:v.selected_component_id===p.id?null:v.selected_component_id,hidden_component_ids:v.hidden_component_ids.includes(p.id)?v.hidden_component_ids.filter(id=>id!==p.id):[...v.hidden_component_ids,p.id]}));}}/>{p.label}</label>)}</div>
  <p>{bundle.render.annotation}</p>
 </section>
 {step&&<section className="panel apparatus-panel"><h3>Blood-flow direction</h3><p>Educational direction guide only. Arrows connect source component centers; they are not blood-particle paths. No pressure, velocity, volume or heartbeat is simulated.</p><p data-testid="biological-process-step">{step.text}</p><button type="button" className="button outline small" onClick={()=>setFlowPlaying(v=>!v)}>{flowPlaying?'Pause educational flow':'Start educational flow'}</button><button type="button" className="button outline small" onClick={()=>{const next=(processStep+1)%process.length;setProcessStep(next);select(meshFor(process[next].component));}}>Next flow step</button><button type="button" className="text-button" onClick={()=>setView(v=>({...v,hidden_component_ids:bundle.asset!.components.filter(c=>['left_atrium','right_atrium','left_ventricle','right_ventricle','septum'].includes(c.id)).map(c=>c.mesh_id)}))}>Inspect valves</button></section>}
 {bundle.asset?.molecular_data&&<MolecularCalculations asset={bundle.asset} initial={view.calculations} onChange={calculations=>setView(v=>({...v,calculations}))}/>}
 <section className="panel apparatus-panel"><h3>Diagram guide</h3><p>Local structural guide. {readOnly?'Interpretation and geometry came from the uploaded image; the scientific notes below have not been independently validated.':''}</p>
  <p>{bundle.analysis.components.map(c=>c.label).join(' · ')}. {bundle.analysis.uncertainty}</p>
  {readOnly?.scientific_principles.length? <><h4>Interpreted scientific principles</h4><ul>{readOnly.scientific_principles.map((p,i)=><li key={i}>{p}</li>)}</ul></>:null}
  {readOnly?.uncertain_details.length?<><h4>Uncertain or inferred details</h4><ul>{readOnly.uncertain_details.map((p,i)=><li key={i}>{p}</li>)}</ul></>:null}
  <p>{mechanics?'Motion follows the exact ideal mechanical solver shown below. Display geometry does not determine the calculated result.':'No dynamical solver is attached to this visualization. Source geometry or inferred depth should not be treated as a measured reconstruction.'} The existing AI lab partner remains available in the original equation-driven labs.</p><a className="text-button" href="#/library">Open equation-driven labs and lab partner</a>
 </section></div>;
}
