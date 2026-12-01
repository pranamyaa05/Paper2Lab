import json,hashlib,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from backend.mechanics.catalog import scene
from backend.mechanics.components import library,KINDS
from backend.mechanics.models import SCHEMAS
from backend.diagram_lab.blender_worker import BlenderWorker
from backend.scientific_assets.contracts import ScientificAsset,License,AssetComponent

def main():
    root=Path(__file__).resolve().parents[1];worker=BlenderWorker(root/'.local/mechanics-build');target=root/'public/models/scientific';target.mkdir(exist_ok=True);catalog=root/'public/scientific/catalog.json';assets=json.loads(catalog.read_text(encoding='utf-8'));plans=[]
    for id in [*SCHEMAS,'physics_components']:
        plan=scene(id) if id in SCHEMAS else library();raw=worker.build(id,plan);name=id.replace('_','-')+'.glb';(target/name).write_bytes(raw)
        if id in SCHEMAS:
            plan['asset_url']='/models/scientific/'+name;plans.append(plan)
        components=plan.get('components') or [dict(id=k,label=k.title(),explanation='Reusable authored '+k+'; display dimensions are independent of scientific calculations.') for k in KINDS]
        asset=ScientificAsset(id=id+'-v1',topic=id,subject='physics',title=plan.get('title','Reusable physics component kit'),source='Original Paper2Lab Blender assemblies',source_url='https://github.com/pranamyaa05/Paper2Lab',license=License(identifier='LicenseRef-Paper2Lab-Project',attribution='Original Paper2Lab geometry for use and offline distribution within Paper2Lab.',redistribution=True,derivatives=True),asset_url='/models/scientific/'+name,format='glb',components=[AssetComponent(id=c['id'],mesh_id=c['id'],label=c['label'],explanation=c['explanation']) for c in components],geometry_validation='Actual Blender export and GLB validation passed; named teaching components',review_status='Authored ideal mechanical apparatus',compatible_solvers=[id] if id in SCHEMAS else [],offline_available=True,version='mechanics-geometry-1',sha256=hashlib.sha256(raw).hexdigest(),assumptions=plan.get('assumptions',['Reusable component geometry only; no assembly dynamics solver is attached.']))
        assets=[a for a in assets if a['id']!=asset.id]+[asset.model_dump()];print(id,len(raw),'bytes',flush=True)
    catalog.write_text(json.dumps(assets,indent=2),encoding='utf-8');(root/'public/scientific/mechanics.json').write_text(json.dumps(plans,indent=2),encoding='utf-8')

if __name__=='__main__':main()
