from fastapi import APIRouter,Depends,Query,Request
from pydantic import BaseModel,Field,ConfigDict
import hashlib
from .nih import NIHProvider
from .pubchem import PubChemProvider
from .binding import asset_render,experiment_spec
from ..diagram_lab.api import get_pipeline
from ..foundation.errors import PipelineError

router=APIRouter(prefix='/api/scientific-assets',tags=['Scientific asset retrieval'])
from ..foundation.security import LocalRateLimiter
limiter=LocalRateLimiter()

@router.get('')
def assets(topic:str='',subject:str|None=None,pipeline=Depends(get_pipeline)):
    return {'assets':[a.model_dump() for a in pipeline.assets.search(topic,subject)]}

@router.get('/providers')
def providers():
    return {'NIH 3D':{'mode':'Public website discovery and verified per-entry downloads; no documented general API was found','source':'https://3d.nih.gov/faqs','license_policy':'Per-entry verified redistribution permission required'},'PubChem':{'mode':'Documented PUG REST; cached-first name/CID and source conformers','source':'https://pubchem.ncbi.nlm.nih.gov/docs/pug-rest'}}

@router.get('/nih/search')
def nih_search(request:Request,q:str=Query(min_length=1,max_length=100),pipeline=Depends(get_pipeline)):
    limiter.check(request,30)
    return {'results':NIHProvider(registry=pipeline.assets).discover(q)}

@router.get('/nih/entries/{id}')
def nih_entry(id:str,request:Request,pipeline=Depends(get_pipeline)):
    limiter.check(request,30);return NIHProvider(registry=pipeline.assets).entry(id)

@router.get('/nih/entry')
def nih_reference(request:Request,reference:str=Query(min_length=1,max_length=512),pipeline=Depends(get_pipeline)):
    limiter.check(request,30);return NIHProvider(registry=pipeline.assets).entry(reference)

class RetrievalRequest(BaseModel):
    model_config=ConfigDict(extra='forbid')
    file_id:int=Field(gt=0)

@router.post('/nih/entries/{id}/retrieve')
def nih_retrieve(id:str,body:RetrievalRequest,request:Request,pipeline=Depends(get_pipeline)):
    limiter.check(request,10)
    from .nih_provider import NIHScientificAssetProvider
    provider=NIHScientificAssetProvider(pipeline.assets,pipeline.store);entry=provider.describe(id)
    hit=pipeline.assets.get(f'nih-{entry["id"]}-{body.file_id}-v{entry["version"]}') is not None
    asset=provider.retrieve_asset(entry,body.file_id)
    return {'asset':asset.model_dump(),'cache_hit':hit,'render':asset_render(asset),'experiment_spec':experiment_spec(asset)}

@router.get('/molecules')
def molecule(request:Request,name:str=Query(min_length=1,max_length=100),pipeline=Depends(get_pipeline)):
    limiter.check(request,30)
    asset,hit=PubChemProvider(pipeline.assets).retrieve(name)
    return {'asset':asset.model_dump(),'cache_hit':hit,'render':asset_render(asset),'experiment_spec':experiment_spec(asset)}
