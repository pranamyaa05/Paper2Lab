import hashlib
import logging
import secrets
from datetime import timedelta, timezone
from pathlib import Path
from uuid import uuid4
from fastapi import APIRouter, Depends, File, Request, UploadFile
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from starlette.responses import JSONResponse, Response
from botocore.exceptions import BotoCoreError, ClientError
from .config import Settings, get_settings
from .contracts import DiagramAnalysis, SceneSpec, SimulationSpec
from .database import session_factory
from .entities import AgentExecution, AnalysisRecord, Job, SceneRecord, SimulationRecord, Upload, now
from .errors import PipelineError
from .orchestrator import MAX_ATTEMPTS
from .security import LocalRateLimiter, token_hash, valid_token
from .storage import storage_for
from .uploads import validate_upload

router = APIRouter(prefix='/api/v1', tags=['Phase 1 durable diagram pipeline'])
limiter = LocalRateLimiter()
logger = logging.getLogger('paper2lab.pipeline')


def factory(settings: Settings = Depends(get_settings)):
    return session_factory(settings.database_url)


def authorized_job(request, db, id):
    job = db.get(Job, id)
    authorization = request.headers.get('authorization', '')
    token = authorization.removeprefix('Bearer ') if authorization.startswith('Bearer ') else ''
    if not job or not valid_token(token, job.access_hash) or job.access_expires_at.replace(tzinfo=timezone.utc) <= now():
        raise PipelineError('JOB_NOT_FOUND', 'Job not found or access has expired.', status=404)
    return job


def write_access(request, settings):
    expected = settings.upload_key.get_secret_value()
    if expected and not secrets.compare_digest(request.headers.get('x-upload-key', ''), expected):
        raise PipelineError('UPLOAD_AUTH_REQUIRED', 'An operator upload key is required.', status=401)


def view(job):
    return dict(id=job.id, upload_id=job.upload_id, state=job.state, attempts=job.attempts,
        error=None if not job.error_code else dict(code=job.error_code, message=job.error_message, retryable=job.retryable),
        created_at=job.created_at, updated_at=job.updated_at,
        phase1_boundary='planned; learning generation and pack export are later milestones')


@router.get('/health/live')
def live():
    return {'status':'alive', 'api_version':'1.0'}


@router.get('/health/ready')
def ready(settings: Settings = Depends(get_settings), sessions=Depends(factory)):
    try:
        with sessions() as db:
            revision = db.execute(text('SELECT version_num FROM alembic_version')).scalar()
            db.execute(text('SELECT id FROM processing_jobs LIMIT 1'))
        if revision != '0001_foundation':
            raise ValueError('Migration revision mismatch')
        storage_ready = settings.storage_backend == 'local' or bool(settings.s3_bucket)
        return dict(status='ready', database='connected-and-migrated', storage='local' if settings.storage_backend=='local' else 's3-configured-not-live-verified',
            understanding='configured-not-live-verified' if settings.bedrock_model_id and settings.bedrock_image_input_enabled else 'needs_configuration',
            storage_configured=storage_ready)
    except (SQLAlchemyError, ValueError):
        return JSONResponse({'status':'not-ready', 'error':{'code':'DATABASE_NOT_READY','message':'Database unavailable or migrations not applied.'}}, status_code=503)


@router.post('/diagrams', status_code=202)
def upload_diagram(request: Request, file: UploadFile = File(...), settings: Settings = Depends(get_settings), sessions=Depends(factory)):
    write_access(request, settings)
    limiter.check(request, settings.rate_per_minute)
    stored, storage = [], None
    try:
        data = file.file.read(settings.max_upload_bytes + 1)
        validated = validate_upload(data, file.content_type, settings)
        storage = storage_for(settings)
        prefix = uuid4().hex
        original_key, preview_key = f'{prefix}/original.{validated.extension}', f'{prefix}/preview.png'
        for key, body, content_type in [(original_key,data,validated.media_type), (preview_key,validated.preview,'image/png')]:
            storage.put(key, body, content_type)
            stored.append(key)
        token = secrets.token_urlsafe(32)
        with sessions.begin() as db:
            record = Upload(filename=Path((file.filename or 'diagram').replace('\\','/')).name[:128].replace('\r','').replace('\n',''),
                media_type=validated.media_type, byte_size=len(data), sha256=hashlib.sha256(data).hexdigest(),
                storage_backend=settings.storage_backend, original_key=original_key, preview_key=preview_key,
                width=validated.width, height=validated.height, pages=validated.pages)
            db.add(record)
            db.flush()
            job = Job(upload_id=record.id, access_hash=token_hash(token), access_expires_at=now()+timedelta(days=7), state='queued')
            db.add(job)
            db.flush()
            result = {**view(job), 'access_token':token, 'authorization':'Use Authorization: Bearer <access_token>. Token is returned only once.',
                'analyzed_pages':[1], 'total_pages':validated.pages, 'preview_dimensions':[validated.width,validated.height]}
        return result
    except Exception:
        if storage:
            for key in stored:
                try:
                    storage.delete(key)
                except (OSError, BotoCoreError, ClientError):
                    logger.warning('Private object cleanup failed; administrator orphan cleanup is required.')
        raise
    finally:
        file.file.close()


@router.get('/jobs/{id}')
def job_status(id: str, request: Request, sessions=Depends(factory)):
    with sessions() as db:
        return view(authorized_job(request, db, id))


@router.post('/jobs/{id}/retry', status_code=202)
def retry(id: str, request: Request, settings: Settings = Depends(get_settings), sessions=Depends(factory)):
    write_access(request, settings)
    limiter.check(request, settings.rate_per_minute)
    with sessions.begin() as db:
        job = authorized_job(request, db, id)
        if job.state not in {'needs_configuration','failed'} or job.attempts >= MAX_ATTEMPTS or not (job.retryable or job.error_code=='MODEL_NOT_CONFIGURED'):
            raise PipelineError('RETRY_NOT_ALLOWED', 'Job is active, unsupported, nonretryable or at its attempt limit.', status=409)
        job.state, job.next_attempt_at = 'queued', now()
        job.error_code, job.error_message = None, None
        return view(job)


def artifact(id, request, sessions, model, contract):
    with sessions() as db:
        job = authorized_job(request, db, id)
        row = db.scalar(select(model).where(model.job_id == id))
        if not row or (model is not AnalysisRecord and job.state != 'planned'):
            raise PipelineError('OUTPUT_NOT_READY', 'This validated output is not available for the current job state.', status=409)
        return contract.model_validate_json(__import__('json').dumps(row.payload))


@router.get('/jobs/{id}/analysis', response_model=DiagramAnalysis)
def analysis(id: str, request: Request, sessions=Depends(factory)):
    return artifact(id, request, sessions, AnalysisRecord, DiagramAnalysis)


@router.get('/jobs/{id}/scene', response_model=SceneSpec)
def scene(id: str, request: Request, sessions=Depends(factory)):
    return artifact(id, request, sessions, SceneRecord, SceneSpec)


@router.get('/jobs/{id}/simulation', response_model=SimulationSpec)
def simulation(id: str, request: Request, sessions=Depends(factory)):
    return artifact(id, request, sessions, SimulationRecord, SimulationSpec)


@router.get('/jobs/{id}/executions')
def executions(id: str, request: Request, sessions=Depends(factory)):
    with sessions() as db:
        authorized_job(request, db, id)
        logs = db.scalars(select(AgentExecution).where(AgentExecution.job_id==id).order_by(AgentExecution.started_at)).all()
        return [dict(stage=log.stage, attempt=log.attempt, status=log.status, output=log.output, error_code=log.error_code,
            started_at=log.started_at, finished_at=log.finished_at) for log in logs]


def private_content(id, request, sessions, settings, preview):
    with sessions() as db:
        job = authorized_job(request, db, id)
        record = db.get(Upload, job.upload_id)
        key, backend = (record.preview_key if preview else record.original_key), record.storage_backend
        media_type = 'image/png' if preview else record.media_type
    data = storage_for(settings, backend).get(key, 12*1024*1024 if preview else settings.max_upload_bytes)
    return Response(data, media_type=media_type, headers={'Content-Disposition':'attachment; filename="diagram-preview.png"' if preview else 'attachment; filename="original-diagram"'})


@router.get('/jobs/{id}/original')
def original(id: str, request: Request, settings: Settings=Depends(get_settings), sessions=Depends(factory)):
    return private_content(id, request, sessions, settings, False)


@router.get('/jobs/{id}/preview')
def preview(id: str, request: Request, settings: Settings=Depends(get_settings), sessions=Depends(factory)):
    return private_content(id, request, sessions, settings, True)


def install_handlers(app):
    @app.exception_handler(PipelineError)
    async def pipeline_error(request, error):
        return JSONResponse({'error':{'code':error.code,'message':error.message,'retryable':error.retryable}}, status_code=error.status)

    @app.exception_handler(SQLAlchemyError)
    async def database_error(request, error):
        return JSONResponse({'error':{'code':'DATABASE_UNAVAILABLE','message':'Database is unavailable; check its service and migrations.','retryable':True}}, status_code=503)
