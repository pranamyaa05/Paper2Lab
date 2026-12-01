import {readJson} from '../../api';
import { useEffect, useMemo, useState, type ReactNode } from 'react';
import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { approvedAssetUrl, assetResponse } from '../../diagramStore';
export interface AssetManifest { version:number; generator:string|null; assets:Record<string,string>; }
let manifest:Promise<AssetManifest>|undefined;
const cache=new Map<string,Promise<THREE.Group>>();
function loadManifest() {
  return manifest ??= fetch('/models/manifest.json').then(async r=>{
    if(!r.ok)throw new Error('Asset manifest unavailable');
    const m=await readJson(r);if(m.version!==1 || !m.assets || typeof m.assets!=='object')throw new Error('Invalid asset manifest');return m as AssetManifest;
  }).catch(()=>({version:1,generator:null,assets:{}} as AssetManifest));
}
export default function Asset({name,fallback,onStatus,update,sourceUrl,expectedHash}:{name:string;fallback:ReactNode;onStatus?:(status:'glb'|'procedural'|'fallback')=>void;update?:(group:THREE.Group)=>void;sourceUrl?:string;expectedHash?:string|null}) {
  const [source,setSource]=useState<THREE.Group|null>(null);
  useEffect(()=>{
    let active=true;
    setSource(null);
    void (sourceUrl?Promise.resolve({assets:{[name]:sourceUrl}}):loadManifest()).then(async m=>{
      const url=m.assets[name];if(!url){if(active)onStatus?.('procedural');return;}
      if(!approvedAssetUrl(url))throw new Error('Invalid model path');
      const key=url+':'+(expectedHash??'');
      if(!cache.has(key))cache.set(key,assetResponse(url,expectedHash).then(async response=>{
        if(!response.ok)throw new Error('GLB missing');
        const bytes=await response.arrayBuffer();
        if(bytes.byteLength<12 || new DataView(bytes).getUint32(0,true)!==0x46546c67)throw new Error('Invalid GLB');
        return (await new GLTFLoader().parseAsync(bytes,'/models/')).scene;
      }));
      const group=await cache.get(key)!;
      if(active){setSource(group);onStatus?.('glb');}
    }).catch(()=>{if(active)onStatus?.('fallback');});
    return()=>{active=false;};
  },[name,sourceUrl,expectedHash]);
  const clone=useMemo(()=>{
    if(!source)return null;
    const group=source.clone(true);
    group.traverse(object=>{if(object instanceof THREE.Mesh){object.material=Array.isArray(object.material)?object.material.map(m=>m.clone()):object.material.clone();object.castShadow=true;object.receiveShadow=true;}});
    return group;
  },[source]);
  useEffect(()=>()=>{clone?.traverse(object=>{if(object instanceof THREE.Mesh){const materials=Array.isArray(object.material)?object.material:[object.material];materials.forEach(m=>m.dispose());}});},[clone]);
  useEffect(()=>{if(clone)update?.(clone);},[clone,update]);
  return clone?<primitive object={clone} dispose={null}/>:<>{fallback}</>;
}
