import type { ExperimentId, Parameters } from './science/types';
import type {CoreId,CoreParameters} from './core/types';
import type {CoreNode} from './core/types';
import type {ScientificAsset,ExperimentSpec} from './scientific/types';
import type {MechanicsId,MechanicsParameters} from './scientific/mechanics';
export type DiagramParameters=Parameters|CoreParameters|MechanicsParameters|Record<string,never>;
export type MeshNode=CoreNode;
export interface CalculationState {mass:number;volume:number;reactant:number;product:number;}
export interface GeneratedViewState {hidden_component_ids:string[];exploded:boolean;selected_component_id:string|null;molecule_style?:'ball_stick'|'space_filling';calculations?:CalculationState;show_diagram_approximation?:boolean;education_mode?:'beginner'|'advanced';show_anatomy_labels?:boolean;focus_on_select?:boolean;extrusion_depth?:number;region_assignments?:Record<string,string>;}
export interface ImageRegion {id:string;label:string;component_id:string|null;mapping_status:string;contour:[number,number][];pixel_area:number;depth:number;color:string;explanation:string;}
export interface ImageExtrusion {version?:string;method?:string;width?:number;height?:number;status:string;regions:ImageRegion[];limitation:string;validation?:{region_count:number;all_contours_nonzero_area:boolean;semantic_review:boolean};}
export interface BiologyDiscovery {state:'matched'|'discovery_required';search_url?:string;explanation?:string;coverage?:number;scope?:string;unavailable?:string[];origin?:string;discovery_called:boolean;required?:{organ:string;species:string};providers?:{provider:string;search_url:string;queries?:string[];candidates:{id:string;title?:string;source_url:string;coverage?:number;rejection_reason?:string;compatible_metadata?:boolean}[]}[];}
export interface DiagramBundle {
  version:'1.0';id:string;job_id:string;topic:string;title:string;diagram_ref:string;diagram_hash:string;source_type?:'library'|'upload'|'offline_pack';
  analysis:{subject:string;confidence:number;uncertainty:string;components:{id:string;type:string;role:string;label:string}[];relationships:{from:string;to:string;type:string}[]};
  analysis_source:string;analysis_cache_hit:boolean;model_cache_hit:boolean;needs_review:boolean;generation_method:'library'|'procedural'|'blender'|'external'|'retrieved'|'approximation'|'educational_template'|'image_extrusion'|'reference_2d';
  model:{model_id:string;version:string;solver_id:ExperimentId|CoreId|null;family?:'core';components:Record<string,string>}|null;
  render:{kind:'lab'|'core_lab'|'mesh_scene'|'glb'|'diagram_approximation'|'image_extrusion'|'diagram_reference';experiment?:ExperimentId|CoreId;mechanics?:MechanicsId;asset_url?:string|null;nodes?:MeshNode[];image_extrusion?:ImageExtrusion;annotation:string;warning?:string|null};
  simulation:{solver_id?:string;model_version:string;parameters:DiagramParameters;units:Record<string,string>;verification?:unknown}|null;
  parameters:DiagramParameters;component_bindings:Record<string,{role:string;node:string|null;interaction_name?:string}>;cache_key:string;limitations:string[];
  scene_spec?:{version:string;topic:string;title:string;components:{id:string;label:string;description:string;geometry:string;parent_id:string|null;inferred_depth:boolean}[];scientific_principles:string[];uncertain_details:string[]}|null;
  view_state?:GeneratedViewState;
  asset?:ScientificAsset;
  experiment_spec?:ExperimentSpec;
  discovery?:BiologyDiscovery;
  diagram_preview?:string;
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
export async function assetResponse(url:string,expectedHash?:string|null):Promise<Response> {
  if(!approvedAssetUrl(url))throw new Error('Unapproved asset URL');
  const referenceHash=/\/assets\/([a-f0-9]{64})\.glb$/.exec(url)?.[1];
  const wanted=expectedHash??referenceHash;
  if(wanted&&!/^[a-f0-9]{64}$/.test(wanted))throw new Error('Invalid scientific asset checksum.');
  const matches=async(response:Response)=>!wanted||Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',await response.clone().arrayBuffer())),b=>b.toString(16).padStart(2,'0')).join('')===wanted;
  let cached:Response|undefined;try{if(typeof caches!=='undefined')cached=await caches.match(url);}catch{/* Device cache access is optional. */}
  if(cached){if(await matches(cached))return cached;await(await caches.open('paper2lab-shared-models-v1')).delete(url);}
  const response=await fetch(url,{signal:AbortSignal.timeout(20000)});
  if(response.ok){
    const bytes=await response.clone().arrayBuffer(),view=new DataView(bytes);
    if(bytes.byteLength>=20&&bytes.byteLength<=32*1024*1024&&view.getUint32(0,true)===0x46546c67&&view.getUint32(8,true)===bytes.byteLength){
      const expected=wanted;
      const digest=expected?Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)),b=>b.toString(16).padStart(2,'0')).join(''):undefined;
      if(expected&&digest!==expected)throw new Error('Asset content hash does not match its reference.');
      if(typeof caches!=='undefined')try{await (await caches.open('paper2lab-shared-models-v1')).put(url,response.clone());}catch{/* Device cache quota is optional. */}
    }
  }
  return response;
}
export async function cacheExperimentAsset(bundle:DiagramBundle) {
  if(bundle.render.asset_url){const response=await assetResponse(bundle.render.asset_url,bundle.asset?.sha256);if(!response.ok)throw new Error('Saved metadata, but the 3D asset could not be cached.');}
}
