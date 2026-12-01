import io
import json
import math
from pathlib import Path
import subprocess
from types import SimpleNamespace
import httpx
import numpy as np
from scipy.integrate import solve_ivp
from PIL import Image
import pytest
from fastapi.testclient import TestClient
from backend.main import app
from backend.core_lab.catalog import IDS, ROOT, plan
from backend.core_lab.models import MotorParameters,CircuitParameters,motor,circuit,verification
from backend.diagram_lab.blender_worker import BlenderWorker,find_blender
from backend.diagram_lab.contracts import DiagramSpec
from backend.diagram_lab.generation import validate_glb
from backend.diagram_lab.providers import GeminiUnderstanding
from backend.diagram_lab.registry import match_model
from backend.diagram_lab.service import Pipeline
from backend.foundation.errors import PipelineError


def samples():return {s['id']:s for s in json.loads((ROOT/'public/diagrams/samples.json').read_text(encoding='utf-8'))}


@pytest.mark.parametrize('voltage,field,load',[(6,.5,.01),(12,1,.08),(0,.5,.01),(6,0,0),(1,.5,.08)])
def test_motor_exact_solution_against_independent_adaptive_ode(voltage,field,load):
    p=MotorParameters(voltage=voltage,magneticField=field,load=load);result=motor(p);k=.12*field
    force=max(0,k*voltage/2-load)
    reference=solve_ivp(lambda t,y:[y[1],(force-(.002+k*k/2)*y[1])/.01],[0,20],[0,0],t_eval=[r['t'] for r in result['series']],rtol=1e-10,atol=1e-12)
    assert np.allclose(reference.y[0],[r['angle'] for r in result['series']],rtol=1e-8,atol=1e-8)
    assert np.allclose(reference.y[1],[r['omega'] for r in result['series']],rtol=1e-8,atol=1e-8)
    assert all(c['passed'] for c in verification(result)['checks'])
    assert result['series'][0]['omega']==0


@pytest.mark.parametrize('mode,closed,expected',[('series',True,.03),('parallel',True,.135),('series',False,0),('parallel',False,0)])
def test_two_resistor_circuit_ohm_kirchhoff_and_power(mode,closed,expected):
    result=circuit(CircuitParameters(voltage=9,resistance=100,resistance2=200,closed=closed,mode=mode));s=result['summary']
    assert s['current']==pytest.approx(expected)
    assert s['power']==pytest.approx(s['branch1']**2*100+s['branch2']**2*200)
    if mode=='parallel':assert s['current']==pytest.approx(s['branch1']+s['branch2'])
    assert all(c['passed'] for c in verification(result)['checks'])


@pytest.mark.parametrize('id',IDS)
def test_real_authored_glbs_match_selectable_catalog_components(id):
    metadata=plan(id);data=(ROOT/'public'/metadata['asset_url'].lstrip('/')).read_bytes();document=validate_glb(data)
    names={node.get('name') for node in document['nodes']}
    assert {c['id'] for c in metadata['components']}<=names
    assert len(metadata['nodes'])==len({n['id'] for n in metadata['nodes']})
    if id.endswith('cell'):assert len(document.get('images',[]))>=10
    model=match_model(DiagramSpec.model_validate(samples()[id]['spec']))
    assert model['family']=='core' and model['template']==id


@pytest.mark.parametrize('id',IDS)
def test_core_upload_reuses_model_and_saves_reopens_without_generation(tmp_path,id):
    class MustNotGenerate:
        def build(self,*args):raise AssertionError('Curated assets must be reused')
    pipeline=Pipeline(tmp_path,blender=MustNotGenerate());sample=samples()[id]
    job,token=pipeline.store.create_job((ROOT/'public'/sample['image'].lstrip('/')).read_bytes(),'image/png',id+'.png')
    pipeline.process(job);ready=pipeline.store.job(job)
    assert ready['status']=='ready',ready['error']
    assert ready['payload']['render']['kind']=='core_lab'
    assert ready['payload']['generation_method']=='library'
    assert ready['payload']['scene_specification']['supported_solver']==plan(id)['solver_id']
    if id.endswith('cell'):assert ready['payload']['simulation'] is None
    saved=pipeline.store.save(ready,plan(id)['defaults'])
    assert pipeline.store.experiment(saved['id'],token)['render']==ready['payload']['render']
    assert Pipeline(tmp_path,blender=MustNotGenerate()).store.experiment(saved['id'],token)['parameters']==plan(id)['defaults']


def test_wrong_circuit_topology_cannot_be_given_the_parallel_solver():
    spec=samples()['electrical_circuit']['spec'];spec['parameters']={'mode':'parallel'}
    with pytest.raises(PipelineError):match_model(DiagramSpec.model_validate(spec))


@pytest.mark.parametrize('mode',['series','parallel'])
@pytest.mark.parametrize('closed',[False,True])
def test_visible_circuit_wire_network_has_the_calculated_connections(mode,closed):
    # Curved paths connect at shared knots, not merely at nearby projected lines.
    nodes=plan('electrical_circuit')['nodes'];by_id={n['id']:n for n in nodes};parent={}
    def point(values):return tuple(round(v,6) for v in values)
    def root(values):
        key=point(values);parent.setdefault(key,key)
        while parent[key]!=key:key=parent[key]
        return key
    def join(a,b):parent[root(a)]=root(b)
    for n in nodes:
        if n.get('parent_id') in {'wires','WireSeries' if mode=='series' else 'WireParallel'} and n['kind']=='tube':
            for a,b in zip(n['points'],n['points'][1:]):join(a,b)
    meter_in=by_id['MeterLead']['points'][-1]
    meter_out=by_id['SeriesWire_0' if mode=='series' else 'ParallelWire_0']['points'][0]
    join(meter_in,meter_out) # ideal conducting ammeter between its two leads
    pivot=by_id['SwitchBlade']['position']
    blade=by_id['SwitchBladeMesh']
    if closed:join([a+b for a,b in zip(pivot,blade['a'])],[a+b for a,b in zip(pivot,blade['b'])])
    ports=[]
    for i in [1,2]:
        position=by_id[f'resistor_{i}']['position'] if i==1 or mode=='series' else [0,.55,.8]
        lead=by_id[f'ResistorLead_{i}']
        ports.append(([a+b for a,b in zip(position,lead['a'])],[a+b for a,b in zip(position,lead['b'])]))
    positive,negative=by_id['BatteryPositive']['b'],by_id['BatteryNegative']['b']
    (r1a,r1b),(r2a,r2b)=ports
    assert (root(positive)==root(r1a))==closed
    assert root(positive)!=root(negative),'The displayed wiring must not short the battery'
    if mode=='series':
        assert root(r1b)==root(r2a) and root(r2b)==root(negative)
        assert root(r1a)!=root(r2a)
    else:
        assert root(r1a)==root(r2a)
        assert root(r1b)==root(r2b)==root(negative),'Both branches must join the actual return conductor'


def test_core_api_uses_actual_scientific_parameters_through_fastapi():
    with TestClient(app) as client:
        metadata=client.get('/api/core-lab/experiments');assert metadata.status_code==200 and len(metadata.json()['experiments'])==4
        response=client.post('/api/core-lab/simulations/electrical_circuit/run',json={'parameters':{'voltage':12,'resistance':100,'resistance2':200,'mode':'parallel'}})
        assert response.status_code==200 and response.json()['summary']['current']==pytest.approx(.18)
        assert client.post('/api/core-lab/simulations/dc_motor/run',json={'parameters':{'voltage':-1}}).status_code==422
        assert client.post('/api/core-lab/simulations/animal_cell/run',json={'parameters':{'hidden':['made_up_organelle']}}).status_code==422


def test_blender_worker_timeout_and_builder_allowlist(tmp_path,monkeypatch):
    import backend.diagram_lab.blender_worker as worker
    monkeypatch.setattr(worker,'find_blender',lambda:'approved-blender.exe')
    calls=[]
    def timeout(command,**kwargs):
        calls.append(command);assert '--disable-autoexec'in command and '--factory-startup'in command
        assert command[command.index('--python')+1].endswith('build_scene.py')
        assert kwargs.get('shell',False) is False
        raise subprocess.TimeoutExpired(command,120)
    with pytest.raises(PipelineError) as error:BlenderWorker(tmp_path,timeout).build('dc_motor',plan('dc_motor'))
    assert error.value.code=='BLENDER_TIMEOUT' and len(calls)==1
    with pytest.raises(PipelineError):BlenderWorker(tmp_path,timeout).build('__import__("os")',plan('dc_motor'))
    assert len(calls)==1


def test_mocked_new_image_understanding_to_real_blender_export_and_exact_cache(tmp_path,monkeypatch):
    # Explicitly exercise the retained approved builder when source retrieval
    # returns no asset. Normal water uploads now prefer actual PubChem data.
    monkeypatch.setattr('backend.diagram_lab.service.retrieval',lambda *args:None)
    if not find_blender():pytest.skip('Blender is not installed; worker fallback is covered separately')
    calls=[]
    def handle(request):
        calls.append(request);body=json.loads(request.content)
        assert body['contents'][0]['parts'][1]['inline_data']['mime_type']=='image/jpeg'
        return httpx.Response(200,json={'candidates':[{'finishReason':'STOP','content':{'parts':[{'text':json.dumps(samples()['water']['spec'])}]}}]})
    image=io.BytesIO();Image.new('RGB',(140,120),'#edf0d8').save(image,format='PNG');raw=image.getvalue()
    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        pipeline=Pipeline(tmp_path,provider=GeminiUnderstanding('mock-not-real','test-model',client),provider_name='Mocked Gemini transport')
        job,token=pipeline.store.create_job(raw,'image/png','new-uncached-image.png');pipeline.process(job);result=pipeline.store.job(job)
        assert result['status']=='ready',result['error']
        assert result['payload']['generation_method']=='blender'
        assert result['payload']['render']['kind']=='glb'
        path=tmp_path/'assets'/result['payload']['render']['asset_url'].split('/')[-1]
        glb=validate_glb(path.read_bytes());assert len(glb['meshes'])==5
        again,_=pipeline.store.create_job(raw,'image/png','same.png');pipeline.process(again)
        assert len(calls)==1 and pipeline.store.job(again)['payload']['model_cache_hit']
