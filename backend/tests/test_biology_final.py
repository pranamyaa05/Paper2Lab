"""Biology scope, masks, educational binding and genuine exported asset checks."""
import copy,hashlib,io,json
from pathlib import Path
import numpy as np
import pytest
from PIL import Image,ImageDraw
from fastapi.testclient import TestClient
from backend.main import app
from backend.diagram_lab.api import get_pipeline
from backend.diagram_lab.service import Pipeline
from backend.diagram_lab.generation import validate_glb
from backend.scientific_assets.registry import ScientificAssetRegistry,ROOT
from backend.scientific_assets.anatomy import recognized_context,search_variants
from backend.scientific_assets.education import enrich
from backend.scientific_assets.contracts import ScientificAsset
from backend.scientific_assets.segmentation import segment
from backend.scientific_assets.biology import retrieve_biology
from backend.tests.test_biology_discovery import spec

def png(colored=False):
    im=Image.new('RGB',(300,220),'white')
    if colored:ImageDraw.Draw(im).ellipse((60,40,240,190),fill=(200,90,110))
    out=io.BytesIO();im.save(out,format='PNG');return out.getvalue()

def test_respiratory_topic_without_lung_label_selects_short_lung_queries():
    s=spec('human_respiratory_system',('Trachea','Right lobe','Left lobe','Bronchi'))
    assert recognized_context(s).organ=='lung'
    assert search_variants(recognized_context(s))==['lung','human lung','lungs']

def test_masks_fail_honestly_and_color_masks_do_not_invent_semantics():
    s=spec('human_unknown_organelle',('Unknown structure',))
    assert segment(png(),s)['status']=='segmentation_failed'
    result=segment(png(True),s)
    assert result['status']=='contours_validated'
    assert all(r['component_id'] is None and r['mapping_status']=='unassigned_mask_requires_review' for r in result['regions'])

def test_actual_private_lung_mask_when_available():
    path=ROOT/'.local/biology-final/lung-upload.png';analysis=ROOT/'.local/biology-final/lung-analysis.json'
    if not path.is_file() or not analysis.is_file():pytest.skip('Private original student image is not distributed')
    from backend.diagram_lab.contracts import DiagramSpec
    result=segment(path.read_bytes(),DiagramSpec.model_validate_json(analysis.read_text(encoding='utf-8')))
    assert result['status']=='contours_validated'
    assert {r['id'] for r in result['regions']}=={'image_left_lung','image_right_lung','visible_trachea','visible_bronchi'}
    assert all(r['mapping_status']=='reviewed_visible_annotation' for r in result['regions'])
    assert all(r['pixel_area']>100 and 3<=len(r['contour'])<=128 for r in result['regions'])

def test_brain_mapping_is_version_locked_and_excludes_thalamus():
    record=json.loads((ROOT/'backend/tests/fixtures/nih-brain-asset.json').read_text(encoding='utf-8'));asset=ScientificAsset.model_validate(record)
    mapped=enrich(asset)
    assert [g.label for g in mapped.educational_groups if 'beginner' in g.modes]==['Cerebrum','Cerebellum','Brainstem']
    ids={c.mesh_id for c in asset.components};assert all(set(g.members)<=ids for g in mapped.educational_groups)
    thalamus={c.mesh_id for c in asset.components if 'thalamus' in c.label.lower()}
    assert not thalamus.intersection(next(g.members for g in mapped.educational_groups if g.label=='Cerebrum'))
    wrong=asset.model_copy(deep=True);wrong.sha256='0'*64;wrong.educational_groups=[]
    assert enrich(wrong).educational_groups==[]

@pytest.mark.parametrize('organ,mesh_count',[('lung',18),('brain',4),('kidney',4)])
def test_actual_blender_exports_have_named_groups_and_textured_materials(tmp_path,organ,mesh_count):
    asset=ScientificAssetRegistry(tmp_path).get('educational-'+organ+'-v1');raw=(ROOT/'public'/asset.asset_url.lstrip('/')).read_bytes();doc=validate_glb(raw)
    assert hashlib.sha256(raw).hexdigest()==asset.sha256
    assert len(doc['meshes'])==mesh_count
    names={n['name'] for n in doc['nodes']};assert all(set(g.members)<=names for g in asset.educational_groups)
    assert any('normalTexture' in m for m in doc['materials'])
    assert all(m['pbrMetallicRoughness']['roughnessFactor']>=.6 for m in doc['materials'])

def test_source_then_template_priority_and_discovery_attempt_are_preserved(tmp_path):
    r=ScientificAssetRegistry(tmp_path);calls=[]
    class Empty:
        def discover_assets(self,context):calls.append(context.organ);return {'provider':'test-only','search_url':'https://3d.nih.gov/discover','candidates':[]}
    a,_,detail=retrieve_biology(spec('human_lung',('Trachea',)),r,None,providers=[Empty()])
    assert a.id=='educational-lung-v1' and detail['discovery_called'] and calls==['lung']
    assert detail['origin']=='constrained_educational_template'
    a,_,detail=retrieve_biology(spec(),r,None,providers=[Empty()]);assert a.id=='nih-hra-heart-male-v2' and not detail['discovery_called']

def test_owner_can_switch_views_save_depth_and_reopen_without_recognition(tmp_path):
    calls=[]
    class Recognition:
        def analyze(self,*args):calls.append(1);return spec('human_lung',('Trachea','Left lung','Right lung'))
    p=Pipeline(tmp_path,provider=Recognition());id,token=p.store.create_job(png(True),'image/png','lungs.png')
    # Prepare a saved analysis directly; no provider/network needed for view changes.
    s=Recognition().analyze();p.store.update(id,'ready',100,{'analysis':s.model_dump(),'analysis_source':'Explicit test fixture'})
    app.dependency_overrides[get_pipeline]=lambda:p
    try:
        with TestClient(app) as client:
            url='/api/diagram-lab/jobs/'+id;headers={'Authorization':'Bearer '+token}
            assert client.post(url+'/biology-view',json={'mode':'template'}).status_code==404
            template=client.post(url+'/biology-view',headers=headers,json={'mode':'template'});assert template.status_code==200,template.text
            assert template.json()['result']['generation_method']=='educational_template'
            result=client.post(url+'/biology-view',headers=headers,json={'mode':'extrusion'}).json()['result']
            assert result['render']['kind']=='image_extrusion'
            region=result['render']['image_extrusion']['regions'][0]['id']
            view=dict(hidden_component_ids=[],exploded=False,selected_component_id=region,extrusion_depth=2.3,region_assignments={region:'trachea'})
            # IDs come from recognized analysis, not generated geometry.
            view['region_assignments']={region:s.components[0].id}
            saved=client.post(url+'/save',headers=headers,json={'parameters':{},'view_state':view});assert saved.status_code==200,saved.text
            assert client.get('/api/diagram-lab/experiments/'+saved.json()['id'],headers=headers).json()['view_state']['extrusion_depth']==2.3
            view['extrusion_depth']=100
            assert client.post(url+'/save',headers=headers,json={'parameters':{},'view_state':view}).status_code==422
            reference=client.post(url+'/biology-view',headers=headers,json={'mode':'reference'}).json()['result'];assert reference['render']['kind']=='diagram_reference'
            assert reference['simulation'] is None and calls==[1]
    finally:app.dependency_overrides.pop(get_pipeline,None)
