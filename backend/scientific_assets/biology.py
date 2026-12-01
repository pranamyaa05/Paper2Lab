"""Upload-time biological discovery, source validation and ranked component binding."""
from .anatomy import recognized_context,rank,component_bindings
from .nih_provider import NIHScientificAssetProvider
from .providers import DiscoveryRequired,ScientificAssetProvider
from ..foundation.errors import PipelineError

def retrieve_biology(spec,registry,store,providers=None):
    required=recognized_context(spec)
    local=[]
    for asset in registry.search(subject='biology'):
        if asset.visualization_kind=='simplified_procedural':continue
        match=rank(spec,asset)
        if match['compatible']:local.append((match['score'],asset,match))
    # Metadata and verified part coverage decide selection, never a fixed asset ID.
    local.sort(key=lambda item:(-item[0],item[1].id))
    if local:
        return local[0][1],True,{'state':'matched','origin':'persistent_registry','coverage':local[0][2]['coverage'],'scope':local[0][2]['scope'],'unavailable':local[0][2]['unavailable'],'discovery_called':False,'explanation':'Compatible source anatomy selected. Diagram-label coverage is reported separately; unavailable structures are not fabricated.'}
    providers:list[ScientificAssetProvider]=providers if providers is not None else [NIHScientificAssetProvider(registry,store)]
    attempts=[];ranked=[]
    for provider in providers:
        discovery=provider.discover_assets(required);attempts.append(discovery)
        for candidate in discovery['candidates']:
            if not candidate.get('compatible_metadata'):continue
            files=sorted((f for f in candidate['files'] if f.get('size',0)<=32*1024*1024),key=lambda f:f.get('size',0))
            if not files:continue
            try:
                asset=provider.retrieve_asset(candidate,files[0]['id'])
                match=rank(spec,asset)
                candidate.update(asset_id=asset.id,coverage=match['coverage'],score=match['score'],rejection_reason=match['reason'])
                if match['compatible']:ranked.append((match['score'],asset,match))
            except PipelineError as error:candidate['rejection_reason']=error.code+': '+error.message
    ranked+=local;ranked.sort(key=lambda item:(-item[0],item[1].id))
    detail={'state':'discovery_required','required':required.model_dump(),'discovery_called':bool(providers),'providers':attempts,'search_url':attempts[0]['search_url'] if attempts else 'https://3d.nih.gov/discover','explanation':'Automatic discovery could not verify a suitable reference. This does not establish that no NIH models exist. Select a candidate or import an NIH entry here; visible-image extrusion or the original 2D reference is optional.'}
    if ranked:
        return ranked[0][1],False,{**detail,'state':'matched','origin':'runtime_provider','coverage':ranked[0][2]['coverage'],'scope':ranked[0][2]['scope'],'unavailable':ranked[0][2]['unavailable'],'explanation':'A verified reference model was selected using source identity. Named-part coverage is reported separately; missing anatomy remains unbound.'}
    template=retrieve_template(spec,registry)
    if template:return template[0],True,{**detail,**template[2],'discovery_called':bool(providers)}
    raise DiscoveryRequired(detail)

def retrieve_template(spec,registry):
    candidates=[]
    for asset in registry.search(subject='biology'):
        if asset.visualization_kind!='simplified_procedural':continue
        match=rank(spec,asset)
        if match['compatible']:candidates.append((match['score'],asset,match))
    if not candidates:return None
    candidates.sort(key=lambda row:(-row[0],row[1].id));_,asset,match=candidates[0]
    return asset,True,dict(state='matched',origin='constrained_educational_template',coverage=match['coverage'],scope='simplified_educational',unavailable=match['unavailable'],discovery_called=False,explanation='Simplified educational anatomy from an approved fixed template. It is not measured anatomy or a physiological simulation. NIH import remains available.')
