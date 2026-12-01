"""Importer boundaries and regressions for the student's actual diagram labels."""
import copy,json
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from backend.main import app
from backend.diagram_lab.api import get_pipeline
from backend.diagram_lab.service import Pipeline
from backend.diagram_lab.contracts import DiagramSpec
from backend.scientific_assets.contracts import ScientificAsset,BiologicalContext
from backend.scientific_assets.anatomy import rank,recognized_context,search_variants
from backend.scientific_assets.nih import parse_reference,NIHProvider
from backend.scientific_assets.nih_provider import NIHScientificAssetProvider
from backend.scientific_assets.registry import ScientificAssetRegistry,ROOT
from backend.foundation.errors import PipelineError
from backend.tests.test_diagram_pipeline import image

FIXTURES=Path(__file__).parent/'fixtures'
def diagram(topic,labels,region=''):
    return DiagramSpec.model_validate({'topic':topic,'subject':'Biology','biology':{'organ':'brain','species':'human','region':region} if 'brain' in topic else None,'components':[{'id':label.lower().replace(' ','_'),'type':'anatomy','label':label} for label in labels],'relationships':[],'confidence':.9})
def captured(organ):return ScientificAsset.model_validate_json((FIXTURES/f'nih-{organ}-asset.json').read_text(encoding='utf-8'))

def test_brain_cns_does_not_become_a_long_search_or_require_textbook_mesh_names():
    spec=diagram('human_brain_anatomy',['cerebrum','cerebellum','brainstem'],'central nervous system')
    assert search_variants(recognized_context(spec))==['brain','human brain','cerebrum']
    match=rank(spec,captured('brain'));assert match['compatible'] and match['coverage']==0 and match['scope']=='partial_reference'
    assert all(value['node'] is None for value in match['bindings'].values())

def test_urinary_system_gets_a_right_kidney_reference_without_a_fabricated_left_kidney():
    spec=diagram('human_urinary_system',['Left Kidney','Right Kidney','Left Ureter','Right Ureter','Urinary Bladder','Urethra'])
    match=rank(spec,captured('kidney'));assert match['compatible'] and match['coverage']==pytest.approx(1/6)
    assert match['bindings']['right_kidney']['node']=='ScientificModelRoot'
    assert all(match['bindings'][id]['node'] is None for id in ['left_kidney','left_ureter','right_ureter','urinary_bladder','urethra'])
    assert not rank(spec,captured('brain'))['compatible']

@pytest.mark.parametrize('reference,expected',[('20959',('20959',None)),('3DPX-020959',('20959',None)),('https://3d.nih.gov/entries/3DPX-020959?version=2',('20959','2')),('https://3d.nih.gov/entries/20959/',('20959',None))])
def test_public_entry_ids_and_urls(reference,expected):assert parse_reference(reference)==expected

@pytest.mark.parametrize('reference',['http://3d.nih.gov/entries/20959','https://evil.example/entries/20959','https://3d.nih.gov.evil.example/entries/20959','https://user:secret@3d.nih.gov/entries/20959','https://3d.nih.gov/api/private','https://3d.nih.gov/entries/20959?version=2&version=1','../../private','https://3d.nih.gov:not-a-port/entries/20959'])
def test_import_references_never_become_arbitrary_network_requests(reference):
    with pytest.raises(PipelineError):parse_reference(reference)

def test_query_variants_deduplicate_entries_and_preserve_failed_search_limitations(tmp_path):
    registry=ScientificAssetRegistry(tmp_path);entry={'id':'21000','title':'Heart','source_url':'https://3d.nih.gov/entries/21000','biology':registry.get('nih-hra-heart-male-v2').biology.model_dump(),'license':{'redistribution':True},'files':[]};calls=[]
    class Public:
        def discover(self,query):
            calls.append(query)
            if query=='heart':raise PipelineError('SOURCE_TIMEOUT','Search temporarily unavailable')
            return [{'id':'3DPX-021000'},{'id':'21000'}]
        def entry(self,id):calls.append(id);return entry
    result=NIHScientificAssetProvider(registry,None,Public()).discover_assets(BiologicalContext(organ='heart',species='human',region='thorax'))
    assert result['queries']==['heart','human heart','cardiac'] and len(result['candidates'])==1
    assert result['search_attempts'][0]['outcome']=='unavailable' and calls.count('21000')==1
    assert result['candidates'][0]['discovered_via']=='public_search'

@pytest.fixture
def import_case(tmp_path,monkeypatch):
    calls=[]
    class Recognition:
        def analyze(self,*args):calls.append('recognition');return diagram('human_heart',['Textbook label'])
    pipeline=Pipeline(tmp_path,provider=Recognition());source=pipeline.assets.get('nih-hra-heart-male-v2')
    entry={'id':'21000','title':'Heart, Male','source_url':source.source_url,'version':'2','biology':source.biology.model_dump(),'license':source.license.model_dump(),'files':[{'id':2108249,'name':'heart.glb','size':4071500}]}
    with pipeline.assets.db() as db:db.execute("DELETE FROM scientific_assets WHERE record LIKE '%NIH%'")
    id,token=pipeline.store.create_job(image(),'image/png','actual-upload-boundary.png');pipeline.process(id);assert pipeline.store.job(id)['status']=='discovery_required'
    def download(*args):calls.append('download');return (ROOT/'public/models/scientific/heart-hra.glb').read_bytes()
    monkeypatch.setattr(NIHScientificAssetProvider,'describe',lambda self,reference:copy.deepcopy(entry));monkeypatch.setattr(NIHProvider,'download',download)
    app.dependency_overrides[get_pipeline]=lambda:pipeline
    try:
        with TestClient(app) as client:yield client,pipeline,id,{'Authorization':'Bearer '+token},entry,calls
    finally:app.dependency_overrides.pop(get_pipeline,None)

def test_import_attaches_immediately_and_reuses_original_analysis_and_future_cache(import_case):
    client,pipeline,id,headers,entry,calls=import_case;url=f'/api/diagram-lab/jobs/{id}/import-model';body={'reference':'https://3d.nih.gov/entries/21000','file_id':2108249}
    response=client.post(url,headers=headers,json=body);assert response.status_code==200,response.text
    result=response.json();assert not result['cache_hit'] and result['result']['render']['kind']=='glb'
    assert result['result']['discovery']['origin']=='manual_import' and result['result']['discovery']['coverage']==0
    assert pipeline.store.job(id)['status']=='ready' and result['result']['render']['asset_url'].startswith('/api/diagram-lab/assets/')
    assert client.post(url,headers=headers,json=body).json()['cache_hit'] and calls==['recognition','download']
    again,_=pipeline.store.create_job(image(),'image/png','same-upload.png');pipeline.process(again)
    assert pipeline.store.job(again)['payload']['discovery']['origin']=='persistent_registry' and calls==['recognition','download']

@pytest.mark.parametrize('bad',['license','organ','species','file'])
def test_bad_import_does_not_replace_existing_experiment(import_case,bad):
    client,pipeline,id,headers,entry,calls=import_case
    if bad=='license':entry['license']['redistribution']=False
    if bad=='organ':entry['biology']['organ']='brain'
    if bad=='species':entry['biology']['species']='mouse'
    response=client.post(f'/api/diagram-lab/jobs/{id}/import-model',headers=headers,json={'reference':'21000','file_id':999 if bad=='file' else 2108249})
    assert response.status_code in (403,422) and pipeline.store.job(id)['status']=='discovery_required'
    assert calls==['recognition']

def test_model_import_requires_owning_job_token(import_case):
    client,pipeline,id,headers,entry,calls=import_case
    response=client.post(f'/api/diagram-lab/jobs/{id}/import-model',json={'reference':'21000','file_id':2108249})
    assert response.status_code==404 and calls==['recognition']

def test_source_download_has_a_total_time_budget(monkeypatch):
    import httpx
    from types import SimpleNamespace
    from backend.scientific_assets import http
    moments=iter([0,9]);monkeypatch.setattr(http,'time',SimpleNamespace(monotonic=lambda:next(moments)))
    with httpx.Client(transport=httpx.MockTransport(lambda r:httpx.Response(200,content=b'bounded data'))) as client:
        with pytest.raises(PipelineError) as error:http.get('https://3d.nih.gov/entries/1',client=client,timeout=8)
    assert error.value.code=='SOURCE_TIMEOUT'

def test_approved_references_are_verified_before_unranked_search_hits(tmp_path):
    ids=[];asset=captured('brain')
    class Search:
        def discover(self,query):return [{'id':str(i)} for i in range(1,8)]
        def entry(self,id):
            ids.append(id)
            if id!='20960':raise PipelineError('SOURCE_NOT_FOUND','Unrelated search hit')
            return {'id':id,'biology':asset.biology.model_dump(),'license':asset.license.model_dump(),'source_url':asset.source_url,'title':asset.title,'files':[]}
    result=NIHScientificAssetProvider(ScientificAssetRegistry(tmp_path),None,Search()).discover_assets(BiologicalContext(organ='brain',species='human'))
    assert ids[0]=='20960' and len(ids)==2
    assert result['candidates'][0]['discovered_via']=='approved_entry_hint'
