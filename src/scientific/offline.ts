import {approvedAssetUrl,assetResponse,getExperiment,putExperiment,type LocalExperiment} from '../diagramStore';
import type {ScientificAsset,ExperimentSpec} from './types';
import {fetchJson} from '../api';
import {validatePackGlb,validatePackNodes} from './packValidation';
import {simulate} from '../science/models';
import {isCoreId,type MotorParameters,type CoreParameters} from '../core/types';
import {motorState,coreSummary} from '../core/models';
import {mechanicsPoint,type MechanicsParameters} from './mechanics';
import type {Parameters} from '../science/types';

const MAX_PACK=48*1024*1024,MAX_RESOURCE=32*1024*1024;
interface Resource {url:string;mime:string;size:number;sha256:string;base64:string;}
interface Pack {format:'paper2lab-pack-1';app_model:'lab-v2';experiment:LocalExperiment;resources:Resource[];solver_reference:{id:string|null;version:string|null;execution:'bundled-browser-code'};}
const hash=async(bytes:ArrayBuffer)=>Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)),b=>b.toString(16).padStart(2,'0')).join('');
function encode(bytes:Uint8Array){let text='';for(let i=0;i<bytes.length;i+=32768)text+=String.fromCharCode(...bytes.subarray(i,i+32768));return btoa(text);}
function decode(value:string){const text=atob(value),bytes=new Uint8Array(text.length);for(let i=0;i<text.length;i++)bytes[i]=text.charCodeAt(i);return bytes;}
export async function prepareOfflineShell(){
 if(!('serviceWorker'in navigator))throw new Error('This browser needs HTTPS or localhost and service-worker support for offline app reopening.');
 if(import.meta.env.PROD){await navigator.serviceWorker.register('/service-worker.js');await Promise.race([navigator.serviceWorker.ready,new Promise((_,reject)=>setTimeout(()=>reject(new Error('The offline app shell could not finish caching. Check connectivity and retry.')),30000))]);}
}
export async function exportPack(record:LocalExperiment):Promise<Blob>{
 let {asset,experiment_spec}=record.bundle;
 if(!asset||!experiment_spec){
  const [catalog,templates]=await Promise.all([fetchJson<ScientificAsset[]>('/scientific/catalog.json'),fetchJson<Record<string,ExperimentSpec>>('/scientific/experiment-templates.json')]);
  asset=catalog.find(a=>a.id===record.bundle.model?.model_id);experiment_spec=asset?templates[asset.id]:undefined;
 }
 if(!asset?.offline_available||!asset.license.redistribution||!experiment_spec)throw new Error('This source has not been cleared for an offline experiment pack.');
 await prepareOfflineShell();
 const resources:Resource[]=[];
 if(record.bundle.render.asset_url){const url=record.bundle.render.asset_url;if(!approvedAssetUrl(url))throw new Error('Unapproved asset reference.');const response=await assetResponse(url,asset.sha256);if(!response.ok)throw new Error('The asset could not be downloaded.');const bytes=await response.arrayBuffer();if(bytes.byteLength>MAX_RESOURCE)throw new Error('The asset exceeds the offline pack budget.');resources.push({url,mime:'model/gltf-binary',size:bytes.byteLength,sha256:await hash(bytes),base64:encode(new Uint8Array(bytes))});}
 const id=record.bundle.render.experiment,mechanical=record.bundle.render.mechanics;
 const initial_state=mechanical?mechanicsPoint(mechanical,record.bundle.parameters as MechanicsParameters,0):id==='dc_motor'?motorState(0,record.bundle.parameters as MotorParameters):isCoreId(id)?coreSummary(id,record.bundle.parameters as CoreParameters)??{}:id?simulate(id,record.bundle.parameters as Parameters).series[0]:{};
 const experiment:LocalExperiment={...record,token:'',saved:true,updated:Date.now(),bundle:{...record.bundle,source_type:'offline_pack',asset,experiment_spec:{...experiment_spec,initial_state:{...initial_state},parameters:{...record.bundle.parameters}},diagram_ref:'',parameters:record.bundle.parameters}};
 const pack:Pack={format:'paper2lab-pack-1',app_model:'lab-v2',experiment,resources,solver_reference:{id:experiment_spec.solver_id,version:experiment_spec.solver_version,execution:'bundled-browser-code'}};
 const blob=new Blob([JSON.stringify(pack)],{type:'application/vnd.paper2lab.pack+json'});if(blob.size>MAX_PACK)throw new Error('The experiment exceeds the offline pack budget.');
 // Downloading explicitly opts this saved copy into offline execution.
 await putExperiment(experiment);return blob;
}
export async function importPack(file:Blob):Promise<string>{
 if(file.size>MAX_PACK)throw new Error('The experiment pack exceeds 48 MiB.');
 let pack:Pack;try{pack=JSON.parse(await file.text());}catch{throw new Error('This is not a valid Paper2Lab experiment pack.');}
 if(pack.format!=='paper2lab-pack-1'||pack.app_model!=='lab-v2'||pack.experiment?.bundle?.version!=='1.0'||pack.experiment.bundle.experiment_spec?.version!=='experiment-spec-1'||!Array.isArray(pack.resources)||pack.resources.length>8)throw new Error('This pack requires an unsupported app or experiment version.');
 const record=pack.experiment,bundle=record.bundle;
 if(!bundle.asset?.license.redistribution||!bundle.asset.offline_available)throw new Error('The pack does not contain verified offline redistribution permission.');
 const checked:{resource:Resource;bytes:Uint8Array}[]=[];
 for(const resource of pack.resources){
  if(!approvedAssetUrl(resource.url)||resource.mime!=='model/gltf-binary'||resource.size>MAX_RESOURCE||typeof resource.base64!=='string'||resource.base64.length>MAX_RESOURCE*1.4)throw new Error('Invalid offline asset manifest.');
  let bytes:Uint8Array;try{bytes=decode(resource.base64);}catch{throw new Error('Invalid offline asset encoding.');}
  if(bytes.length<20||bytes.length!==resource.size||new DataView(bytes.buffer).getUint32(0,true)!==0x46546c67||new DataView(bytes.buffer).getUint32(8,true)!==bytes.length||await hash(bytes.buffer as ArrayBuffer)!==resource.sha256)throw new Error('Offline asset integrity check failed.');
  const expected=/\/assets\/([a-f0-9]{64})\.glb$/.exec(resource.url)?.[1];if(expected&&expected!==resource.sha256)throw new Error('Offline asset reference does not match its content hash.');
  validatePackGlb(bytes);
  checked.push({resource,bytes});
 }
 if(bundle.render.asset_url&&!checked.some(x=>x.resource.url===bundle.render.asset_url))throw new Error('The pack is missing its required 3D asset.');
 // Reject arbitrary uploaded geometry/scripts; imported mesh data uses the same
 // small declarative format as a downloaded source. Geometry limits also apply.
 if((bundle.render.nodes?.length??0)>300||Object.keys(bundle.experiment_spec!.component_to_mesh).length>300)throw new Error('The pack exceeds the scene budget.');
 validatePackNodes(bundle.render.nodes??[]);
 const cache=await caches.open('paper2lab-shared-models-v1');for(const {resource,bytes}of checked)await cache.put(resource.url,new Response(bytes.buffer as ArrayBuffer,{headers:{'Content-Type':resource.mime}}));
 record.token='';record.saved=true;record.bundle.source_type='offline_pack';record.updated=Date.now();await putExperiment(record);return record.id;
}
