"""NIH adapter: observed public website plus operator-approved entry hints.

Website parsing is opportunistic and fails closed. It is not a stable API.
"""
import hashlib,json
from urllib.parse import urlencode
from .nih import NIHProvider,BASE,parse_reference
from .contracts import ScientificAsset,License,AssetComponent,BiologicalContext
from .registry import ROOT
from .glb import stable_source_mesh_ids
from .anatomy import compatible,search_variants
from .errors import PipelineError

class NIHScientificAssetProvider:
    name='NIH 3D'
    def __init__(self,registry,store,nih=None):self.registry,self.store,self.nih=registry,store,nih or NIHProvider(registry=registry)

    def discover_assets(self,required):
        variants=search_variants(required);query=variants[0] if variants else 'biology anatomy'
        search_url=BASE+'/discover?'+urlencode({'q':query,'sort':'relevant'})
        result={'provider':self.name,'search_url':search_url,'query':query,'discovery_called':True,'candidates':[],'explanation':'NIH has no stable documented general search API. Public-site discovery is best effort; approved entry hints are checked against live metadata.'}
        hits=[];result['queries']=variants;result['search_attempts']=[]
        for phrase in variants:
            try:
                found=self.nih.discover(phrase);hits.extend(found)
                result['search_attempts'].append({'query':phrase,'outcome':'external_reference' if any(h.get('discovery_mode')=='external_reference' for h in found) else 'candidate_links' if found else 'no_candidates_obtained'})
            except PipelineError as error:result['search_attempts'].append({'query':phrase,'outcome':'unavailable','error':{'code':error.code,'message':error.message}})
        result['search_outcome']='external_reference' if any(h.get('discovery_mode')=='external_reference' for h in hits) else 'candidate_links' if hits else 'unavailable'
        ids={}
        for hit in hits:
            try:
                id,_=parse_reference(hit.get('source_url') or hit.get('id',''));ids.setdefault(id,'public_search')
            except PipelineError:continue
        hints=json.loads((ROOT/'public/scientific/nih-approved-entries.json').read_text(encoding='utf-8'))['entries']
        approved=[hint['id'] for hint in hints if (hint['organ']==required.organ or required.organ=='intestine' and hint['organ'] in ('small intestine','large intestine')) and hint['species']==required.species]
        for id in approved:ids.setdefault(id,'approved_entry_hint')
        # Verify approved references before spending the bounded metadata budget
        # on older, unverified search hits. Origin still records public search
        # versus an approved hint, so a seed is never called a search result.
        ordered=sorted(ids.items(),key=lambda item:(item[0] not in approved,item[0]))
        for id,origin in ordered[:2]:
            try:
                entry=self.describe(id)
                ok,reason=compatible(required,BiologicalContext.model_validate(entry.get('biology',{})))
                result['candidates'].append({**entry,'discovered_via':origin,'compatible_metadata':ok and entry['license']['redistribution'],'rejection_reason':reason or ('' if entry['license']['redistribution'] else 'License not approved for redistribution')})
            except PipelineError as error:
                result['candidates'].append({'id':id,'source_url':BASE+'/entries/'+id,'compatible_metadata':False,'rejection_reason':error.code+': '+error.message})
        result['candidates'].sort(key=lambda c:(not c.get('compatible_metadata'),c.get('id','')))
        return result

    def describe(self,id):return self.nih.entry(id)

    def retrieve_asset(self,entry,file_id):
        if not entry['license']['redistribution']:raise PipelineError('LICENSE_RESTRICTED','Source redistribution permission is not verified.',status=403)
        if not any(f['id']==file_id for f in entry['files']):raise PipelineError('INVALID_SOURCE_FILE','Select a GLB listed by the verified source entry.')
        asset_id=f'nih-{entry["id"]}-{file_id}-v{entry["version"]}'
        cached=self.registry.get(asset_id)
        if cached:
            if cached.biology is None and entry.get('biology'):
                cached.biology=BiologicalContext.model_validate(entry['biology']);self.registry.register(cached)
            return cached
        raw,parts=stable_source_mesh_ids(self.nih.download(entry,file_id))
        sex_markers={'male' for _,_,_,names in parts for name in names if name.startswith('VH_M_')}|{'female' for _,_,_,names in parts for name in names if name.startswith('VH_F_')}
        if len(sex_markers)==1 and entry.get('biology',{}).get('sex') and entry['biology']['sex'] not in sex_markers:raise PipelineError('SOURCE_IDENTITY_CONFLICT','The source mesh sex markers conflict with the entry metadata; this asset was not indexed.')
        url=self.store.asset(raw)
        license=License.model_validate(entry['license']);license.attribution+=' Mesh identifiers normalized for Paper2Lab; source geometry unchanged.'
        asset=ScientificAsset(id=asset_id,topic=entry['title'].lower().replace(' ','_'),subject='biology',title=entry['title'],source='NIH 3D public entry',source_url=entry['source_url'],license=license,asset_url=url,format='glb',components=[AssetComponent(id=id,mesh_id=mesh,label=label,source_names=names,explanation=f'Source anatomical label: {label}. Select to inspect the original source geometry; no physiological behavior is inferred.') for id,mesh,label,names in parts],geometry_validation='Actual self-contained GLB and source mesh names validated',review_status='Source reference anatomy; clinical review not independently verified',offline_available=True,version=entry['version'],sha256=hashlib.sha256(raw).hexdigest(),biology=entry.get('biology'),assumptions=['Source reference geometry, not a patient-specific reconstruction of the uploaded image.','Only structures present in actual source mesh labels can be bound.'])
        if asset.biology and asset.biology.organ:
            asset.components.append(AssetComponent(id='whole_organ',mesh_id='ScientificModelRoot',label=asset.biology.organ.title(),explanation='Whole source reference organ. This group contains existing source geometry, not a new anatomical structure.'))
        return self.registry.register(asset)
