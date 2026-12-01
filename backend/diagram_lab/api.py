import os
import re
from functools import lru_cache
from pathlib import Path
from fastapi import APIRouter, BackgroundTasks, Depends, File, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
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
def create(request:Request,background:BackgroundTasks,file:UploadFile=File(...),pipeline=Depends(get_pipeline)):
    limiter.check(request,20)
    try:
        data=file.file.read(4*1024*1024+1)
        if not data or len(data)>4*1024*1024:raise PipelineError('UPLOAD_SIZE','Choose a nonempty PNG or JPEG smaller than 4 MiB.',status=413)
        try:format=validate_image(data)
        except ValueError as error:raise PipelineError('INVALID_IMAGE','Upload is not a valid PNG or JPEG, or exceeds 4096 pixels per side.') from error
        mime='image/jpeg' if format=='jpeg' else 'image/png'
        if file.content_type!=mime:raise PipelineError('CONTENT_TYPE','Image content type does not match its file signature.',status=415)
        id,token=pipeline.store.create_job(data,mime,Path(file.filename or 'diagram').name)
        background.add_task(pipeline.process,id)
        return dict(job_id=id,access_token=token,status='queued')
    finally:file.file.close()


@router.get('/jobs/{id}')
def status(id:str,request:Request,pipeline=Depends(get_pipeline)):
    job=authorized(request,id,pipeline)
    return dict(job_id=id,status=job['status'],progress=job['progress'],error=job['error'],result=job['payload'] if job['status']=='ready' else None,
        interpretation=job['payload'].get('analysis') if job['status']=='awaiting_generation_approval' else None)


class GenerationApproval(BaseModel):
    model_config=ConfigDict(extra='forbid')
    approve_billable_generation:bool


@router.post('/jobs/{id}/generate',status_code=202)
def generate(id:str,request:Request,approval:GenerationApproval,background:BackgroundTasks,pipeline=Depends(get_pipeline)):
    authorized(request,id,pipeline)
    raise PipelineError('EXTERNAL_GENERATION_REMOVED','Meshy/Tripo generation is disabled. Approved local Blender builders run automatically for supported diagrams.',status=410)


class SaveRequest(BaseModel):
    model_config=ConfigDict(extra='forbid')
    parameters:dict=Field(default_factory=dict)
    view_state:dict|None=None


@router.post('/jobs/{id}/save')
def save(id:str,request:Request,body:SaveRequest,pipeline=Depends(get_pipeline)):
    job=authorized(request,id,pipeline)
    if job['status']!='ready':raise PipelineError('JOB_NOT_READY','The model must be ready before saving.',status=409)
    experiment=job['payload']['render'].get('experiment')
    model=job['payload'].get('model')
    try:parameters=model_parameters(model,body.parameters) if model else {}
    except (ValidationError,ValueError) as error:raise PipelineError('INVALID_PARAMETERS','Saved parameters are outside the approved scientific schema.') from error
    if experiment is None and body.parameters:raise PipelineError('NO_SOLVER','This illustration has no dynamic scientific parameters.')
    view_state=None
    if body.view_state is not None:
        from .scene_spec import ViewState
        try:view_state=ViewState.model_validate(body.view_state).model_dump()
        except ValidationError as error:raise PipelineError('INVALID_VIEW_STATE','Invalid component visibility or exploded-view state.') from error
        ids={c['id'] for c in job['payload'].get('analysis',{}).get('components',[])}|{n['id'] for n in job['payload']['render'].get('nodes',[]) if n.get('label')}
        if set(view_state['hidden_component_ids'])-ids or view_state['selected_component_id'] and view_state['selected_component_id'] not in ids:raise PipelineError('UNKNOWN_COMPONENT','Saved view refers to an unknown component.')
    verification=None
    if experiment:
        if model.get('family')=='core':
            result=core_run(experiment,parameters);verification=core_verification(result)
        else:
            result=run_simulation(experiment,PARAMETERS[experiment].model_validate(parameters))
            checks=validate_result(result)
            verification={'checks':checks,'computed_summary':result['summary'],'engine':result['engine']}
        if verification and not all(c['passed'] for c in verification['checks']):raise PipelineError('SCIENCE_FAILED','The saved scientific run failed its invariants.')
    return pipeline.store.save(job,parameters,verification,view_state)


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
    path=pipeline.store.root/'assets'/f'{digest}.glb'
    if not path.is_file():raise PipelineError('NOT_FOUND','Asset not found.',status=404)
    return FileResponse(path,media_type='model/gltf-binary',headers={'Cache-Control':'public, max-age=31536000, immutable','X-Content-Type-Options':'nosniff'})


def install_errors(app):
    @app.exception_handler(PipelineError)
    async def error_response(request,error):return JSONResponse({'error':{'code':error.code,'message':error.message}},status_code=error.status)
