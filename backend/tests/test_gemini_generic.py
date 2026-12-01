"""Protocol regression tests use SDK doubles; no real API credentials or calls."""
import io
import json
from types import SimpleNamespace
from pathlib import Path
import pytest
from PIL import Image
from google.genai import errors
from pydantic import ValidationError
from backend.diagram_lab.providers import GeminiFreeUnderstanding,transport_schema
from backend.diagram_lab.free_tier import FREE_MODEL,safe_sdk_error,policy_status
from backend.diagram_lab.contracts import DiagramSpec
from backend.diagram_lab.scene_spec import SceneSpec,blender_plan
from backend.diagram_lab.blender_worker import BlenderWorker,find_blender
from backend.diagram_lab.generation import validate_glb
from backend.foundation.errors import PipelineError

def png():
    out=io.BytesIO();Image.new('RGB',(32,32),'white').save(out,format='PNG');return out.getvalue()

def generic():
    return {'topic':'unfamiliar_assembly','title':'Unfamiliar assembly','components':[{'id':'body','label':'Body','geometry':'ellipsoid','dimensions':[1,2,1]},{'id':'pipe','label':'Pipe','geometry':'curve','points':[[0,0,0],[0,1,0],[1,2,0]]}], 'connections':[{'from':'body','to':'pipe'}]}

def spec():
    scene=generic()
    return {'topic':scene['topic'],'components':[{'id':c['id'],'type':'part'} for c in scene['components']],'relationships':[{'from':'body','to':'pipe'}],'confidence':.7,'scene_spec':scene}

@pytest.fixture
def free(monkeypatch):
    for k,v in {'GEMINI_API_KEY':'unit-secret-not-real','GEMINI_MODEL':FREE_MODEL,'AI_FREE_TIER_ENABLED':'true','AI_FREE_TIER_PROJECT_CONFIRMED':'true','AI_ALLOW_PAID_REQUESTS':'false'}.items():monkeypatch.setenv(k,v)

class Models:
    def __init__(self,result=None,error=None):self.calls=0;self.result=result or spec();self.error=error;self.config=None
    def get(self,model):return SimpleNamespace(name='models/'+model,supported_actions=['generateContent'])
    def generate_content(self,**kwargs):
        self.calls+=1;self.config=kwargs['config']
        if self.error:raise self.error
        data=self.result;scene=data['scene_spec'];by_id={c['id']:c for c in data['components']}
        wire={**{k:v for k,v in data.items() if k!='scene_spec'},'title':scene['title'],'components':[{**c,**by_id[c['id']]} for c in scene['components']],'scientific_principles':[],'uncertain_details':[]}
        return SimpleNamespace(candidates=[SimpleNamespace(finish_reason='STOP')],text=json.dumps(wire),model_version=FREE_MODEL,usage_metadata=None)

def adapter(models):return GeminiFreeUnderstanding('unit-secret-not-real',client=SimpleNamespace(models=models))

def test_decoder_schema_retains_real_title_and_description_properties():
    schema=transport_schema()
    assert 'title' in schema['properties']
    assert 'description' in schema['$defs']['RecognizedComponent']['properties']
    def walk(node):
        if not isinstance(node,dict):return
        if 'properties' in node:
            assert set(node['required'])==set(node['properties'])
            for field in node['properties'].values():walk(field)
        for key,value in node.items():
            if key in ('properties','$defs'):
                for child in value.values():walk(child)
            elif isinstance(value,dict):walk(value)
            elif isinstance(value,list):
                for child in value:walk(child)
        assert not set(node)&{'minItems','maxItems','minimum','maximum','pattern','prefixItems'}
    walk(schema)
    assert 'minItems' in json.dumps(DiagramSpec.model_json_schema())

def test_sdk_success_is_locally_validated_and_uses_compact_schema(free):
    models=Models();provider=adapter(models)
    assert provider.analyze(png(),'image/png').scene_spec.components[1].geometry=='curve'
    assert models.calls==1
    assert models.config.response_json_schema==transport_schema()
    assert models.config.tools==[] and models.config.automatic_function_calling.disable
    assert provider.evidence['transport']=='google-genai-sdk'

@pytest.mark.parametrize('payload,mime',[(b'junk','image/png'),(png(),'image/jpeg')])
def test_bad_images_never_reach_sdk(free,payload,mime):
    models=Models()
    with pytest.raises(PipelineError,match='MIME'):adapter(models).analyze(payload,mime)
    assert models.calls==0

def test_invalid_model_is_blocked_before_request(free):
    models=Models()
    with pytest.raises(PipelineError):GeminiFreeUnderstanding('unit-secret-not-real','nonexistent-model',SimpleNamespace(models=models)).analyze(png(),'image/png')
    assert models.calls==0

@pytest.mark.parametrize('status,message,expected',[(400,'The specified schema produces a constraint that has too many states for serving','GEMINI_SCHEMA_REJECTED'),(400,'Invalid inline image data','GEMINI_INVALID_REQUEST'),(404,'Model not found','GEMINI_MODEL_UNAVAILABLE'),(429,'Quota exhausted','GEMINI_QUOTA_EXHAUSTED'),(503,'High demand','GEMINI_TEMPORARILY_UNAVAILABLE')])
def test_sdk_errors_sanitized_and_never_retried(free,status,message,expected,caplog):
    error=errors.ClientError(status,{'error':{'code':status,'status':'INVALID_ARGUMENT','message':message+' unit-secret-not-real'}})
    models=Models(error=error);provider=adapter(models)
    with pytest.raises(PipelineError) as caught:provider.analyze(png(),'image/png')
    assert caught.value.code==expected and models.calls==1
    diagnostic=json.loads(provider.raw_response)
    assert diagnostic['message'].startswith(message)
    assert diagnostic['request']['model']==FREE_MODEL
    assert 'unit-secret-not-real' not in provider.raw_response+caplog.text
    assert 'inline_data' not in provider.raw_response

def test_quota_retry_information_matches_installed_sdk():
    error=errors.ClientError(429,{'error':{'message':'Quota','details':[{'@type':'type.googleapis.com/google.rpc.RetryInfo','retryDelay':'27s'}]}})
    assert safe_sdk_error(error).retry_after_seconds==27

@pytest.mark.parametrize('key,value,expected',[('AI_ALLOW_PAID_REQUESTS','true','PAID_POLICY_CONFLICT'),('AI_FREE_TIER_ENABLED','false','FREE_TIER_DISABLED'),('AI_FREE_TIER_PROJECT_CONFIRMED','false','FREE_PROJECT_NOT_CONFIRMED')])
def test_free_policy_fails_closed(free,monkeypatch,key,value,expected):
    monkeypatch.setenv(key,value);assert policy_status()[0]==expected

def test_sdk_client_has_one_attempt_and_no_enterprise_routing(monkeypatch):
    from backend.diagram_lab import free_tier
    captured={}
    monkeypatch.setattr(free_tier.genai,'Client',lambda **kwargs:captured.update(kwargs))
    free_tier.sdk_client('unit-secret-not-real')
    assert captured['enterprise'] is False and captured['http_options'].retry_options.attempts==1

def test_decoder_output_cannot_bypass_geometry_constraints(free):
    data=spec();data['scene_spec']['components'][1]['points']=[]
    with pytest.raises(ValidationError):adapter(Models(result=data)).analyze(png(),'image/png')

def test_unused_radius_does_not_override_dimensions_but_path_radius_stays_bounded(free):
    data=spec();data['scene_spec']['components'][0]['radius']=2
    result=adapter(Models(result=data)).analyze(png(),'image/png')
    assert result.scene_spec.components[0].dimensions==(1,2,1)
    data['scene_spec']['components'][1]['radius']=2
    with pytest.raises(ValidationError):adapter(Models(result=data)).analyze(png(),'image/png')

@pytest.mark.parametrize('change',['missing_semantics','cycle','bad_profile','out_of_bounds'])
def test_generic_scene_rejects_invalid_structures(change):
    data=spec()
    if change=='missing_semantics':data['scene_spec']['components'].pop()
    elif change=='cycle':data['scene_spec']['components'][0]['parent_id']='pipe';data['scene_spec']['components'][1]['parent_id']='body'
    elif change=='bad_profile':data['scene_spec']['components'][0].update(geometry='extruded_profile',profile=[[0,0],[1,1],[0,1],[1,0]])
    else:data['scene_spec']['components'][0]['position']=[100,0,0]
    with pytest.raises(ValidationError):DiagramSpec.model_validate(data)

def all_operations():
    kinds=['sphere','ellipsoid','cylinder','cone','cuboid','tube','curve','extruded_profile']
    components=[{'id':'assembly','label':'Assembly','geometry':'group'}]
    for i,kind in enumerate(kinds):
        component={'id':kind,'label':kind,'geometry':kind,'parent_id':'assembly','position':[i-4,0,0]}
        if kind in ('tube','curve'):component['points']=[[0,0,0],[0,1,0],[.3,2,0]]
        if kind=='extruded_profile':component['profile']=[[0,0],[1,0],[.5,1]]
        components.append(component)
    return SceneSpec(topic='all_operations',title='Approved operations',components=components)

def test_every_approved_geometry_maps_to_named_safe_operations():
    plan=blender_plan(all_operations())
    assert len(plan['nodes'])==17
    assert {n['kind'] for n in plan['nodes']}=={'group','ellipsoid','cylinder','cone','box','tube','extruded_profile'}
    assert all('code' not in node for node in plan['nodes'])

def test_captured_real_heart_recognition_roundtrips_without_inventing_anatomy():
    fixture=json.loads((Path(__file__).parent/'fixtures/heart-recognition.json').read_text())
    diagram=DiagramSpec.model_validate(fixture['diagram'])
    assert fixture['provenance']['model']==FREE_MODEL
    assert diagram.topic=='human_heart_anatomy' and len(diagram.components)==8
    assert diagram.suggested_experiment is None
    assert {c.id for c in diagram.components}=={c.id for c in diagram.scene_spec.components}
    assert 'mitral_valve' not in {c.id for c in diagram.components},'Missing anatomy must not be fabricated by normalization'
    assert len(blender_plan(diagram.scene_spec)['nodes'])>=16

@pytest.mark.skipif(not find_blender(),reason='Local Blender is not installed')
def test_real_blender_exports_all_generic_operations_and_reuses_asset(tmp_path):
    worker=BlenderWorker(tmp_path);scene=all_operations().model_dump(by_alias=True)
    first=worker.build('generic_scene',scene);document=validate_glb(first)
    assert len(document['meshes'])==8
    assert {c.id for c in all_operations().components}<={n.get('name') for n in document['nodes']}
    worker.runner=lambda *a,**k:pytest.fail('Cached geometry must not invoke Blender again')
    assert worker.build('generic_scene',scene)==first
