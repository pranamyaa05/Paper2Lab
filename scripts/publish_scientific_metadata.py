"""Publish offline solver metadata from the actual registry, without network calls."""
import json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from backend.diagram_lab.registry import MODELS,model_parameters,simulation_spec
from backend.scientific_assets.registry import ScientificAssetRegistry,ROOT
from backend.scientific_assets.binding import experiment_spec

def main():
    registry=ScientificAssetRegistry(ROOT/'.local/metadata-build');templates={}
    for model in MODELS:
        asset=registry.get(model['model_id'])
        if asset:
            p=model_parameters(model,{})
            simulation=simulation_spec(model,p)
            if simulation:
                from backend.simulation_service import run_simulation
                from backend.schemas import PARAMETERS
                from backend.core_lab.models import run as core_run
                result=core_run(model['template'],p) if model.get('family')=='core' else run_simulation(model['solver_id'],PARAMETERS[model['solver_id']].model_validate(p))
                simulation['initial_state']=result['series'][0] if result['series'] else result['summary']
            templates[asset.id]=experiment_spec(asset,model=model,simulation=simulation,parameters=p)
    from backend.mechanics.models import SCHEMAS,VERSION,run
    from backend.mechanics.catalog import scene
    for id,schema in SCHEMAS.items():
        asset=registry.get(id+'-v1');p=schema().model_dump();metadata=scene(id)
        if asset:templates[asset.id]=experiment_spec(asset,simulation=dict(solver_id=id,model_version=VERSION,parameter_schema=schema.model_json_schema(),units=metadata['units'],initial_state=run(id,p)['series'][0]),parameters=p)
    path=ROOT/'public/scientific/experiment-templates.json';path.write_text(json.dumps(templates,indent=2),encoding='utf-8')
    print('Published',len(templates),'offline experiment templates')

if __name__=='__main__':main()
