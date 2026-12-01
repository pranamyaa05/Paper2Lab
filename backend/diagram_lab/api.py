import os
import re
from functools import lru_cache
from pathlib import Path
from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, Request, UploadFile
from typing import Literal
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from ..services import validate_image
from ..schemas import PARAMETERS
from ..simulation_service import run_simulation
from ..validation import validate_result
from ..foundation.errors import PipelineError
from ..foundation.security import LocalRateLimiter
from .registry import ROOT
from .registry import model_parameters
from ..core_lab.models import run as core_run, verification as core_verification
from .service import Pipeline

router=APIRouter(prefix='/api/diagram-lab',tags=['Diagram to interactive 3D'])
limiter=LocalRateLimiter()


@lru_cache(maxsize=1)
def get_pipeline():return Pipeline(Path(os.getenv('DIAGRAM_LAB_DATA_DIR') or ROOT/'.local/diagram-lab'))


def authorized(request,id,pipeline):
    header=request.headers.get('authorization','')
    token=header[7:] if header.startswith('Bearer ') else ''
    job=pipeline.store.job(id,token)
    if job is None:raise PipelineError('NOT_FOUND','Experiment job not found or access token is invalid.',status=404)
    return job


@router.get('/config')
def configuration(pipeline=Depends(get_pipeline)):return pipeline.configuration()


@router.get('/models')
def models(pipeline=Depends(get_pipeline)):return pipeline.configuration()['models']


@router.post('/jobs',status_code=202)
def create(request:Request,background:BackgroundTasks,file:UploadFile=File(...),species:Literal['','human','mouse','rat','frog','zebrafish']=Form(''),pipeline=Depends(get_pipeline)):
    limiter.check(request,20)
    try:
        data=file.file.read(4*1024*1024+1)
        if not data or len(data)>4*1024*1024:raise PipelineError('UPLOAD_SIZE','Choose a nonempty PNG or JPEG smaller than 4 MiB.',status=413)
        try:format=validate_image(data)
        except ValueError as error:raise PipelineError('INVALID_IMAGE','Upload is not a valid PNG or JPEG, or exceeds 4096 pixels per side.') from error
        mime='image/jpeg' if format=='jpeg' else 'image/png'
        if file.content_type!=mime:raise PipelineError('CONTENT_TYPE','Image content type does not match its file signature.',status=415)
        id,token=pipeline.store.create_job(data,mime,Path(file.filename or 'diagram').name)
        if species:pipeline.store.update(id,'queued',0,{'recognition_context':{'species':species}})
        background.add_task(pipeline.process,id)
        return dict(job_id=id,access_token=token,status='queued')
    finally:file.file.close()


@router.get('/jobs/{id}')
def status(id:str,request:Request,pipeline=Depends(get_pipeline)):
    job=authorized(request,id,pipeline)
    return dict(job_id=id,status=job['status'],progress=job['progress'],error=job['error'],result=job['payload'] if job['status'] in {'ready','discovery_required'} else None,
        interpretation=job['payload'].get('analysis') if job['status']=='awaiting_generation_approval' else None)


class GenerationApproval(BaseModel):
    model_config=ConfigDict(extra='forbid')
    approve_billable_generation:bool

@router.post('/jobs/{id}/match',status_code=202)
def rematch(id:str,request:Request,background:BackgroundTasks,pipeline=Depends(get_pipeline)):
    limiter.check(request,20);job=authorized(request,id,pipeline)
    if job['status'] not in {'ready','discovery_required','unsupported','failed'}:raise PipelineError('JOB_BUSY','Wait for this job to finish before retrying matching.',status=409)
    payload={**job['payload'],'recognition_context':{**job['payload'].get('recognition_context',{})}};payload['recognition_context'].pop('visualization_mode',None)
    pipeline.store.update(id,'queued',0,payload);background.add_task(pipeline.process,id)
    return {'job_id':id,'status':'queued'}

class ModelImportRequest(BaseModel):
    model_config=ConfigDict(extra='forbid')
    reference:str=Field(min_length=1,max_length=512)
    file_id:int=Field(gt=0)

@router.post('/jobs/{id}/import-model')
def import_model(id:str,request:Request,body:ModelImportRequest,pipeline=Depends(get_pipeline)):
    """Import, validate and attach in one operation. Never re-run image recognition."""
    limiter.check(request,10)
    from .contracts import DiagramSpec
    from ..scientific_assets.anatomy import compatible,recognized_context
    from ..scientific_assets.contracts import BiologicalContext
    from ..scientific_assets.nih_provider import NIHScientificAssetProvider
    with pipeline.lock:
        job=authorized(request,id,pipeline)
        if job['status'] not in {'ready','discovery_required'}:raise PipelineError('JOB_BUSY','Wait for the diagram analysis before selecting a model.',status=409)
        spec=DiagramSpec.model_validate(job['payload']['analysis'])
        if job['payload'].get('recognition_context',{}).get('species'):spec.biology=(spec.biology or BiologicalContext()).model_copy(update={'species':job['payload']['recognition_context']['species']})
        provider=NIHScientificAssetProvider(pipeline.assets,pipeline.store);entry=provider.describe(body.reference)
        ok,reason=compatible(recognized_context(spec),BiologicalContext.model_validate(entry.get('biology',{})))
        if not ok:raise PipelineError('INCOMPATIBLE_SOURCE',reason)
        hit=pipeline.assets.get(f'nih-{entry["id"]}-{body.file_id}-v{entry["version"]}') is not None
        asset=provider.retrieve_asset(entry,body.file_id)
        payload={**job['payload'],'recognition_context':{**job['payload'].get('recognition_context',{}),'asset_id':asset.id}}
        payload['recognition_context'].pop('visualization_mode',None)
        pipeline.store.update(id,'queued',0,payload);pipeline.process(id)
        completed=pipeline.store.job(id)
        if completed['status']!='ready':
            error=completed['error'] or {};pipeline.store.update(id,job['status'],job['progress'],job['payload'])
            raise PipelineError(error.get('code','IMPORT_FAILED'),error.get('message','The source model could not be attached.'))
        return {'result':completed['payload'],'cache_hit':hit,'imported_asset_id':asset.id}

class BiologyViewRequest(BaseModel):
    model_config=ConfigDict(extra='forbid')
    mode:Literal['template','extrusion','reference']

@router.post('/jobs/{id}/biology-view')
def biology_view(id:str,request:Request,body:BiologyViewRequest,pipeline=Depends(get_pipeline)):
    limiter.check(request,20)
    from .contracts import DiagramSpec
    from ..scientific_assets.anatomy import is_biology
    with pipeline.lock:
        job=authorized(request,id,pipeline)
        if job['status'] not in {'ready','discovery_required'}:raise PipelineError('JOB_BUSY','Wait for analysis before changing the biology view.',status=409)
        if not is_biology(DiagramSpec.model_validate(job['payload']['analysis'])):raise PipelineError('BIOLOGY_ONLY','This view is available only for biology diagrams.')
        context={**job['payload'].get('recognition_context',{}),'visualization_mode':body.mode};context.pop('asset_id',None)
        pipeline.store.update(id,'queued',0,{**job['payload'],'recognition_context':context});pipeline.process(id);done=pipeline.store.job(id)
        if done['status'] not in {'ready','discovery_required'}:
            error=done['error'] or {};pipeline.store.update(id,job['status'],job['progress'],job['payload']);raise PipelineError(error.get('code','BIOLOGY_VIEW_FAILED'),error.get('message','This biology view could not be prepared.'))
        return {'result':done['payload']}


@router.post('/jobs/{id}/generate',status_code=202)
def generate(id:str,request:Request,approval:GenerationApproval,background:BackgroundTasks,pipeline=Depends(get_pipeline)):
    authorized(request,id,pipeline)
    raise PipelineError('EXTERNAL_GENERATION_REMOVED','Meshy/Tripo generation is disabled. Approved local Blender builders run automatically for supported diagrams.',status=410)


class SaveRequest(BaseModel):
    model_config=ConfigDict(extra='forbid')
    parameters:dict=Field(default_factory=dict)
    view_state:dict|None=None


def saved_view_state(job,value):
    view_state=None
    if value is not None:
        from .scene_spec import ViewState
        try:
            view_state=ViewState.model_validate(value).model_dump()
            if view_state['molecule_style'] is None:view_state.pop('molecule_style')
            if view_state['calculations'] is None:view_state.pop('calculations')
            if view_state['show_diagram_approximation'] is None:view_state.pop('show_diagram_approximation')
            for key in ('education_mode','show_anatomy_labels','focus_on_select','extrusion_depth','region_assignments'):
                if view_state[key] is None:view_state.pop(key)
        except ValidationError as error:raise PipelineError('INVALID_VIEW_STATE','Invalid component visibility or exploded-view state.') from error
        ids={c['id'] for c in job['payload'].get('analysis',{}).get('components',[])}|{n['id'] for n in job['payload']['render'].get('nodes',[]) if n.get('label')}
        ids|={g['id'] for g in job['payload'].get('asset',{}).get('educational_groups',[])}
        regions={r['id'] for r in job['payload']['render'].get('image_extrusion',{}).get('regions',[])};ids|=regions
        assignments=view_state.get('region_assignments',{})
        if set(assignments)-regions or set(assignments.values())-({c['id'] for c in job['payload'].get('analysis',{}).get('components',[])}|{''}):raise PipelineError('UNKNOWN_COMPONENT','Region assignments must use existing masks and recognized labels.')
        if set(view_state['hidden_component_ids'])-ids or view_state['selected_component_id'] and view_state['selected_component_id'] not in ids:raise PipelineError('UNKNOWN_COMPONENT','Saved view refers to an unknown component.')
    return view_state


@router.post('/jobs/{id}/save')
def save(id:str,request:Request,body:SaveRequest,pipeline=Depends(get_pipeline)):
    job=authorized(request,id,pipeline)
    if job['status'] not in {'ready','discovery_required'}:raise PipelineError('JOB_NOT_READY','The model or labeled approximation must be ready before saving.',status=409)
    experiment=job['payload']['render'].get('experiment')
    mechanical=job['payload']['render'].get('mechanics')
    if mechanical:
        from ..mechanics.models import SCHEMAS as MECHANICAL_SCHEMAS,run as mechanical_run
        try:parameters=MECHANICAL_SCHEMAS[mechanical].model_validate(body.parameters).model_dump()
        except ValidationError as error:raise PipelineError('INVALID_PARAMETERS','Saved mechanical parameters exceed the supported range.') from error
        result=mechanical_run(mechanical,parameters)
        return pipeline.store.save(job,parameters,result['verification'],saved_view_state(job,body.view_state),result['series'][0])
    model=job['payload'].get('model')
    try:parameters=model_parameters(model,body.parameters) if model else {}
    except (ValidationError,ValueError) as error:raise PipelineError('INVALID_PARAMETERS','Saved parameters are outside the approved scientific schema.') from error
    if experiment is None and body.parameters:raise PipelineError('NO_SOLVER','This illustration has no dynamic scientific parameters.')
    view_state=saved_view_state(job,body.view_state)
    verification=None;initial_state=None
    if experiment:
        if model.get('family')=='core':
            result=core_run(experiment,parameters);verification=core_verification(result)
        else:
            result=run_simulation(experiment,PARAMETERS[experiment].model_validate(parameters))
            checks=validate_result(result)
            verification={'checks':checks,'computed_summary':result['summary'],'engine':result['engine']}
        if verification and not all(c['passed'] for c in verification['checks']):raise PipelineError('SCIENCE_FAILED','The saved scientific run failed its invariants.')
        initial_state=result['series'][0] if result and result['series'] else result['summary'] if result else {}
    return pipeline.store.save(job,parameters,verification,view_state,initial_state)


@router.get('/experiments/{id}')
def reopen(id:str,request:Request,pipeline=Depends(get_pipeline)):
    header=request.headers.get('authorization','');token=header[7:] if header.startswith('Bearer ') else ''
    bundle=pipeline.store.experiment(id,token)
    if bundle is None:raise PipelineError('NOT_FOUND','Saved experiment not found or access token is invalid.',status=404)
    return bundle


@router.get('/jobs/{id}/original')
def original(id:str,request:Request,pipeline=Depends(get_pipeline)):
    job=authorized(request,id,pipeline)
    return FileResponse(job['original'],media_type=job['mime'],filename='original-diagram',headers={'Cache-Control':'no-store','X-Content-Type-Options':'nosniff'})


@router.get('/assets/{digest}.glb')
def asset(digest:str,pipeline=Depends(get_pipeline)):
    if not re.fullmatch(r'[a-f0-9]{64}',digest):raise PipelineError('NOT_FOUND','Asset not found.',status=404)
    from ..scientific_assets.storage import storage
    from botocore.exceptions import BotoCoreError,ClientError
    if not (pipeline.store.root/'assets'/f'{digest}.glb').is_file():
        with pipeline.store.db() as db:known=db.execute('SELECT 1 FROM asset_blobs WHERE digest=?',(digest,)).fetchone()
        if not known:raise PipelineError('NOT_FOUND','Asset not found.',status=404)
    try:data=storage(pipeline.store.root/'assets').read(digest)
    except (BotoCoreError,ClientError) as error:raise PipelineError('STORAGE_UNAVAILABLE','Configured asset storage is unavailable. Check its permissions and endpoint.',True,503) from error
    if data is None:raise PipelineError('NOT_FOUND','Asset not found.',status=404)
    return Response(data,media_type='model/gltf-binary',headers={'Cache-Control':'public, max-age=31536000, immutable','ETag':'"'+digest+'"','X-Content-Type-Options':'nosniff'})


def install_errors(app):
    @app.exception_handler(PipelineError)
    async def error_response(request,error):return JSONResponse({'error':{'code':error.code,'message':error.message,'retryable':error.retryable}},status_code=error.status)
