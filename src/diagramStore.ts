import type { ExperimentId, Parameters } from './science/types';
import type {CoreId,CoreParameters} from './core/types';
import type {CoreNode} from './core/types';
export type DiagramParameters=Parameters|CoreParameters|Record<string,never>;
export type MeshNode=CoreNode;
export interface GeneratedViewState {hidden_component_ids:string[];exploded:boolean;selected_component_id:string|null;}
export interface DiagramBundle {
  version:'1.0';id:string;job_id:string;topic:string;title:string;diagram_ref:string;diagram_hash:string;source_type?:'library'|'upload';
  analysis:{subject:string;confidence:number;uncertainty:string;components:{id:string;type:string;role:string;label:string}[];relationships:{from:string;to:string;type:string}[]};
  analysis_source:string;analysis_cache_hit:boolean;model_cache_hit:boolean;needs_review:boolean;generation_method:'library'|'procedural'|'blender'|'external';
  model:{model_id:string;version:string;solver_id:ExperimentId|CoreId|null;family?:'core';components:Record<string,string>}|null;
  render:{kind:'lab'|'core_lab'|'mesh_scene'|'glb';experiment?:ExperimentId|CoreId;asset_url?:string|null;nodes?:MeshNode[];annotation:string;warning?:string|null};
  simulation:{model_version:string;parameters:DiagramParameters;units:Record<string,string>;verification?:unknown}|null;
  parameters:DiagramParameters;component_bindings:Record<string,{role:string;node:string|null;interaction_name?:string}>;cache_key:string;limitations:string[];
  scene_spec?:{version:string;topic:string;title:string;components:{id:string;label:string;description:string;geometry:string;parent_id:string|null;inferred_depth:boolean}[];scientific_principles:string[];uncertain_details:string[]}|null;
  view_state?:GeneratedViewState;
}
export interface LocalExperiment { id:string;bundle:DiagramBundle;token:string;saved:boolean;updated:number; }
function db():Promise<IDBDatabase> {
  return new Promise((resolve,reject)=>{
    const request=indexedDB.open('paper2lab-diagrams',1);
    request.onupgradeneeded=()=>request.result.createObjectStore('experiments',{keyPath:'id'});
    request.onsuccess=()=>resolve(request.result);request.onerror=()=>reject(new Error('This browser could not open experiment storage.'));
  });
}
export async function putExperiment(record:LocalExperiment) {
  const database=await db();
  return new Promise<void>((resolve,reject)=>{
    const transaction=database.transaction('experiments','readwrite');transaction.objectStore('experiments').put(record);
    transaction.oncomplete=()=>{database.close();resolve();};transaction.onerror=()=>{database.close();reject(new Error('Experiment could not be saved on this device.'));};
  });
}
export async function getExperiment(id:string):Promise<LocalExperiment|undefined> {
  const database=await db();return new Promise((resolve,reject)=>{const r=database.transaction('experiments').objectStore('experiments').get(id);r.onsuccess=()=>{database.close();resolve(r.result);};r.onerror=()=>{database.close();reject(new Error('Could not reopen experiment.'));};});
}
export async function listExperiments():Promise<LocalExperiment[]> {
  const database=await db();return new Promise((resolve,reject)=>{const r=database.transaction('experiments').objectStore('experiments').getAll();r.onsuccess=()=>{database.close();resolve((r.result as LocalExperiment[]).filter(e=>e.saved).sort((a,b)=>b.updated-a.updated));};r.onerror=()=>{database.close();reject(new Error('Could not read saved experiments.'));};});
}
export function approvedAssetUrl(url:string) { return /^\/models\/[A-Za-z0-9_/-]+\.glb$/.test(url)&&!url.includes('..')||/^\/api\/diagram-lab\/assets\/[a-f0-9]{64}\.glb$/.test(url); }
export async function assetResponse(url:string):Promise<Response> {
  if(!approvedAssetUrl(url))throw new Error('Unapproved asset URL');
  let cached:Response|undefined;try{if(typeof caches!=='undefined')cached=await caches.match(url);}catch{/* Device cache access is optional. */}if(cached)return cached;
  const response=await fetch(url);
  if(response.ok){
    const bytes=await response.clone().arrayBuffer(),view=new DataView(bytes);
    if(bytes.byteLength>=20&&bytes.byteLength<=32*1024*1024&&view.getUint32(0,true)===0x46546c67&&view.getUint32(8,true)===bytes.byteLength){
      const expected=/\/assets\/([a-f0-9]{64})\.glb$/.exec(url)?.[1];
      const digest=expected?Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)),b=>b.toString(16).padStart(2,'0')).join(''):undefined;
      if(expected&&digest!==expected)throw new Error('Asset content hash does not match its reference.');
      if(typeof caches!=='undefined')try{await (await caches.open('paper2lab-shared-models-v1')).put(url,response.clone());}catch{/* Device cache quota is optional. */}
    }
  }
  return response;
}
export async function cacheExperimentAsset(bundle:DiagramBundle) {
  if(bundle.render.asset_url){const response=await assetResponse(bundle.render.asset_url);if(!response.ok)throw new Error('Saved metadata, but the 3D asset could not be cached.');}
}
