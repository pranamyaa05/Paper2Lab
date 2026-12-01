import {useState} from 'react';
import {fetchJson} from '../api';
import type {BiologyDiscovery as Discovery,DiagramBundle} from '../diagramStore';
interface Entry {id:string;title:string;source_url:string;version:string;license:{identifier:string;redistribution:boolean;attribution:string;url:string};biology?:{organ:string;species:string};files:{id:number;name:string;size:number}[];}
export default function NIHModelImporter({detail,onRetry,job,onImported}:{detail:Discovery;onRetry?:()=>void;job?:{id:string;token:string};onImported?:(bundle:DiagramBundle)=>Promise<void>|void}){
 const[id,setId]=useState(''),[entry,setEntry]=useState<Entry|null>(null),[file,setFile]=useState(''),[busy,setBusy]=useState(false),[message,setMessage]=useState('');
 async function inspect(reference=id){
  setBusy(true);setMessage('');setEntry(null);setId(reference);
  try{const e=await fetchJson<Entry>('/api/scientific-assets/nih/entry?reference='+encodeURIComponent(reference.trim()),{},45000);setEntry(e);const eligible=e.files.filter(f=>f.size<=32*1048576).sort((a,b)=>a.size-b.size);setFile(String(eligible[0]?.id??''));}
  catch(e){setMessage(e instanceof Error?e.message:'Source entry unavailable.');}finally{setBusy(false);}
 }
 async function approve(){
  if(!entry)return;setBusy(true);setMessage('Importing and validating the selected GLB...');
  try{
   if(job){const imported=await fetchJson<{result:DiagramBundle;cache_hit:boolean}>(`/api/diagram-lab/jobs/${job.id}/import-model`,{method:'POST',headers:{'Content-Type':'application/json',Authorization:`Bearer ${job.token}`},body:JSON.stringify({reference:id.trim(),file_id:Number(file)})},150000);await onImported?.(imported.result);setMessage('Licensed model attached to this experiment.');}
   else{await fetchJson('/api/scientific-assets/nih/entries/'+entry.id+'/retrieve',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({file_id:Number(file)})},150000);setMessage('Verified source indexed. Retry matching to use this reference.');}
  }catch(e){setMessage(e instanceof Error?e.message:'Source retrieval failed.');}finally{setBusy(false);}
 }
 const search=detail.search_url?.startsWith('https://3d.nih.gov/discover')?detail.search_url:'https://3d.nih.gov/discover';
 const candidates=[...new Map(detail.providers?.flatMap(p=>p.candidates).map(c=>[c.id,c])??[]).values()];
 return <section className="panel apparatus-panel" data-testid="biology-discovery"><h3>Choose a scientific 3D model</h3><p>{detail.explanation}</p>
 {candidates.map(c=><article className="panel" key={c.id}><strong>{c.title??c.id}</strong><p>{c.rejection_reason||'Reference candidate; inspect its source, license and model files.'}</p><button type="button" className="button outline small" disabled={busy} onClick={()=>void inspect(c.source_url)}>Inspect {c.title??c.id}</button><a href={c.source_url} target="_blank" rel="noreferrer">NIH source</a></article>)}
 <p>Import a reference directly here. Its source anatomy will render in this lab; unavailable textbook structures remain labeled as unavailable.</p>
 <label>NIH entry ID or URL<input aria-label="NIH entry ID or URL" value={id} maxLength={512} onChange={e=>{setId(e.target.value);setEntry(null);}} placeholder="20959 or https://3d.nih.gov/entries/20959"/></label><button className="button outline small" type="button" disabled={busy||!id.trim()} onClick={()=>void inspect()}>Inspect NIH entry</button>
 {entry&&<div data-testid="nih-entry-metadata"><h4>{entry.title}</h4><p>{entry.biology?.species||'Species unverified'} · version {entry.version} · {entry.license.identifier}</p><p>{entry.license.attribution}</p>{entry.license.url&&<a href={entry.license.url} target="_blank" rel="noreferrer">License terms</a>}<p>{entry.license.redistribution?'Source permits redistribution.':'Redistribution permission is not verified; import is disabled.'}</p><label>Source GLB<select aria-label="Source GLB" value={file} onChange={e=>setFile(e.target.value)}>{entry.files.map(f=><option value={f.id} key={f.id} disabled={f.size>32*1048576}>{f.name} ({(f.size/1048576).toFixed(1)} MiB)</option>)}</select></label>{!entry.files.length&&<p>This entry has no supported GLB. No other file type was presented as a ready model.</p>}<button className="button primary small" type="button" disabled={busy||!file||!entry.license.redistribution||!!job&&!onImported} onClick={()=>void approve()}>{job?'Import and display 3D model':'Approve licensed model for indexing'}</button></div>}
 {onRetry&&<button type="button" className="button outline small" disabled={busy} onClick={onRetry}>Retry asset matching</button>}{message&&<p role="status">{message}</p>}<p>NIH's public search may require its website to load results. An empty or unavailable search is not proof that no model exists.</p><a className="text-button" href={search} target="_blank" rel="noreferrer">Search NIH 3D for this anatomy</a></section>;
}
