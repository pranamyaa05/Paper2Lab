"""Real NIH pipeline evidence. Recognition is an explicit fixture, never a live AI claim."""
import sys,json,hashlib,time,argparse
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PIL import Image,ImageDraw
from backend.diagram_lab.service import Pipeline,ANALYSIS_VERSION
from backend.diagram_lab.contracts import DiagramSpec

parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--live',action='store_true',help='Allow public NIH discovery/downloads; never calls Gemini or AWS')
if not parser.parse_args().live:parser.error('Pass --live to explicitly allow public NIH source requests.')
ROOT=Path(__file__).resolve().parents[1]/'.local/biology-discovery';ROOT.mkdir(parents=True,exist_ok=True)
p=Pipeline(ROOT/'runtime-data')
cases={
 'heart':('human_heart',['Heart','Left atrium','Right ventricle','Aorta']),
 'kidney':('human_right_kidney',['Renal cortex','Kidney capsule','Renal column','Ureter']),
 'lung':('human_lungs',['Lung','Left superior lobar bronchus','Right inferior lobar bronchus','Trachea']),
 'brain':('human_brain',['Brain','Left thalamus','Right putamen','Cranial nerve']),
 'unsupported':('human_unknown_organelle',['Unknown organelle']),
}
reports=[]
for name,(topic,labels) in cases.items():
 image=Image.new('RGB',(600,300),'white');draw=ImageDraw.Draw(image);draw.text((30,20),'Integration test diagram: '+topic,fill='black')
 for i,label in enumerate(labels):draw.rectangle((30+i*125,80,135+i*125,170),outline='black',width=2);draw.text((30+i*125,190),label,fill='black')
 path=ROOT/(name+'-test-diagram.png');image.save(path);raw=path.read_bytes()
 spec=DiagramSpec.model_validate({'topic':topic,'subject':'Biology','biology':{'organ':name if name!='unsupported' else 'unknown organelle','species':'human'},'components':[{'id':label.lower().replace(' ','_'),'type':'anatomy','label':label,'role':'other'} for label in labels],'relationships':[],'confidence':1,'uncertainty':'Deterministic integration fixture; not a Gemini recognition result.'})
 p.store.cache_analysis(hashlib.sha256(raw).hexdigest(),ANALYSIS_VERSION,spec.model_dump(by_alias=True),'Integration fixture (no recognition API call)')
 start=time.monotonic();id,token=p.store.create_job(raw,'image/png',path.name);p.process(id);job=p.store.job(id)
 bundle=job['payload'];report={'topic':name,'job_id':id,'status':job['status'],'error':job['error'],'seconds':round(time.monotonic()-start,2),'asset_id':bundle.get('asset',{}).get('id'),'source':bundle.get('asset',{}).get('source_url'),'parts':len(bundle.get('asset',{}).get('components',[])),'discovery':bundle.get('discovery'),'bindings':bundle.get('component_bindings')}
 if job['status']=='ready':
  again,_=p.store.create_job(raw,'image/png',path.name);p.process(again);second=p.store.job(again)['payload'];report['reuse']={'asset_id':second.get('asset',{}).get('id'),'analysis_cache_hit':second.get('analysis_cache_hit'),'discovery_called':second.get('discovery',{}).get('discovery_called')}
 reports.append(report);(ROOT/'runtime-evidence.json').write_text(json.dumps(reports,indent=2),encoding='utf-8')
 (ROOT/(name+'-private.json')).write_text(json.dumps({'job_id':id,'access_token':token,'image':str(path),'status':job['status']},indent=2),encoding='utf-8')
 print(json.dumps({k:v for k,v in report.items() if k not in {'discovery','bindings'}},ensure_ascii=True),flush=True)
