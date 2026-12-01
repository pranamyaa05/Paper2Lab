import { Component, Suspense, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { Canvas, useFrame, useThree, type ThreeEvent } from '@react-three/fiber';
import { ContactShadows, Environment, Lightformer, Line, OrbitControls, RoundedBox } from '@react-three/drei';
import * as THREE from 'three';
import {SceneLabel} from './lab/SceneLabel';
import { DiagramArt } from './DiagramArt';
import { Rotate3D, Maximize2 } from 'lucide-react';
import type { ExperimentId, Parameters, PendulumParams, IndicatorParams, NeuronParams, Point } from '../science/types';
import { anatomy, overBeaker, useApparatus, type XYZ } from '../labState';
import { apparatusPlane, angleFromPoint, pipetteFromPoint } from './lab/interactionMath';
import Asset from './lab/Asset';
import FrameReady from './lab/FrameReady';
import AnatomicalNeuron from './lab/AnatomicalNeuron';
import { axonPoint, neuronWorld, type NeuronView } from './lab/neuronGeometry';
import Bench from './lab/Bench';
import { GlassMaterial, MetalMaterial, LiquidMaterial } from './lab/Materials';

const navy = '#152034';
const gold = '#d9b275';
type SceneActions={modelAssetUrl?:string;onRendered?:()=>void;onReleaseAngle?:(angle:number)=>void;onPause?:()=>void;onDispense?:()=>void;onInspect?:(name:string,probe?:number)=>void;onDrag?:(active:boolean)=>void;interactive?:boolean;onAssetStatus?:(status:'glb'|'procedural'|'fallback')=>void;indicatorPresent?:boolean;onAddIndicator?:()=>void};
function capture(event:ThreeEvent<PointerEvent>,hold:boolean){const target=event.target as unknown as {setPointerCapture:(id:number)=>void;releasePointerCapture:(id:number)=>void;hasPointerCapture?:(id:number)=>boolean};if(hold)target.setPointerCapture(event.pointerId);else if(!target.hasPointerCapture || target.hasPointerCapture(event.pointerId))target.releasePointerCapture(event.pointerId);}
function lockOrbit(controls:unknown,locked:boolean){if(controls && typeof controls==='object' && 'enabled' in controls)(controls as {enabled:boolean}).enabled=!locked;}

function ProjectionTargets({outer,id,point,params}:{outer:React.RefObject<HTMLDivElement|null>;id:ExperimentId;point:Point;params:Parameters}){
  const pipette=useApparatus(s=>s.position),{camera,size,gl}=useThree();const frames=useRef(0);
  useFrame(({scene})=>{
    if(!outer.current)return;
    outer.current.dataset.frames=String(++frames.current);outer.current.dataset.drawCalls=String(gl.info.render.calls);outer.current.dataset.triangles=String(gl.info.render.triangles);
    outer.current.dataset.renderTime=String(point.t);
    outer.current.dataset.canvasId=scene.uuid;outer.current.dataset.camera=camera.position.toArray().map(n=>n.toFixed(4)).join(',');
    if(id==='indicator'){
      const solution=scene.getObjectByName('CalculatedSolutionVolume') as THREE.Mesh<THREE.BufferGeometry,THREE.MeshStandardMaterial>|undefined;
      if(solution)outer.current.dataset.solutionColor=solution.material.color.getHexString();
    }
    const targets:Record<string,THREE.Vector3>={};
    if(id==='pendulum'){const p=params as PendulumParams,a=point.value*Math.PI/180,L=p.length*.85;targets.bob=new THREE.Vector3(Math.sin(a)*L,1.75-Math.cos(a)*L,0);targets.pivot=new THREE.Vector3(0,1.75,0);}
    if(id==='indicator'){targets.pipette=new THREE.Vector3(pipette[0],pipette[1]-.55,pipette[2]);targets.beaker=new THREE.Vector3(0,1.95,0);targets.indicatorBottle=new THREE.Vector3(1.1,-.84,1.15);}
    if(id==='neuron')for(const i of [0,8,16,23]){
      // Spatial targets become meaningful only after the actual mesh has rendered and fitted.
      if(Number(outer.current.dataset.activityShaders)>0)targets[`axon${i}`]=neuronWorld(axonPoint(i/23));
      else delete outer.current.dataset[`axon${i}`];
    }
    for(const [key,value]of Object.entries(targets)){value.project(camera);const coords=`${((value.x+1)*size.width/2).toFixed(1)},${((-value.y+1)*size.height/2).toFixed(1)}`;if(outer.current.dataset[key]!==coords)outer.current.dataset[key]=coords;}
  });return null;
}
function FocusRig({target,distance=4}:{target:XYZ|null;distance?:number}){
  const {camera,controls,invalidate}=useThree();const desired=useRef<{camera:THREE.Vector3;target:THREE.Vector3}|null>(null);
  useEffect(()=>{if(!target || !controls || !('target'in controls))return;const orbit=controls as unknown as {target:THREE.Vector3};const focus=new THREE.Vector3(...target);const offset=camera.position.clone().sub(orbit.target).multiplyScalar(.8);offset.setLength(distance);desired.current={camera:focus.clone().add(offset),target:focus};invalidate();},[target,distance,controls,camera,invalidate]);
  useFrame((_,dt)=>{if(!desired.current || !controls || !('target'in controls))return;const orbit=controls as unknown as {target:THREE.Vector3;update:()=>void};const alpha=1-Math.exp(-8*dt);camera.position.lerp(desired.current.camera,alpha);orbit.target.lerp(desired.current.target,alpha);orbit.update();if(camera.position.distanceTo(desired.current.camera)<.01)desired.current=null;else invalidate();});return null;
}

function FitNeuron() {
  const { camera, size, controls } = useThree();
  useEffect(() => {
    camera.position.set(-.6, 1.4, Math.max(7.4, 11.8 / (size.width / size.height)));
    camera.lookAt(-.6, .1, 0);
    if(controls&&'target' in controls)(controls as unknown as {target:THREE.Vector3}).target.set(-.6,.1,0);
    if (controls && 'update' in controls && typeof controls.update === 'function') controls.update();
  }, [camera, size.width, size.height, controls]);
  return null;
}

function Rod({ a, b, radius = 0.025, color = '#b6c6d7' }: { a: THREE.Vector3; b: THREE.Vector3; radius?: number; color?: string }) {
  const midpoint = a.clone().add(b).multiplyScalar(0.5);
  const quaternion = new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 1, 0), b.clone().sub(a).normalize());
  return <mesh position={midpoint} quaternion={quaternion} castShadow><cylinderGeometry args={[radius, radius, a.distanceTo(b), 16]} /><meshStandardMaterial color={color} metalness={0.65} roughness={0.3} /></mesh>;
}

function PendulumScene({ params, point, labels = true, ...actions }: { params: PendulumParams; point: Point; labels?: boolean } & SceneActions) {
  const [preview,setPreview]=useState<number|null>(null),drag=useRef(false),last=useRef(0);const {controls,invalidate}=useThree();
  const angle = (preview??point.value) * Math.PI / 180;
  const length = params.length * 0.85;
  const pivot = new THREE.Vector3(0, 2.05, 0);
  const bob = new THREE.Vector3(Math.sin(angle) * length, 2.05 - Math.cos(angle) * length, 0);
  const radius = 0.13 + Math.cbrt(params.mass) * 0.1;
  const arc = Array.from({ length: 61 }, (_, i) => {
    const a = (i / 60 - 0.5) * 2 * params.angle * Math.PI / 180;
    return new THREE.Vector3(Math.sin(a) * length, 2.05 - Math.cos(a) * length, 0);
  });
  const move=(e:ThreeEvent<PointerEvent>)=>{if(!drag.current)return;e.stopPropagation();const hit=e.ray.intersectPlane(apparatusPlane,new THREE.Vector3());if(hit){last.current=angleFromPoint(hit);setPreview(last.current);invalidate();}};
  const finish=(e:ThreeEvent<PointerEvent>)=>{if(!drag.current)return;e.stopPropagation();drag.current=false;capture(e,false);lockOrbit(controls,false);actions.onDrag?.(false);setPreview(null);actions.onReleaseAngle?.(last.current);};
  return <group name="PendulumApparatus" position={[0, -0.3, 0]}>
    <mesh position={[0, -0.65, 0]} receiveShadow><boxGeometry args={[3.5, 0.13, 1.5]} /><meshStandardMaterial color="#344255" metalness={0.7} roughness={0.35} /></mesh>
    {[-1.5, 1.5].map(x => <group key={x}><Rod a={new THREE.Vector3(x, -0.6, -0.3)} b={new THREE.Vector3(x, 2.25, -0.3)} radius={0.045} /><mesh position={[x, -0.53, -0.3]}><cylinderGeometry args={[0.15, 0.17, 0.12, 32]} /><meshStandardMaterial color={gold} metalness={0.8} roughness={0.25} /></mesh></group>)}
    <Rod a={new THREE.Vector3(-1.5, 2.25, -0.3)} b={new THREE.Vector3(1.5, 2.25, -0.3)} radius={0.055} />
    <Rod a={new THREE.Vector3(0, 2.25, -0.3)} b={pivot} radius={0.04} color={gold} />
    <mesh name="PendulumPivot" position={pivot}><sphereGeometry args={[0.085, 24, 24]} /><meshStandardMaterial color={gold} metalness={0.85} roughness={0.2} /></mesh>
    <Line name="PendulumString" points={[pivot, bob]} lineWidth={2} color="#e1e9ed" />
    <Line points={arc} color="#a4bdcf" lineWidth={1} transparent opacity={0.22} dashed dashSize={0.04} gapSize={0.06} />
    <Line points={[pivot, new THREE.Vector3(0, 2.05 - length, 0)]} color="#b9c7cc" lineWidth={1} transparent opacity={0.18} dashed dashSize={0.05} gapSize={0.06} />
    <mesh name="PendulumBob" position={bob} castShadow onPointerDown={e=>{if(!actions.interactive)return;e.stopPropagation();actions.onPause?.();drag.current=true;last.current=point.value;setPreview(point.value);lockOrbit(controls,true);actions.onDrag?.(true);capture(e,true);}} onPointerMove={move} onPointerUp={finish} onPointerOver={e=>{if(actions.interactive){e.stopPropagation();document.body.style.cursor='grab';}}} onPointerOut={()=>{document.body.style.cursor='';}}><sphereGeometry args={[radius, 40, 32]} /><meshStandardMaterial color={preview===null?gold:'#f0d5a2'} metalness={0.88} roughness={0.19} emissive={preview===null?'#000000':'#865e22'} emissiveIntensity={.3}/></mesh>
    {labels && <><SceneLabel position={[0.2, 1.65, 0]} text={`${(preview??point.value).toFixed(1)}°`} /><SceneLabel position={[1.75, 0.7, -0.3]} kind="secondary" text={`L = ${params.length.toFixed(2)} m`} /><SceneLabel position={[bob.x, bob.y - radius - 0.3, 0]} kind="secondary" text={`${params.mass.toFixed(1)} kg`} />
      {Array.from({length:19},(_,i)=>{const a=(i*10-90)*Math.PI/180,r=.47;return <group key={i}><Line points={[[Math.sin(a)*r,2.05-Math.cos(a)*r,.015],[Math.sin(a)*(r+.055),2.05-Math.cos(a)*(r+.055),.015]]} color="#7f9ca9" lineWidth={1}/>{i%3===0 && <SceneLabel position={[Math.sin(a)*.66,2.05-Math.cos(a)*.66,.02]} text={`${i*10-90}`} kind="graduation"/>}</group>;})}
      <Line points={Array.from({length:61},(_,i)=>{const a=(i*3-90)*Math.PI/180;return [Math.sin(a)*.48,2.05-Math.cos(a)*.48,.01] as XYZ;})} color="#658292" lineWidth={1}/>
      <group name="MeterRuler" position={[-1.78,.775,.15]}><RoundedBox args={[.16,2.55,.025]} radius={.015}><meshStandardMaterial color="#c4c9b3" roughness={.65}/></RoundedBox>{Array.from({length:16},(_,i)=><group key={i}><Line points={[[-.08,1.275-i*.17,.02],[i%5===0?.055:-.015,1.275-i*.17,.02]]} color="#3e5147" lineWidth={1}/>{i%5===0&&<SceneLabel position={[.22,1.275-i*.17,.02]} text={`${i*20} cm`} kind="graduation"/>}</group>)}</group>
      <SceneLabel position={[-.75,-.4,.5]} text={`t = ${point.t.toFixed(2)} s`} kind="secondary"/>
    </>}
  </group>;
}

function Beaker({ position, fraction, volume, small = false }: { position: [number, number, number]; fraction: number; volume: number; small?: boolean }) {
  const profile = useMemo(() => [new THREE.Vector2(0, 0), new THREE.Vector2(0.76, 0), new THREE.Vector2(0.79, 0.06), new THREE.Vector2(0.79, 2.15), new THREE.Vector2(0.83, 2.2), new THREE.Vector2(0.75, 2.2), new THREE.Vector2(0.73, 2.12), new THREE.Vector2(0.73, 0.08), new THREE.Vector2(0, 0.08)], []);
  const liquidHeight = volume / 250 * 1.95;
  const color = `#${new THREE.Color('#afcedc').lerp(new THREE.Color('#eb3891'), Math.min(1, Math.sqrt(fraction))).getHexString()}`;
  return <group position={position} scale={small ? 0.65 : 1}>
    <Asset name="beaker" fallback={<mesh name="BeakerGlass" castShadow renderOrder={2}><latheGeometry args={[profile, 48]} /><GlassMaterial /></mesh>} />
    <mesh name="CalculatedSolutionVolume" position={[0, 0.08 + liquidHeight / 2, 0]}><cylinderGeometry args={[0.725, 0.725, liquidHeight, 48]} /><LiquidMaterial color={color} /></mesh>
    <mesh position={[0, 0.08 + liquidHeight, 0]} rotation={[-Math.PI / 2, 0, 0]}><circleGeometry args={[0.725, 64]} /><meshStandardMaterial color={color} metalness={0.25} roughness={0.15} transparent opacity={0.9} /></mesh>
    {[50, 100, 150, 200].map(v => <group key={v}><Line points={[[-0.25, 0.08 + v / 250 * 1.95, 0.755], [0.1, 0.08 + v / 250 * 1.95, 0.755]]} color="#d8e7eb" lineWidth={1} transparent opacity={0.6} />{!small && <SceneLabel position={[0.27, 0.08 + v / 250 * 1.95, 0.78]} text={String(v)} kind="graduation" />}</group>)}
    <mesh position={[0, 2.17, 0]} rotation={[Math.PI / 2, 0, 0]}><torusGeometry args={[0.79, 0.025, 12, 64]} /><meshPhysicalMaterial color="#d7ecf6" metalness={0.1} roughness={0.1} transparent opacity={0.7} /></mesh>
  </group>;
}

function Drop({ trigger, position }: { trigger: number; position:XYZ }) {
  const ref = useRef<THREE.Mesh>(null);
  const start = useRef(0), previous = useRef(trigger);
  useFrame(({ clock, invalidate }) => {
    if (trigger !== previous.current) { start.current = clock.elapsedTime; previous.current = trigger; }
    if (!ref.current) return;
    const elapsed = clock.elapsedTime - start.current;
    ref.current.visible = trigger > 0 && overBeaker(position) && elapsed < 0.6;
    ref.current.position.set(position[0],position[1]-elapsed*3,position[2]);
    if(trigger>0 && overBeaker(position) && elapsed<.6)invalidate();
  });
  return <mesh ref={ref} position={[0, 2.7, 0]} visible={false} scale={[0.065, 0.11, 0.065]}><sphereGeometry args={[1, 16, 16]} /><meshPhysicalMaterial color="#c5e6ef" transparent opacity={0.9} roughness={0.05} /></mesh>;
}

function ChemistryScene({ params, point, ...actions }: { params: IndicatorParams; point: Point } & SceneActions) {
  const tool=useApparatus(),drag=useRef(false),offset=useRef(new THREE.Vector3());const {controls}=useThree();
  const indicatorPresent=actions.indicatorPresent??tool.indicatorPresent;
  const begin=(e:ThreeEvent<PointerEvent>)=>{if(!actions.interactive)return;e.stopPropagation();const hit=e.ray.intersectPlane(apparatusPlane,new THREE.Vector3());if(!hit)return;offset.current.copy(hit).sub(new THREE.Vector3(tool.position[0],tool.position[1]-1.15,0));drag.current=true;tool.select('Pipette');actions.onPause?.();actions.onDrag?.(true);lockOrbit(controls,true);capture(e,true);};
  const move=(e:ThreeEvent<PointerEvent>)=>{if(!drag.current)return;e.stopPropagation();const hit=e.ray.intersectPlane(apparatusPlane,new THREE.Vector3());if(hit)tool.move(pipetteFromPoint(hit,offset.current));};
  const end=(e:ThreeEvent<PointerEvent>)=>{if(!drag.current)return;e.stopPropagation();drag.current=false;capture(e,false);lockOrbit(controls,false);actions.onDrag?.(false);};
  const bottle=(reagent:'acid'|'base',position:XYZ)=><group name={reagent==='acid'?'HClReagent':'NaOHReagent'} position={position} onClick={e=>{if(!actions.interactive)return;e.stopPropagation();tool.configure({reagent});tool.select(reagent==='acid'?'HClReagent':'NaOHReagent');}}>
    <Asset name="reagent-container" fallback={<><mesh position={[0,.48,0]}><cylinderGeometry args={[.27,.32,.96,32]}/><meshPhysicalMaterial color={reagent==='acid'?'#875132':'#8aabba'} roughness={.2} metalness={.12} transparent opacity={.9}/></mesh><mesh position={[0,1.04,0]}><cylinderGeometry args={[.18,.18,.22,24]}/><meshStandardMaterial color={tool.reagent===reagent?'#a8d9b7':'#b9c7c4'} roughness={.5}/></mesh></>}/>
    <SceneLabel position={[0,.48,.34]} text={`${reagent==='acid'?'HCl':'NaOH'} ${tool.reagent===reagent?'[selected]':''}`} kind="bottle"/>
    {tool.reagent===reagent&&<mesh rotation={[Math.PI/2,0,0]} position={[0,.025,0]}><torusGeometry args={[.4,.018,8,32]}/><meshBasicMaterial color="#9ce8bb"/></mesh>}
  </group>;
  return <group name="ChemistryLaboratory" position={[0, -1.15, 0]}>
    <mesh position={[0, -0.12, 0]} receiveShadow><cylinderGeometry args={[1.4, 1.48, 0.24, 64]} /><meshStandardMaterial color="#344255" roughness={0.35} metalness={0.6} /></mesh>
    <Beaker position={[0, 0.02, 0]} volume={point.volume || 25} fraction={!indicatorPresent||point.value < 8.2 ? 0 : point.fraction || 0} />
    <group name="Pipette" position={tool.position} onPointerDown={begin} onPointerMove={move} onPointerUp={end} onPointerOver={()=>{if(actions.interactive)document.body.style.cursor='grab';}} onPointerOut={()=>{document.body.style.cursor='';}}>
      <Asset name="pipette" fallback={<><mesh position={[0,.6,0]}><cylinderGeometry args={[.075,.05,.95,24]}/><GlassMaterial/></mesh><mesh position={[0,1.2,0]} scale={[1,1.2,1]}><sphereGeometry args={[.145,20,16]}/><meshStandardMaterial color={tool.selected==='Pipette'?'#9bcbae':'#66888c'} roughness={.6}/></mesh><mesh position={[0,.075,0]} rotation={[0,0,Math.PI]}><coneGeometry args={[.045,.15,16]}/><GlassMaterial/></mesh></>}/>
      {tool.contents&&<mesh name="MeasuredPipetteLiquid" position={[0,.2+tool.contents.volume/5*.35,0]}><cylinderGeometry args={[.04,.03,tool.contents.volume/5*.7,16]}/><meshBasicMaterial color="#c3e4eb" transparent opacity={.65}/></mesh>}
      <SceneLabel position={[.48,.9,0]} kind="secondary" text={tool.contents?`${tool.contents.volume} mL loaded`:'Empty pipette'}/>
    </group>
    <Drop trigger={params.additions.length} position={tool.position} />
    {bottle('acid',[-1.65,.02,-.7])}{bottle('base',[1.65,.02,-.7])}
    <group name="PhenolphthaleinIndicatorBottle" position={[1.1,.02,1.15]} onClick={event=>{if(!actions.interactive||indicatorPresent)return;event.stopPropagation();actions.onAddIndicator?.();}}>
      <mesh position={[0,.29,0]} castShadow><cylinderGeometry args={[.17,.2,.58,32]}/><meshPhysicalMaterial color="#9a623c" roughness={.28} metalness={0} transparent opacity={.88}/></mesh>
      <mesh position={[0,.65,0]}><cylinderGeometry args={[.1,.12,.18,24]}/><meshStandardMaterial color="#354950" roughness={.8}/></mesh>
      <mesh position={[0,.78,0]} scale={[1,1.35,1]}><sphereGeometry args={[.09,20,12]}/><meshStandardMaterial color="#25383d" roughness={.85}/></mesh>
      <SceneLabel position={[0,.29,.22]} text="Phenolphthalein" kind="bottle"/>
      <SceneLabel position={[0,1.02,0]} text={indicatorPresent?'Trace indicator present':'Click to add trace indicator'} kind="secondary"/>
    </group>
    <group name="MeasuringCylinder" position={[-2.5,.02,.25]}>
      <Asset name="measuring-cylinder" fallback={<><mesh position={[0,.85,0]}><cylinderGeometry args={[.19,.19,1.7,32,1,true]}/><GlassMaterial/></mesh><mesh position={[0,.035,0]}><cylinderGeometry args={[.38,.38,.07,32]}/><GlassMaterial/></mesh></>}/>
      {[10,20,30,40,50].map(v=><group key={v}><Line points={[[-.13,.1+v/50*1.5,.195],[.05,.1+v/50*1.5,.195]]} color="#cedfe4" lineWidth={1}/><SceneLabel position={[.28,.1+v/50*1.5,.195]} text={String(v)} kind="graduation"/></group>)}
    </group>
    <group name="DigitalPHMeter" position={[2.2,.3,.65]}><RoundedBox args={[.8,.5,.25]} radius={.06}><meshStandardMaterial color="#2f494c" roughness={.45}/></RoundedBox><SceneLabel position={[0,.04,.15]} text={`pH ${point.value.toFixed(2)}`}/><Line points={[[0,.25,0],[-.3,.9,-.2],[-1.4,1.35,-.5]]} color="#495f63" lineWidth={2}/></group>
    <SceneLabel position={[0, -0.4, 0]} text={`${(point.volume || 25).toFixed(2)} mL · pH ${point.value.toFixed(2)}`} />
  </group>;
}

class SceneBoundary extends Component<{ children: ReactNode; fallback: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  render() { return this.state.failed ? this.props.fallback : this.props.children; }
}

function FlatScene({ id, point }: { id: ExperimentId; point: Point }) {
  return <div className="flat-scene"><DiagramArt id={id} /><p>3D rendering unavailable on this device</p><strong>{id === 'pendulum' ? `${point.value.toFixed(1)}°` : id === 'indicator' ? `pH ${point.value.toFixed(2)}` : `u = ${point.value.toFixed(2)}`}</strong><span>Calculated readings and graphs are fully interactive.</span></div>;
}

export default function Scene({ id, params, point, hero = false, interactive=true, ...actions }: { id: ExperimentId; params: Parameters; point: Point; hero?: boolean } & SceneActions) {
  const outer = useRef<HTMLDivElement>(null);
  const [cameraKey, setCameraKey] = useState(0),[dragging,setDragging]=useState(false),[focus,setFocus]=useState<XYZ|null>(null),[assetStatus,setAssetStatus]=useState<'glb'|'procedural'|'fallback'>('procedural');
  const tool=useApparatus();
  const [neuronView,setNeuronView]=useState<NeuronView>('activity'),[focusDistance,setFocusDistance]=useState(4);
  const focusNeuron=(position:XYZ,distance:number)=>{setFocus(position);setFocusDistance(distance);};
  const changeNeuronView=(view:NeuronView)=>{setNeuronView(view);if(view==='synapse')focusNeuron([3.8,.88,0],1.6);else if(view==='cutaway')focusNeuron([-2.35,.15,0],3.4);else{setFocus(null);setCameraKey(k=>k+1);}};
  useEffect(()=>()=>{document.body.style.cursor='';},[]);
  const status=(s:'glb'|'procedural'|'fallback')=>{setAssetStatus(previous=>s==='fallback' || previous==='fallback'?'fallback':s==='glb'?'glb':previous);actions.onAssetStatus?.(s);};
  const canInteract=interactive && !hero;
  const focusSelected=()=>{if(id==='neuron'){const p=anatomy[tool.selected]?.position;const target=p?neuronWorld(new THREE.Vector3(...p)):neuronWorld(axonPoint(tool.probe/23));focusNeuron(target.toArray() as XYZ,tool.selected==='Terminal'?2:3.1);}else if(id==='indicator')setFocus([0,0,0]);else setFocus([0,.5,0]);};
  const fallback = <FlatScene id={id} point={point} />;
  return <div className={`scene ${id==='neuron'?'neuron-exhibit':''} ${hero ? 'hero-scene' : ''} ${dragging?'is-dragging':''}`} ref={outer} data-testid="science-scene" data-asset-mode={assetStatus} data-indicator-present={id==='indicator'?actions.indicatorPresent??tool.indicatorPresent:undefined} tabIndex={canInteract?0:-1} role="group" aria-label={`${id} interactive laboratory`} onKeyDown={e=>{if(e.target!==e.currentTarget||!canInteract)return;if(id==='indicator'){const [x,y,z]=tool.position;if(e.key==='Enter'){e.preventDefault();tool.fill();}if(e.code==='Space'){e.preventDefault();actions.onDispense?.();}if(e.key.startsWith('Arrow')){e.preventDefault();tool.move([Math.max(-2.8,Math.min(2.8,x+(e.key==='ArrowRight'?.1:e.key==='ArrowLeft'?-.1:0))),Math.max(.5,Math.min(3.35,y+(e.key==='ArrowUp'?.1:e.key==='ArrowDown'?-.1:0))),z]);}}if(id==='neuron'&&['ArrowLeft','ArrowRight'].includes(e.key)){e.preventDefault();const next=Math.max(0,Math.min(23,tool.probe+(e.key==='ArrowRight'?1:-1)));tool.setProbe(next);actions.onInspect?.(`AxonSegment_${String(next).padStart(2,'0')}`,next);}}}>
    <div className="scene-topline"><span className="canvas-tag">{hero ? 'LIVE EXPERIMENT' : 'INTERACTIVE 3D LAB'}</span><span className="scene-dimension">{id === 'neuron' ? 'Anatomical illustration · relative scale' : 'Calculated motion & state'}</span></div>
    {id==='neuron'&&<>
      <div className="neuron-view-switch" role="group" aria-label="Neuron exhibit view">{([['activity','Membrane activity'],['anatomy','Anatomy'],['cutaway','Cell cutaway'],['synapse','Synapse close-up']] as const).map(([key,label])=><button key={key} aria-pressed={neuronView===key} onClick={()=>changeNeuronView(key)}>{label}</button>)}</div>
      <div className="neuron-exhibit-note">{neuronView==='activity'?'Click anatomy to focus · FHN potential u along the axon':neuronView==='anatomy'?'Surface anatomy · cell body, dendrites and insulating myelin':neuronView==='cutaway'?'Sectioned membrane, nucleus and open myelin lamellae': 'Terminal bouton, vesicles and receiving membrane · illustrative'}</div>
      {neuronView==='cutaway'&&<div className="neuron-cutaway-tools"><button onClick={()=>focusNeuron([-2.35,.15,0],3.4)}>Focus cell</button><button onClick={()=>focusNeuron(neuronWorld(axonPoint(.48)).toArray() as XYZ,1.7)}>Myelin layers</button></div>}
      {neuronView==='activity'&&<div className="neuron-activity-legend"><span>u ≤ −1.2</span><i/><span>u ≥ 1.6</span><small>Dimensionless · gold ring = probe</small></div>}
      {assetStatus!=='glb'&&<div className="neuron-asset-notice" role="status">{assetStatus==='fallback'?'Anatomical asset unavailable. Calculations and probe controls remain available.':'Loading the Blender neuron…'}</div>}
    </>}
    <SceneBoundary fallback={fallback}>
      <Suspense fallback={<div className="scene-loading">Preparing your laboratory…</div>}>
        <Canvas key={cameraKey} frameloop="demand" shadows dpr={[1, 1.5]} camera={{ position: id === 'neuron' ? [0.1, 1.8, 10] : id === 'pendulum' ? [2.8, 2.2, 5.2] : [4, 2.8, 7.4], fov: id === 'neuron' ? 46 : 40 }} gl={{ antialias: true, alpha: false, powerPreference: 'high-performance' }} fallback={fallback}>
          <color attach="background" args={[navy]} />
          {id === 'neuron' && <FitNeuron />}
          <ambientLight intensity={id==='neuron'?.35:.65} />
          <hemisphereLight args={['#daedff', '#343a4a', 1.1]} />
          <directionalLight position={[3, 6, 4]} intensity={2.2} color="#ffebcd" castShadow shadow-mapSize={[1024, 1024]} />
          <pointLight position={[-4, 2, -2]} intensity={id==='neuron'?9:35} color="#9ecfff" />
          <pointLight position={[2, 1, 3]} intensity={id==='neuron'?5:12} color="#d4efdc" />
          <Environment frames={1} resolution={64}><Lightformer form="rect" intensity={2} color="#dfedff" scale={[5,3,1]} position={[-3,4,3]} rotation={[0,Math.PI/4,0]}/><Lightformer form="rect" intensity={1.5} scale={[3,5,1]} position={[4,2,-2]} rotation={[0,-Math.PI/2,0]}/></Environment>
          {id === 'pendulum' ? <PendulumScene params={params as PendulumParams} point={point} labels={!hero} {...actions} interactive={canInteract} onDrag={active=>{setDragging(active);actions.onDrag?.(active);}}/> : id === 'indicator' ? <ChemistryScene params={params as IndicatorParams} point={point} {...actions} interactive={canInteract} onDrag={active=>{setDragging(active);actions.onDrag?.(active);}}/> : <AnatomicalNeuron params={params as NeuronParams} point={point} view={neuronView} outer={outer} onInspect={actions.onInspect} interactive={canInteract} onStatus={status} onFocus={focusNeuron} sourceUrl={actions.modelAssetUrl}/>}
          {!hero&&id!=='neuron'&&<group position={[0,id==='pendulum'?.15:0,0]}><Bench chemistry={id==='indicator'} onStatus={status}/></group>}
          {id!=='neuron'&&<gridHelper args={[20, 30, '#2b3d50', '#223247']} position={[0, hero?-1.1:-2.25, 0]} />}
          {id!=='neuron'&&<ContactShadows frames={1} position={[0, hero?-1.1:-2.25, 0]} opacity={0.3} scale={12} blur={2.5} far={5} resolution={128} />}
          <OrbitControls makeDefault enabled={!dragging} enableDamping dampingFactor={.12} enablePan={false} enableZoom={!hero} minDistance={id==='neuron'?1.1:4} maxDistance={16} minPolarAngle={0.25} maxPolarAngle={Math.PI / 2.03} target={[id==='neuron'?-.6:0, id === 'pendulum' ? 0.5 : 0.1, 0]} />
          <FrameReady available={id!=='neuron'||assetStatus==='glb'} requiredObject={id==='neuron'?'AxonMembrane':undefined} onRendered={actions.onRendered}/><FocusRig target={focus} distance={focusDistance}/><ProjectionTargets outer={outer} id={id} params={params} point={point}/>
        </Canvas>
      </Suspense>
    </SceneBoundary>
    <div className="scene-bottom"><span><Rotate3D size={15} />{dragging?'Drag apparatus · release to commit':'Drag the background to orbit'}{!hero&&` · ${assetStatus==='glb'?(id==='neuron'?'Anatomical model loaded':'GLB kit'):assetStatus==='fallback'?'Asset fallback active':'Procedural apparatus'}`}</span><div>{!hero&&<button className="scene-tool" title="Focus selected object" aria-label="Focus selected object" onClick={focusSelected}><SearchIcon/></button>}<button className="scene-tool" title="Reset camera" aria-label="Reset camera" onClick={() => {setFocus(null);setCameraKey(k => k + 1);}}><Rotate3D size={16} /></button>{!hero && <button className="scene-tool" title="Fullscreen lab" aria-label="Fullscreen lab" onClick={() => { if (document.fullscreenElement) void document.exitFullscreen(); else void outer.current?.requestFullscreen?.().catch(() => {}); }}><Maximize2 size={16} /></button>}</div></div>
  </div>;
}
function SearchIcon(){return <svg width="15" height="15" viewBox="0 0 20 20" fill="none" aria-hidden="true"><circle cx="8" cy="8" r="5" stroke="currentColor"/><path d="m12 12 5 5" stroke="currentColor"/></svg>;}
