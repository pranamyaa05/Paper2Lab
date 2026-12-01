import * as THREE from 'three';
import {RoundedBoxGeometry} from 'three/addons/geometries/RoundedBoxGeometry.js';
import type {CoreNode} from './types';
const vector=(a:number[])=>new THREE.Vector3(a[0],a[1],a[2]);
/** Explicit fallback for the same approved scene data used by Blender. */
export function buildThreeScene(nodes:CoreNode[]){
 const root=new THREE.Group(),objects=new Map<string,THREE.Object3D>();
 for(const n of nodes){
  let object:THREE.Object3D;
  if(n.kind==='group')object=new THREE.Group();
  else {
   let geometry:THREE.BufferGeometry;
   if(n.kind==='ellipsoid'||n.kind==='sphere'){
    geometry=new THREE.SphereGeometry(1,40,24,n.cutaway?Math.PI:0,n.cutaway?Math.PI:Math.PI*2);
    const size=n.size??Array(3).fill(n.radius??.4);geometry.scale(size[0],size[1],size[2]);
   }else if(n.kind==='box'){
    const size=n.size??[.5,.5,.5];geometry=new RoundedBoxGeometry(size[0],size[1],size[2],3,Math.min(...size)*.12);
   }else if(n.kind==='cylinder'||n.kind==='cone'){
    const a=vector(n.a!),b=vector(n.b!);geometry=new THREE.CylinderGeometry(n.kind==='cone'?0:n.radius??.05,n.radius??.05,a.distanceTo(b),24);
   }else if(n.kind==='tube'||n.kind==='curve'){
    let path:THREE.Curve<THREE.Vector3>;
    if(n.curve_mode==='linear'){const curve=new THREE.CurvePath<THREE.Vector3>();for(let i=1;i<n.points!.length;i++)curve.add(new THREE.LineCurve3(vector(n.points![i-1]),vector(n.points![i])));path=curve;}else path=new THREE.CatmullRomCurve3(n.points!.map(vector));
    geometry=new THREE.TubeGeometry(path,Math.max(32,n.points!.length*10),n.radius??.05,10,false);
   }else if(n.kind==='torus')geometry=new THREE.TorusGeometry(n.radius??.25,n.thickness??.05,12,48);
   else if(n.kind==='extruded_profile'){
    const shape=new THREE.Shape(n.profile!.map(p=>new THREE.Vector2(p[0],p[1])));shape.closePath();geometry=new THREE.ExtrudeGeometry(shape,{depth:n.depth??1,bevelEnabled:false,steps:1});geometry.translate(0,0,-(n.depth??1)/2);
   }
   else {
    const shape=new THREE.Shape(),start=(n.start??0)*Math.PI/180,end=(n.end??180)*Math.PI/180;
    shape.absarc(0,0,n.outer??1,start,end,false);shape.lineTo(Math.cos(end)*(n.inner??.8),Math.sin(end)*(n.inner??.8));shape.absarc(0,0,n.inner??.8,end,start,true);shape.closePath();
    geometry=new THREE.ExtrudeGeometry(shape,{depth:n.depth??.5,bevelEnabled:true,bevelThickness:.012,bevelSize:.012,bevelSegments:2,curveSegments:24});geometry.translate(0,0,-(n.depth??.5)/2);
   }
   const material=new THREE.MeshStandardMaterial({color:n.color??'#aab9bb',roughness:n.roughness??(n.tissue?.65:.45),metalness:n.metalness??0,transparent:(n.opacity??1)<1,opacity:n.opacity??1,depthWrite:(n.opacity??1)===1,side:THREE.DoubleSide});
   const mesh=new THREE.Mesh(geometry,material);mesh.castShadow=(n.opacity??1)>.8;mesh.receiveShadow=true;object=mesh;
   if(n.kind==='cylinder'||n.kind==='cone'){
    const a=vector(n.a!),b=vector(n.b!);object.position.copy(a).add(b).multiplyScalar(.5);object.quaternion.setFromUnitVectors(new THREE.Vector3(0,1,0),b.sub(a).normalize());
   }
  }
  object.name=n.id;if(n.position)object.position.copy(vector(n.position));if(n.scale)object.scale.copy(vector(n.scale));if(n.rotation)object.rotation.set(n.rotation[0],n.rotation[1],n.rotation[2]);
  (n.parent_id?objects.get(n.parent_id)??root:root).add(object);objects.set(n.id,object);
 }
 return root;
}
export function disposeScene(root:THREE.Group){root.traverse(object=>{if(object instanceof THREE.Mesh){object.geometry.dispose();for(const material of Array.isArray(object.material)?object.material:[object.material])material.dispose();}});}
