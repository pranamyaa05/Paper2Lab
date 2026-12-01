import { useCallback, useEffect, useMemo, useRef, useState, type RefObject } from 'react';
import { useFrame, useThree, type ThreeEvent } from '@react-three/fiber';
import * as THREE from 'three';
import Asset from './Asset';
import { activityAt, axonPoint, axonTangent, nearestAxonArc, neuronWorld, type NeuronView } from './neuronGeometry';
import { useApparatus, type XYZ } from '../../labState';
import type { NeuronParams, Point } from '../../science/types';

interface Props {
  params:NeuronParams;point:Point;view:NeuronView;interactive:boolean;
  outer:RefObject<HTMLDivElement|null>;
  onStatus:(status:'glb'|'procedural'|'fallback')=>void;
  onInspect?:(name:string,probe?:number)=>void;
  onFocus:(position:XYZ,distance:number)=>void;
  sourceUrl?:string;
}
type SignalUniform={value:number[]};

export default function AnatomicalNeuron({params,point,view,interactive,outer,onStatus,onInspect,onFocus,sourceUrl}:Props) {
  const root=useRef<THREE.Group>(null),asset=useRef<THREE.Group|null>(null);
  const tool=useApparatus(),{invalidate,gl,camera,size,controls}=useThree();
  const [ready,setReady]=useState(false);
  const values=point.state??Array(24).fill(-1.199408);
  const state=useRef({values,view,params});state.current={values,view,params};
  const probe=axonPoint(tool.probe/23),tangent=axonTangent(tool.probe/23);
  const quaternion=useMemo(()=>new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0,0,1),tangent),[tool.probe]);
  const install=useCallback((group:THREE.Group)=>{
    asset.current=group;
    let textures=0,triangles=0,meshes=0;
    group.traverse(obj=>{
      if(!(obj instanceof THREE.Mesh))return;
      meshes++;triangles+=(obj.geometry.index?.count??obj.geometry.getAttribute('position').count)/3;
      obj.castShadow=false;obj.receiveShadow=false;
      const materials=(Array.isArray(obj.material)?obj.material:[obj.material]) as THREE.MeshStandardMaterial[];
      for(const material of materials) {
        if(material.map)textures++;
        material.metalness=0;material.envMapIntensity=.45;
        if(obj.name==='AxonMembrane'||obj.name.startsWith('NodeOfRanvier')) {
          const uniform:SignalUniform={value:state.current.values};
          material.userData.signal=uniform;
          material.onBeforeCompile=shader=>{
            shader.uniforms.neuronU=uniform;
            shader.uniforms.showActivity={value:state.current.view==='activity'?1:0};
            material.userData.showActivity=shader.uniforms.showActivity;
            shader.vertexShader='varying float vNeuronArc;\n'+shader.vertexShader.replace('#include <uv_vertex>','#include <uv_vertex>\nvNeuronArc = uv.x;');
            shader.fragmentShader='varying float vNeuronArc; uniform float neuronU[24]; uniform float showActivity;\n'+shader.fragmentShader.replace('#include <color_fragment>',`#include <color_fragment>
              float p = clamp(vNeuronArc,0.0,1.0)*23.0;
              int a = int(floor(p)); int b = min(a+1,23);
              float u = mix(neuronU[a],neuronU[b],fract(p));
              vec3 signalColor = mix(vec3(0.19,0.38,0.55),vec3(0.95,0.57,0.22),smoothstep(-1.2,1.6,u));
              diffuseColor.rgb = mix(diffuseColor.rgb,signalColor*(0.85+0.15*diffuseColor.r),showActivity*0.88);
            `);
          };
          material.customProgramCacheKey=()=> 'paper2lab-continuous-axon-v1';
          material.needsUpdate=true;
        }
        if(obj.name==='CellMembrane'||obj.name==='TerminalBouton_0') {
          // A sectional view is an educational window, not tissue transparency.
          material.side=THREE.DoubleSide;
        }
        if(obj.name==='CellMembrane') {
          const section={value:state.current.view==='cutaway'?1:0};material.userData.section=section;
          material.onBeforeCompile=shader=>{
            shader.uniforms.cellSection=section;
            shader.vertexShader='varying vec3 vCellPosition;\n'+shader.vertexShader.replace('#include <begin_vertex>','#include <begin_vertex>\nvCellPosition = (modelMatrix * vec4(transformed,1.0)).xyz;');
            shader.fragmentShader='varying vec3 vCellPosition; uniform float cellSection;\n'+shader.fragmentShader.replace('#include <clipping_planes_fragment>',`#include <clipping_planes_fragment>
              float bodyWindow = length((vCellPosition.xy-vec2(-2.3736,0.15))/vec2(0.6256,0.6808));
              if(cellSection>0.5 && bodyWindow<0.92 && vCellPosition.z>0.025) discard;
            `);
          };
          material.customProgramCacheKey=()=> 'paper2lab-cell-section-v1';material.needsUpdate=true;
        }
      }
    });
    if(outer.current){outer.current.dataset.neuronMeshes=String(meshes);outer.current.dataset.neuronTriangles=String(Math.round(triangles));outer.current.dataset.neuronTexturedMeshes=String(textures);}
    setReady(true);invalidate();
  },[invalidate,outer]);
  useEffect(()=>{
    if(!ready||!root.current||!(camera instanceof THREE.PerspectiveCamera))return;
    const box=new THREE.Box3().setFromObject(root.current),center=box.getCenter(new THREE.Vector3()),extent=box.getSize(new THREE.Vector3());
    const tan=Math.tan(THREE.MathUtils.degToRad(camera.fov)/2);
    const distance=Math.max(extent.y/(2*tan),extent.x/(2*tan*(size.width/size.height)))*1.3+extent.z/2;
    center.y+=.28;
    camera.position.copy(center).add(new THREE.Vector3(0,.5,distance));camera.lookAt(center);
    if(controls&&'target'in controls){const orbit=controls as unknown as {target:THREE.Vector3;update:()=>void};orbit.target.copy(center);orbit.update();}
    invalidate();
  },[ready,camera,controls,size.width,size.height,invalidate]);
  useEffect(()=>{
    gl.localClippingEnabled=true;
    const group=asset.current;if(!group)return;
    group.traverse(obj=>{
      if(!(obj instanceof THREE.Mesh))return;
      const name=obj.name;
      obj.visible=name.startsWith('Myelin_')?params.myelinated&&!(view==='cutaway'&&name==='Myelin_2'):name.startsWith('CutawayLamella')?params.myelinated&&view==='cutaway':name==='Nucleus'||name==='Nucleolus'?view==='cutaway':name==='SynapticVesicles'||name==='SynapticReceptors'?view==='synapse':name.startsWith('TerminalBouton_')&&view==='synapse'?name==='TerminalBouton_0':true;
      for(const material of (Array.isArray(obj.material)?obj.material:[obj.material]) as THREE.MeshStandardMaterial[]) {
        if(material.userData.showActivity)material.userData.showActivity.value=view==='activity'?1:0;
        if(material.userData.section)material.userData.section.value=view==='cutaway'?1:0;
        if(name.startsWith('Myelin_')) {
          const transparent=view==='activity';
          if(material.transparent!==transparent){material.transparent=transparent;material.needsUpdate=true;}
          material.opacity=transparent?.48:1;material.depthWrite=!transparent;
        }
        const cut=name==='TerminalBouton_0'&&view==='synapse';
        const planes=cut?[new THREE.Plane(new THREE.Vector3(0,0,-1),.015)]:[];
        if((material.clippingPlanes?.length??0)!==planes.length)material.needsUpdate=true;
        material.clippingPlanes=planes;
      }
    });
    if(outer.current)outer.current.dataset.neuronView=view;
    invalidate();
  },[ready,view,params.myelinated,gl,invalidate,outer]);
  useFrame(()=>{
    let compiled=0;
    asset.current?.traverse(obj=>{
      if(!(obj instanceof THREE.Mesh))return;
      for(const material of (Array.isArray(obj.material)?obj.material:[obj.material]) as THREE.MeshStandardMaterial[])if(material.userData.signal){material.userData.signal.value=state.current.values;if(material.userData.showActivity)compiled++;}
    });
    if(outer.current&&ready){outer.current.dataset.activityAtProbe=String(activityAt(state.current.values,tool.probe/23));outer.current.dataset.activityTime=String(point.t);outer.current.dataset.activityShaders=String(compiled);}
  });
  function inspect(event:ThreeEvent<MouseEvent>) {
    if(!interactive||!root.current)return;
    event.stopPropagation();
    const hit=root.current.worldToLocal(event.point.clone()),name=event.object.name;
    let selected=name,index:number|undefined;
    if(name==='AxonMembrane'||name.startsWith('Myelin_')||name.startsWith('NodeOfRanvier')||name.startsWith('Cutaway')) {
      index=Math.round(nearestAxonArc(hit)*23);tool.setProbe(index);
      selected=name.startsWith('Myelin_')||name.startsWith('Cutaway')?'Myelin':name.startsWith('NodeOfRanvier')?'NodeOfRanvier':`AxonSegment_${String(index).padStart(2,'0')}`;
    } else if(name==='CellMembrane')selected=hit.x>-2.1&&Math.abs(hit.y)<.25?'AxonHillock':hit.distanceTo(new THREE.Vector3(-2.58,0,0))<.88?'Soma':'Dendrites';
    else if(name==='Dendrites')selected='Dendrites';
    else if(name.startsWith('Terminal')||name.startsWith('Synaptic')||name==='PostsynapticMembrane'){selected='Terminal';index=23;tool.setProbe(23);}
    else if(name==='Nucleus'||name==='Nucleolus')selected='Soma';
    tool.select(selected);onInspect?.(selected,index);
    const target=selected==='Soma'?new THREE.Vector3(-2.58,0,0):index!==undefined&&selected!=='Terminal'?axonPoint(index/23):hit;
    const world=neuronWorld(target);onFocus(world.toArray() as XYZ,selected==='Soma'?3.1:selected==='Dendrites'?4.1:2.6);
  }
  function hover(event:ThreeEvent<PointerEvent>,active:boolean){
    if(!interactive||!(event.object instanceof THREE.Mesh))return;
    event.stopPropagation();document.body.style.cursor=active?'pointer':'';
    for(const material of (Array.isArray(event.object.material)?event.object.material:[event.object.material]))if(material instanceof THREE.MeshStandardMaterial){material.emissive.set(active?'#8a733e':'#000000');material.emissiveIntensity=active?.08:0;}
    invalidate();
  }
  return <group ref={root} name="AnatomicalNeuron" scale={.92} position={[0,.15,0]} onClick={inspect} onPointerOver={event=>hover(event,true)} onPointerOut={event=>hover(event,false)}>
    <Asset name="neuron" sourceUrl={sourceUrl} onStatus={status=>onStatus(status==='glb'?'glb':'fallback')} update={install} fallback={<group name="NeuronAssetUnavailable"/>}/>
    {ready&&<mesh name="SelectedProbe" position={probe} quaternion={quaternion} renderOrder={20}><torusGeometry args={[.115,.012,8,40]}/><meshBasicMaterial color="#f8d797" depthTest={false} transparent opacity={.95}/></mesh>}
  </group>;
}
