"""Deterministic boundary tests. Live NIH evidence is recorded separately."""
import copy,json,struct
import pytest
from fastapi.testclient import TestClient
from backend.main import app
from backend.diagram_lab.api import get_pipeline
from backend.diagram_lab.service import Pipeline
from backend.diagram_lab.contracts import DiagramSpec
from backend.scientific_assets.registry import ScientificAssetRegistry,ROOT
from backend.scientific_assets.anatomy import rank,component_bindings,recognized_context
from backend.scientific_assets.nih_provider import NIHScientificAssetProvider
from backend.scientific_assets.nih import source_text
from backend.foundation.errors import PipelineError
from backend.tests.test_diagram_pipeline import image

def spec(topic='human_heart',labels=('Left atrium','Right ventricle')):
    return DiagramSpec.model_validate(dict(topic=topic,subject='Biology',components=[dict(id=label.lower().replace(' ','_'),type='anatomy',label=label) for label in labels],relationships=[],confidence=.95))

@pytest.mark.parametrize('topic,organ,species',[('human_kidney','kidney','human'),('mouse_brain','brain','mouse'),('human_lungs','lung','human'),('frog_heart','heart','frog')])
def test_recognition_context(topic,organ,species):
    value=recognized_context(spec(topic));assert (value.organ,value.species)==(organ,species)

@pytest.mark.parametrize('change',[{'species':'mouse'},{'organ':'kidney'},{'laterality':'right'},{'sex':'female'},{'condition':'abnormal'},{'region':'renal cortex'}])
def test_wrong_identity_is_never_silently_selected(tmp_path,change):
    registry=ScientificAssetRegistry(tmp_path);asset=registry.get('nih-hra-heart-male-v2');s=spec();s.biology=asset.biology.model_copy(update=change)
    assert not rank(s,asset)['compatible']

def test_selection_uses_metadata_coverage_not_fixed_asset_id(tmp_path):
    from backend.scientific_assets.biology import retrieve_biology
    registry=ScientificAssetRegistry(tmp_path);asset=registry.get('nih-hra-heart-male-v2');asset.id='different-approved-heart';registry.register(asset)
    with registry.db() as db:db.execute("DELETE FROM scientific_assets WHERE id='nih-hra-heart-male-v2'")
    selected,hit,detail=retrieve_biology(spec(),registry,None,providers=[])
    assert selected.id=='different-approved-heart' and hit and not detail['discovery_called']

def test_missing_anatomy_stays_unmapped_and_side_ambiguity_is_rejected(tmp_path):
    asset=ScientificAssetRegistry(tmp_path).get('nih-hra-heart-male-v2')
    bindings=component_bindings(spec(labels=('Left atrium','Aorta','Kidney')),asset)
    assert bindings['left_atrium']['node']=='VH_M_left_cardiac_atrium'
    assert bindings['aorta']['node'] is None and bindings['kidney']['node'] is None
    asset.components=[asset.components[0].model_copy(update={'id':'left','label':'Allen_thalamus_L','mesh_id':'L'}),asset.components[0].model_copy(update={'id':'right','label':'Allen_thalamus_R','mesh_id':'R'})]
    assert component_bindings(spec('human_brain',('Thalamus','Left thalamus')),asset)['thalamus']['node'] is None
    assert component_bindings(spec('human_brain',('Left thalamus',)),asset)['left_thalamus']['node']=='L'

def test_upload_calls_provider_validates_real_glb_then_reuses_index(tmp_path,monkeypatch):
    calls=[];s=spec()
    class Recognition:
        def analyze(self,*args):calls.append('recognition');return s
    pipeline=Pipeline(tmp_path,provider=Recognition())
    with pipeline.assets.db() as db:db.execute("DELETE FROM scientific_assets WHERE record LIKE '%NIH%'")
    original=ScientificAssetRegistry(tmp_path/'source').get('nih-hra-heart-male-v2')
    entry=dict(id='21000',title='Human heart',version='2',source_url=original.source_url,license=original.license.model_dump(),biology=original.biology.model_dump(),files=[dict(id=2108249,name='heart.glb',size=4071500)])
    class NIH:
        def discover(self,query):calls.append('NIH discovery');return [{'id':'21000'}]
        def entry(self,id):return copy.deepcopy(entry)
        def download(self,entry,id):calls.append('NIH download');return (ROOT/'public/models/scientific/heart-hra.glb').read_bytes()
    monkeypatch.setattr('backend.scientific_assets.biology.NIHScientificAssetProvider',lambda registry,store:NIHScientificAssetProvider(registry,store,NIH()))
    id,_=pipeline.store.create_job(image(),'image/png','new.png');pipeline.process(id);job=pipeline.store.job(id)
    assert job['status']=='ready',job['error'];bundle=job['payload']
    assert bundle['asset']['id']=='nih-21000-2108249-v2' and bundle['discovery']['discovery_called']
    assert bundle['component_bindings']['left_atrium']['node'].startswith('SourcePart_')
    again,_=pipeline.store.create_job(image(),'image/png','new.png');pipeline.process(again)
    assert pipeline.store.job(again)['payload']['discovery']['origin']=='persistent_registry'
    assert calls==['recognition',*['NIH discovery']*3,'NIH download']

def test_license_and_source_sex_conflicts_fail_before_indexing(tmp_path):
    registry=ScientificAssetRegistry(tmp_path);pipeline=Pipeline(tmp_path);source=registry.get('nih-hra-heart-male-v2')
    entry=dict(id='21000',title='Heart',version='2',source_url=source.source_url,license=source.license.model_dump(),biology=source.biology.model_dump(),files=[{'id':1}])
    class NIH:
        def download(self,*args):return (ROOT/'public/models/scientific/heart-hra.glb').read_bytes()
    adapter=NIHScientificAssetProvider(registry,pipeline.store,NIH())
    entry['license']['redistribution']=False
    with pytest.raises(PipelineError,match='permission'):adapter.retrieve_asset(entry,1)
    entry['license']['redistribution']=True;entry['biology']['sex']='female'
    with pytest.raises(PipelineError) as error:adapter.retrieve_asset(entry,1)
    assert error.value.code=='SOURCE_IDENTITY_CONFLICT' and registry.get('nih-21000-1-v2') is None

def test_discovery_required_is_terminal_saveable_and_rematches_without_ai(tmp_path):
    calls=[]
    class Recognition:
        def analyze(self,*args):calls.append(1);return spec('human_unknown_organelle',('Unknown organelle',))
    pipeline=Pipeline(tmp_path,provider=Recognition());app.dependency_overrides[get_pipeline]=lambda:pipeline
    try:
        with TestClient(app) as client:
            response=client.post('/api/diagram-lab/jobs',files={'file':('unknown.png',image(),'image/png')});assert response.status_code==202
            receipt=response.json();headers={'Authorization':'Bearer '+receipt['access_token']};url='/api/diagram-lab/jobs/'+receipt['job_id']
            result=client.get(url,headers=headers).json();assert result['status']=='discovery_required'
            assert result['result']['discovery']['search_url'].startswith('https://3d.nih.gov/discover?')
            assert result['result']['render']['kind']=='diagram_reference' and result['result']['simulation'] is None
            assert client.post(url+'/save',headers=headers,json={'parameters':{}}).status_code==200
            assert client.post(url+'/match',headers=headers).status_code==202
            assert calls==[1]
        # Restart must preserve the terminal state, rather than mark it interrupted.
        assert Pipeline(tmp_path).store.job(receipt['job_id'])['status']=='discovery_required'
    finally:app.dependency_overrides.pop(get_pipeline,None)

def test_public_metadata_text_references_are_bounded_utf8():
    value='Human kidney';payload='\n3b:T'+format(len(value.encode()),'x')+','+value+'\nnext'
    assert source_text('$3b',payload)==value and source_text('$missing',payload)=='$missing'

def test_previously_indexed_entries_gain_verified_context_without_redownloading(tmp_path):
    registry=ScientificAssetRegistry(tmp_path);pipeline=Pipeline(tmp_path);asset=registry.get('nih-hra-heart-male-v2');identity=asset.biology.model_dump();asset.id='nih-21000-1-v2';asset.biology=None;registry.register(asset)
    class NoDownload:
        def download(self,*args):pytest.fail('An indexed asset must be reused')
    adapter=NIHScientificAssetProvider(registry,pipeline.store,NoDownload())
    entry={'id':'21000','version':'2','files':[{'id':1}],'biology':identity,'license':asset.license.model_dump()}
    assert adapter.retrieve_asset(entry,1).biology.species=='human'
    assert registry.get(asset.id).biology.organ=='heart'

@pytest.mark.parametrize('broken',['missing_scene','invalid_mesh_reference'])
def test_malformed_source_hierarchy_fails_with_meaningful_error(broken):
    from backend.scientific_assets.glb import stable_source_mesh_ids
    raw=(ROOT/'public/models/scientific/heart-hra.glb').read_bytes();length=struct.unpack_from('<I',raw,12)[0];doc=json.loads(raw[20:20+length]);tail=raw[20+length:]
    if broken=='missing_scene':doc.pop('scenes')
    else:doc['nodes'][2]['mesh']=100000
    encoded=json.dumps(doc).encode();encoded+=b' '*((-len(encoded))%4);blob=struct.pack('<III',0x46546c67,2,20+len(encoded)+len(tail))+struct.pack('<II',len(encoded),0x4e4f534a)+encoded+tail
    with pytest.raises(PipelineError) as error:stable_source_mesh_ids(blob)
    assert error.value.code in {'INVALID_SOURCE_SCENE','INVALID_SOURCE_MESH'}
