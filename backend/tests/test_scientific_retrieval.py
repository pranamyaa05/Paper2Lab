import io,json,hashlib,sqlite3
from pathlib import Path
from types import SimpleNamespace
import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from backend.main import app
from backend.scientific_assets.registry import ScientificAssetRegistry,ROOT
from backend.scientific_assets.contracts import ScientificAsset,ExperimentSpec
from backend.scientific_assets.nih import NIHProvider
from backend.scientific_assets.pubchem import PubChemProvider,interpret
from backend.scientific_assets.storage import S3AssetStorage,storage
from backend.diagram_lab.contracts import DiagramSpec
from backend.diagram_lab.service import Pipeline
from backend.foundation.errors import PipelineError
from backend.mechanics.models import SCHEMAS,run,spring_point,SpringParameters

FIXTURES=Path(__file__).parent/'fixtures'

def test_registry_persists_source_license_meshes_and_integrity(tmp_path):
    r=ScientificAssetRegistry(tmp_path);a=r.get('nih-hra-heart-male-v2')
    assert a.license.identifier=='CC-BY-4.0' and a.license.redistribution and len(a.components)==15
    assert a.components[-1].mesh_id=='VH_M_heart'  # Existing source assembly, plus 14 mesh parts.
    raw=(ROOT/'public'/a.asset_url.lstrip('/')).read_bytes();assert hashlib.sha256(raw).hexdigest()==a.sha256
    assert ScientificAssetRegistry(tmp_path).get(a.id).version==a.version
    bad=a.model_dump();bad['license']['redistribution']=False
    with pytest.raises(ValidationError):ScientificAsset.model_validate(bad)

def test_nih_observed_routes_license_and_actual_source_mesh(tmp_path):
    record=json.loads((FIXTURES/'nih-heart-metadata.json').read_text())
    payload='0:'+json.dumps({'submission':record})
    html='<a href="https://creativecommons.org/licenses/by/4.0/">CC-BY</a><script>self.__next_f.push([1,'+json.dumps(payload)+'])</script>'
    raw=(ROOT/'public/models/scientific/heart-hra.glb').read_bytes();calls=[]
    def handle(request):
        calls.append(str(request.url))
        if request.url.path=='/api/download':
            assert request.url.params['submissionId']=='43511' and request.url.params['fileIds']=='2108249'
            return httpx.Response(200,content=raw)
        if request.url.path=='/discover':return httpx.Response(200,text='<a href="/entries/3DPX-021000">Heart</a>')
        assert request.url.path=='/entries/21000';return httpx.Response(200,text=html)
    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        provider=NIHProvider(client);entry=provider.entry('21000');assert entry['license']['redistribution']
        assert provider.download(entry,2108249)==raw
        assert provider.discover('heart')[0]['id']=='3DPX-021000'
        entry['license']['redistribution']=False
        with pytest.raises(PipelineError):provider.download(entry,2108249)
    assert len(calls)==3

def test_nih_changed_metadata_and_untrusted_ids_fail_closed():
    with httpx.Client(transport=httpx.MockTransport(lambda r:httpx.Response(200,text='<html>layout changed</html>'))) as client:
        provider=NIHProvider(client)
        with pytest.raises(PipelineError) as error:provider.entry('21000')
        assert error.value.code=='NIH_CONTRACT_CHANGED'
        with pytest.raises(PipelineError):provider.entry('../../private')

def test_client_rendered_nih_search_returns_honest_external_reference():
    with httpx.Client(transport=httpx.MockTransport(lambda r:httpx.Response(200,text='<html>Client-rendered discover</html>'))) as client:
        result=NIHProvider(client).discover('heart valves')
        assert result[0]['id'] is None and result[0]['discovery_mode']=='external_reference'
        assert result[0]['source_url']=='https://3d.nih.gov/discover?q=heart+valves&sort=relevant'

def test_pubchem_actual_coordinate_fixture_and_documented_requests(tmp_path):
    registry=ScientificAssetRegistry(tmp_path);calls=[]
    # Start without the bundled water record to exercise the actual HTTP shape.
    with registry.db() as db:db.execute("DELETE FROM scientific_assets WHERE id='pubchem-962'")
    raw=(FIXTURES/'pubchem-water-3d.json').read_bytes()
    def handle(request):
        calls.append(str(request.url))
        if '/name/' in request.url.path:return httpx.Response(200,json={'IdentifierList':{'CID':[962]}})
        if '/property/' in request.url.path:return httpx.Response(200,json={'PropertyTable':{'Properties':[{'CID':962,'MolecularFormula':'H2O','MolecularWeight':'18.015'}]}})
        assert request.url.path.endswith('/cid/962/record/JSON') and request.url.params['record_type']=='3d'
        return httpx.Response(200,content=raw)
    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        provider=PubChemProvider(registry,client);a,hit=provider.retrieve('water');assert not hit
        assert a.molecular_data['molar_mass']==18.015 and a.molecular_data['coordinate_dimension']==3
        assert [b['order'] for b in a.molecular_data['bonds']]==[1,1]
        again,hit=provider.retrieve('water');assert hit and again.id==a.id and len(calls)==3

def test_missing_pubchem_conformer_remains_explicit_2d(tmp_path):
    registry=ScientificAssetRegistry(tmp_path)
    record=json.loads((FIXTURES/'pubchem-water-3d.json').read_text());c=record['PC_Compounds'][0];c['id']['id']['cid']=999999;c['coords'][0]['conformers'][0].pop('z')
    calls=[]
    def handle(request):
        calls.append(str(request.url))
        if '/name/' in request.url.path:return httpx.Response(200,json={'IdentifierList':{'CID':[999999]}})
        if request.url.params.get('record_type')=='3d':return httpx.Response(404,json={'Fault':{'Code':'PUGREST.NotFound'}})
        if '/property/' in request.url.path:return httpx.Response(200,json={'PropertyTable':{'Properties':[{'CID':999999,'MolecularFormula':'H2O','MolecularWeight':'18.015'}]}})
        return httpx.Response(200,json=record)
    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        asset,_=PubChemProvider(registry,client).retrieve('explicit test record')
        assert asset.molecular_data['coordinate_dimension']==2
        assert any('No 3D conformer' in a for a in asset.assumptions)

def test_source_http_errors_and_size_are_meaningful():
    from backend.scientific_assets.http import get
    for status,code in [(404,'SOURCE_NOT_FOUND'),(429,'SOURCE_RATE_LIMIT'),(503,'SOURCE_UNAVAILABLE')]:
        with httpx.Client(transport=httpx.MockTransport(lambda r:httpx.Response(status))) as client:
            with pytest.raises(PipelineError) as error:get('https://3d.nih.gov/entries/1',client=client)
            assert error.value.code==code
    with httpx.Client(transport=httpx.MockTransport(lambda r:httpx.Response(200,content=b'x'*101))) as client:
        with pytest.raises(PipelineError):get('https://3d.nih.gov/entries/1',client=client,limit=100)

def test_s3_is_explicit_and_streams_close_and_hashes_match(tmp_path,monkeypatch):
    monkeypatch.setenv('ASSET_STORAGE','s3')
    with pytest.raises(PipelineError):storage(tmp_path)
    monkeypatch.setenv('AWS_ASSET_STORAGE_ENABLED','true');monkeypatch.setenv('ASSET_S3_BUCKET','unit-test-not-a-real-bucket')
    raw=(ROOT/'public/models/scientific/heart-library-case51.glb').read_bytes();digest=hashlib.sha256(raw).hexdigest();body=io.BytesIO(raw);calls=[]
    class Fake:
        def upload_fileobj(self,stream,bucket,key,**kwargs):
            calls.append(key);assert kwargs['ExtraArgs']['ServerSideEncryption']=='AES256';assert stream.read()==raw
        def get_object(self,**kwargs):return {'Body':body}
    store=S3AssetStorage(tmp_path/'upload',Fake());assert store.put(raw)==digest
    download=S3AssetStorage(tmp_path/'download',Fake());assert download.read(digest)==raw and body.closed
    assert download.read(digest)==raw
    assert calls==['paper2lab/assets/'+digest+'.glb']

@pytest.mark.parametrize('damping',[0,.25,2*(12**.5),8])
def test_spring_exact_response_agrees_with_independent_scipy(damping):
    from scipy.integrate import solve_ivp
    # Larger damping is used only for an independent helper check of all regimes.
    p=SimpleNamespace(mass=1,stiffness=12,damping=damping,displacement=.5,velocity=.2)
    reference=solve_ivp(lambda t,y:[y[1],(-p.damping*y[1]-p.stiffness*y[0])/p.mass],(0,4),[p.displacement,p.velocity],t_eval=[0,1,2,4],rtol=1e-10,atol=1e-12)
    for i,t in enumerate(reference.t):
        point=spring_point(p,float(t));assert point['displacement']==pytest.approx(reference.y[0,i],abs=1e-8);assert point['velocity']==pytest.approx(reference.y[1,i],abs=1e-8)

@pytest.mark.parametrize('mass1,mass2',[(1,1),(1,2),(3,1)])
def test_atwood_newton_laws_energy_and_travel(mass1,mass2):
    r=run('atwood_pulley',{'mass1':mass1,'mass2':mass2});assert all(c['passed'] for c in r['verification']['checks']);assert abs(r['series'][-1]['displacement'])<=1+1e-12
    assert r['summary']['acceleration']==pytest.approx(9.81*(mass2-mass1)/(mass1+mass2))

def test_retrieval_replaces_real_heart_primitives_without_ai_or_blender(tmp_path):
    data=json.loads((FIXTURES/'heart-recognition.json').read_text())['diagram']
    class Provider:
        calls=0
        def analyze(self,*args):self.calls+=1;return DiagramSpec.model_validate(data)
    class NoBlender:
        def build(self,*args):pytest.fail('Retrieved anatomy must not invoke Blender')
    from backend.tests.test_diagram_pipeline import image
    provider=Provider();p=Pipeline(tmp_path,provider=provider,blender=NoBlender());job,token=p.store.create_job(image(),'image/png','unfamiliar-heart.png');p.process(job);result=p.store.job(job)
    assert result['status']=='ready',result['error'];bundle=result['payload'];assert bundle['asset']['id']=='nih-hra-heart-male-v2' and bundle['generation_method']=='retrieved'
    assert bundle['simulation'] is None and bundle['component_bindings']['right_atrium']['node']=='VH_M_right_cardiac_atrium'
    assert bundle['component_bindings']['aorta']['node'] is None
    ExperimentSpec.model_validate(bundle['experiment_spec'])
    again,_=p.store.create_job(image(),'image/png','same.png');p.process(again);assert provider.calls==1 and p.store.job(again)['payload']['model_cache_hit']

def test_http_error_envelopes_and_cached_molecular_endpoint(tmp_path):
    from backend.diagram_lab.api import get_pipeline
    p=Pipeline(tmp_path);app.dependency_overrides[get_pipeline]=lambda:p
    try:
        with TestClient(app,raise_server_exceptions=False) as client:
            r=client.post('/api/simulations/pendulum/run',json={'parameters':{'mass':-1}});assert r.status_code==422 and r.json()['error']['code']=='HTTP_422'
            r=client.post('/api/mechanics/spring_mass/run',json={'parameters':{'mass':1}});assert r.status_code==200 and all(c['passed'] for c in r.json()['verification']['checks'])
            r=client.post('/api/mechanics/atwood_pulley/run',json={'parameters':{'mass1':1,'mass2':2}});assert r.status_code==200 and r.json()['summary']['acceleration']==pytest.approx(3.27)
            r=client.get('/api/scientific-assets/molecules?name=water');assert r.status_code==200 and r.json()['cache_hit']
    finally:app.dependency_overrides.pop(get_pipeline,None)

def test_uploaded_spring_gets_a_solver_only_for_valid_topology(tmp_path):
    from backend.mechanics.binding import bind
    registry=ScientificAssetRegistry(tmp_path)
    spec=DiagramSpec.model_validate({'topic':'spring_mass','subject':'Physics','components':[{'id':'support','type':'anchor','role':'support'},{'id':'spring','type':'spring','role':'spring'},{'id':'mass','type':'mass','role':'mass'}],'relationships':[{'from':'support','to':'spring'},{'from':'spring','to':'mass'}],'parameters':{'mass':2,'stiffness':20},'confidence':.9})
    result=bind(spec,registry);assert result['id']=='spring_mass' and result['simulation']['parameters']['mass']==2
    assert result['mapping']['mass']=='mass'
    spec.relationships.pop()
    with pytest.raises(PipelineError):bind(spec,registry)
