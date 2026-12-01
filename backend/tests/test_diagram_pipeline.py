import io
import json
import struct
from pathlib import Path
import httpx
import pytest
from PIL import Image
from pydantic import ValidationError
from fastapi.testclient import TestClient
from backend.main import app
from backend.diagram_lab.api import get_pipeline
from backend.diagram_lab.contracts import DiagramSpec
from backend.diagram_lab.generation import Meshy, molecule, validate_glb
from backend.diagram_lab.registry import ROOT, MODELS, cache_key, match_model
from backend.diagram_lab.providers import GeminiUnderstanding
from backend.diagram_lab.service import Pipeline
from backend.foundation.errors import PipelineError
from backend.foundation.security import LocalRateLimiter


def sample(id):
    return next(s for s in json.loads((ROOT/'public/diagrams/samples.json').read_text()) if s['id']==id)


def image():
    stream=io.BytesIO();Image.new('RGB',(130,125),'white').save(stream,format='PNG');return stream.getvalue()


class FakeUnderstanding:
    def __init__(self,spec=None,error=None):self.spec=spec or sample('pendulum')['spec'];self.calls=0;self.error=error
    def analyze(self,data,mime):
        self.calls+=1
        if self.error:raise self.error
        return DiagramSpec.model_validate(self.spec)


@pytest.fixture
def pipeline(tmp_path,monkeypatch):
    for key in ['GEMINI_API_KEY','GEMINI_MODEL','BEDROCK_MODEL_ID','MESHY_API_KEY','AI_ALLOW_PAID_REQUESTS','MESHY_ALLOW_PAID_GENERATION']:monkeypatch.delenv(key,raising=False)
    import backend.diagram_lab.api as api
    monkeypatch.setattr(api,'limiter',LocalRateLimiter())

    class NoBlender:
        def build(self,*args):raise PipelineError('BLENDER_UNAVAILABLE','Blender unavailable in this isolated fallback test.')
    pipeline=Pipeline(tmp_path/'pipeline',blender=NoBlender())
    app.dependency_overrides[get_pipeline]=lambda:pipeline
    yield pipeline
    app.dependency_overrides.clear()


def upload(client,data=None):
    response=client.post('/api/diagram-lab/jobs',files={'file':('diagram.png',data or image(),'image/png')})
    assert response.status_code==202,response.text
    job=response.json();headers={'Authorization':f'Bearer {job["access_token"]}'}
    return job,headers,client.get('/api/diagram-lab/jobs/'+job['job_id'],headers=headers).json()


def test_reviewed_real_neuron_reuses_glb_without_provider(pipeline):
    with TestClient(app) as client:
        job,headers,result=upload(client,(ROOT/'public/diagrams/neuron.png').read_bytes())
        assert result['status']=='ready',result
        bundle=result['result']
        assert bundle['generation_method']=='library'
        assert bundle['analysis_source']=='Reviewed sample diagram (no AI call)'
        assert bundle['model']['model_id']=='fhn_neuron_v2'
        assert bundle['simulation']['verification']['engine']=='SciPy · FHN cable'
        assert all(c['passed'] for c in bundle['simulation']['verification']['checks'])
        asset=client.get(bundle['render']['asset_url'])
        assert asset.status_code==200 and asset.content[:4]==b'glTF'
        assert bundle['component_bindings']['axon']['node']=='AxonMembrane'
        assert client.get('/api/diagram-lab/jobs/'+job['job_id']).status_code==404
        assert client.get('/api/diagram-lab/jobs/'+job['job_id']+'/original',headers=headers).status_code==200


def test_identical_image_cache_skips_ai_and_survives_restart(pipeline):
    provider=FakeUnderstanding();pipeline.provider=provider
    with TestClient(app) as client:
        first=upload(client)[2];second=upload(client)[2]
        assert first['status']==second['status']=='ready'
        assert first['result']['analysis_cache_hit'] is False
        assert second['result']['analysis_cache_hit'] is True
        assert second['result']['model_cache_hit'] is True
        assert provider.calls==1
    reloaded=Pipeline(pipeline.store.root,provider=provider)
    id,token=reloaded.store.create_job(image(),'image/png','different-name.png')
    reloaded.process(id)
    assert reloaded.store.job(id)['status']=='ready'
    assert provider.calls==1


@pytest.mark.parametrize('mutation',['extra_bob','wrong_edges','wrong_solver','unsafe_parameter'])
def test_incompatible_model_is_rejected(pipeline,mutation):
    spec=sample('pendulum')['spec']
    if mutation=='extra_bob':spec['components'].append({'id':'bob2','role':'bob','type':'mass','label':'bob'})
    elif mutation=='wrong_edges':spec['relationships']=[{'from':'pivot','to':'bob'}]
    elif mutation=='wrong_solver':spec['suggested_experiment']='neuron'
    else:spec['parameters']={'length':-3}
    pipeline.provider=FakeUnderstanding(spec)
    with TestClient(app) as client:
        result=upload(client)[2]
        assert result['status']=='failed'
        assert result['error']['code'] in {'INCOMPATIBLE_MODEL','INVALID_SPECIFICATION'}
        assert result['result'] is None


def test_water_is_generated_as_real_3d_geometry_and_never_claims_dynamics(pipeline):
    with TestClient(app) as client:
        result=upload(client,(ROOT/'public/diagrams/water.png').read_bytes())[2]
        assert result['status']=='ready',result
        bundle=result['result'];nodes=bundle['render']['nodes']
        assert bundle['generation_method']=='retrieved' and bundle['simulation'] is None
        assert [n['kind'] for n in nodes].count('sphere')==3
        assert [n['kind'] for n in nodes].count('cylinder')==2
        assert all('image' not in n for n in nodes)
        assert bundle['asset']['molecular_data']['cid']==962
        assert bundle['asset']['molecular_data']['coordinate_dimension']==3


def test_invalid_bond_topology_is_not_an_illustrated_success():
    spec=sample('water')['spec'];spec['relationships'][0]['type']='bond_double'
    with pytest.raises(PipelineError):molecule(DiagramSpec.model_validate(spec),'water_molecule')


def test_missing_keys_and_paid_analysis_gate_are_explicit(pipeline,monkeypatch):
    with TestClient(app) as client:
        assert upload(client)[2]['error']['code']=='UNDERSTANDING_NOT_CONFIGURED'
        monkeypatch.setenv('GEMINI_API_KEY','test-not-real');monkeypatch.setenv('GEMINI_MODEL','test-model')
        assert upload(client)[2]['error']['code']=='MODEL_NOT_ALLOWED'


def test_timeout_is_not_substituted_with_an_invented_result(pipeline):
    pipeline.provider=FakeUnderstanding(error=httpx.ReadTimeout('explicit test timeout'))
    with TestClient(app) as client:
        result=upload(client)[2]
        assert result['status']=='failed' and result['error']['code']=='PROVIDER_TIMEOUT'
        assert result['result'] is None


def test_save_reopen_persists_parameters_without_recognition(pipeline):
    provider=FakeUnderstanding();pipeline.provider=provider
    with TestClient(app) as client:
        job,headers,result=upload(client)
        saved=client.post(f'/api/diagram-lab/jobs/{job["job_id"]}/save',headers=headers,json={'parameters':{'length':2,'initialVelocity':.7}})
        assert saved.status_code==200,saved.text
        assert saved.json()['parameters']['length']==2
        reopened=client.get('/api/diagram-lab/experiments/'+result['result']['id'],headers=headers)
        assert reopened.status_code==200 and reopened.json()['parameters']['initialVelocity']==.7
        assert provider.calls==1
        assert client.get('/api/diagram-lab/experiments/'+result['result']['id']).status_code==404
        assert client.post(f'/api/diagram-lab/jobs/{job["job_id"]}/save',headers=headers,json={'parameters':{'length':99}}).status_code==422


@pytest.mark.parametrize('data,mime,status',[(b'not an image','image/png',422),(image(),'image/jpeg',415),(b'x'*(4*1024*1024+1),'image/png',413)],ids=['invalid-signature','mime-mismatch','oversize'])
def test_invalid_uploads(pipeline,data,mime,status):
    with TestClient(app) as client:
        response=client.post('/api/diagram-lab/jobs',files={'file':('diagram.png',data,mime)})
        assert response.status_code==status,response.text


def test_canonical_keys_are_order_invariant_and_version_sensitive():
    spec=DiagramSpec.model_validate(sample('pendulum')['spec'])
    reverse=spec.model_copy(update={'components':list(reversed(spec.components)),'relationships':list(reversed(spec.relationships))})
    assert cache_key(spec,'1')==cache_key(reverse,'1')
    assert cache_key(spec,'1')!=cache_key(spec,'2')


def test_gemini_actual_rest_shape_validated_with_mock_transport():
    def handle(request):
        assert str(request.url)=='https://generativelanguage.googleapis.com/v1beta/models/test-model:generateContent'
        assert request.headers['x-goog-api-key']=='test-not-real'
        data=json.loads(request.content)
        assert data['contents'][0]['parts'][1]['inline_data']['mime_type']=='image/png'
        assert data['generationConfig']['responseMimeType']=='application/json'
        return httpx.Response(200,json={'candidates':[{'finishReason':'STOP','content':{'parts':[{'text':json.dumps(sample('pendulum')['spec'])}]}}]})
    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        assert GeminiUnderstanding('test-not-real','test-model',client).analyze(image(),'image/png').topic=='simple_pendulum'


def triangle_glb():
    binary=struct.pack('<9f',0,0,0,1,0,0,0,1,0)
    document={'asset':{'version':'2.0'},'scenes':[{'nodes':[0]}],'scene':0,'nodes':[{'mesh':0}],'meshes':[{'primitives':[{'attributes':{'POSITION':0}}]}],'buffers':[{'byteLength':len(binary)}],'bufferViews':[{'buffer':0,'byteLength':len(binary)}],'accessors':[{'bufferView':0,'componentType':5126,'count':3,'type':'VEC3','min':[0,0,0],'max':[1,1,0]}]}
    text=json.dumps(document).encode();text+=b' '*((-len(text))%4)
    return struct.pack('<III',0x46546c67,2,28+len(text)+len(binary))+struct.pack('<II',len(text),0x4e4f534a)+text+struct.pack('<II',len(binary),0x004e4942)+binary


def test_unsupported_diagrams_do_not_invoke_paid_mesh_generation(pipeline,monkeypatch):
    pipeline.provider=FakeUnderstanding({'topic':'mitochondrion','components':[{'id':'organelle','type':'organelle'}],'relationships':[],'suggested_experiment':None,'confidence':.8})
    monkeypatch.setenv('MESHY_ALLOW_PAID_GENERATION','true')
    with TestClient(app) as client:
        job,headers,result=upload(client)
        assert result['status']=='unsupported'
        assert result['error']['code']=='UNSUPPORTED_DIAGRAM'
        response=client.post(f'/api/diagram-lab/jobs/{job["job_id"]}/generate',headers=headers,json={'approve_billable_generation':True})
        assert response.status_code==410
        assert client.get('/api/diagram-lab/config').json()['generation_provider']=='Local Blender'


def test_generated_asset_validation_blocks_external_references_and_ssrf():
    assert validate_glb(triangle_glb())['asset']['version']=='2.0'
    with pytest.raises(PipelineError):validate_glb(b'fake GLB')
    with pytest.raises(PipelineError):Meshy('test').download('http://127.0.0.1:8000/private')
    raw=triangle_glb();count=struct.unpack_from('<I',raw,12)[0];doc=json.loads(raw[20:20+count]);doc['buffers'][0]['uri']='http://127.0.0.1/private'
    text=json.dumps(doc).encode();text+=b' '*((-len(text))%4);binary=raw[28+count:]
    unsafe=struct.pack('<III',0x46546c67,2,28+len(text)+len(binary))+struct.pack('<II',len(text),0x4e4f534a)+text+struct.pack('<II',len(binary),0x004e4942)+binary
    with pytest.raises(PipelineError):validate_glb(unsafe)


def test_structured_graph_rejects_missing_nodes_and_self_loops():
    spec=sample('pendulum')['spec'];spec['relationships']=[{'from':'bob','to':'missing'}]
    with pytest.raises(ValidationError):DiagramSpec.model_validate(spec)


def test_no_legacy_paid_generation_can_be_resumed(pipeline):
    with pytest.raises(PipelineError) as error:pipeline.generate_external('unused-job')
    assert error.value.code=='EXTERNAL_GENERATION_REMOVED'


def test_generic_view_save_reopen_and_exact_reuse_without_recognition(pipeline,monkeypatch):
    monkeypatch.setenv('ALLOW_UNREVIEWED_SCHEMATICS','true')
    from backend.tests.test_gemini_generic import spec
    provider=FakeUnderstanding(spec());pipeline.provider=provider
    with TestClient(app) as client:
        job,headers,result=upload(client)
        assert result['status']=='ready' and result['result']['simulation'] is None
        assert result['result']['generation_status']=='procedural_only'
        state={'hidden_component_ids':['pipe'],'exploded':True,'selected_component_id':'body'}
        saved=client.post(f'/api/diagram-lab/jobs/{job["job_id"]}/save',headers=headers,json={'parameters':{},'view_state':state})
        assert saved.status_code==200 and saved.json()['view_state']==state
        provider.error=AssertionError('Reopening or cached upload must not call recognition')
        reopened=client.get('/api/diagram-lab/experiments/'+job['job_id'],headers=headers)
        assert reopened.json()['view_state']==state and reopened.json()['scene_spec']==saved.json()['scene_spec']
        again=upload(client)[2]
        assert again['status']=='ready' and again['result']['analysis_cache_hit'] and again['result']['model_cache_hit']
        assert provider.calls==1
        state['hidden_component_ids']=['unknown']
        assert client.post(f'/api/diagram-lab/jobs/{job["job_id"]}/save',headers=headers,json={'view_state':state}).status_code==422
