import json
import logging
from datetime import timedelta
from sqlalchemy import select, update
from pydantic import ValidationError
from botocore.exceptions import BotoCoreError, ClientError
from .config import Settings
from .contracts import DiagramAnalysis
from .entities import AgentExecution, AnalysisRecord, Job, SceneRecord, SimulationRecord, Upload, now
from .errors import PipelineError
from .planning import plan_scene, plan_simulation, select_model
from .providers import BedrockUnderstanding
from .storage import storage_for

ACTIVE = ('understanding', 'validating', 'planning_scene', 'selecting_simulation')
MAX_ATTEMPTS = 3
logger = logging.getLogger('paper2lab.pipeline')


def recover_expired(factory):
    with factory.begin() as db:
        expired = db.scalars(select(Job).where(Job.state.in_(ACTIVE), Job.locked_until < now())).all()
        for job in expired:
            job.state = 'queued' if job.attempts < MAX_ATTEMPTS else 'failed'
            job.retryable = job.attempts < MAX_ATTEMPTS
            job.error_code, job.error_message = 'WORKER_INTERRUPTED', 'Worker lease expired; bounded recovery was scheduled.'
            job.locked_until = None
            job.next_attempt_at = now()
            for log in db.scalars(select(AgentExecution).where(AgentExecution.job_id == job.id, AgentExecution.status == 'running')):
                log.status, log.error_code, log.finished_at = 'interrupted', 'WORKER_INTERRUPTED', now()


def claim_next(factory):
    recover_expired(factory)
    with factory.begin() as db:
        id = db.scalar(select(Job.id).where(Job.state == 'queued', Job.next_attempt_at <= now(), Job.attempts < MAX_ATTEMPTS).order_by(Job.created_at).limit(1))
        if not id:
            return None
        result = db.execute(update(Job).where(Job.id == id, Job.state == 'queued').values(
            state='understanding', attempts=Job.attempts + 1, locked_until=now() + timedelta(minutes=5), error_code=None, error_message=None, retryable=False))
        return id if result.rowcount == 1 else None


class Orchestrator:
    def __init__(self, factory, settings: Settings, provider=None):
        self.factory, self.settings = factory, settings
        self.provider = provider or BedrockUnderstanding(settings)

    def owned_job(self, db, id, attempt):
        job = db.get(Job, id)
        if not job or job.attempts != attempt or job.state not in ACTIVE:
            raise PipelineError('LEASE_LOST', 'This worker no longer owns the job attempt.')
        return job

    def stage(self, id, attempt, name, operation, record=None):
        with self.factory.begin() as db:
            job = self.owned_job(db, id, attempt)
            job.state, job.locked_until = name, now() + timedelta(minutes=5)
            log = AgentExecution(job_id=id, stage=name, attempt=attempt, status='running')
            db.add(log)
            db.flush()
            log_id = log.id
        value = operation()
        output = value.model_dump(mode='json') if hasattr(value, 'model_dump') else value
        with self.factory.begin() as db:
            self.owned_job(db, id, attempt)
            log = db.get(AgentExecution, log_id)
            log.status, log.output, log.finished_at = 'succeeded', output, now()
            if record:
                existing = db.scalar(select(record).where(record.job_id == id))
                if existing:
                    existing.payload = output
                else:
                    db.add(record(job_id=id, payload=output))
        logger.info(json.dumps({'event':'agent_stage', 'job_id':id, 'stage':name, 'attempt':attempt, 'status':'succeeded'}))
        return value

    def run_claimed(self, id):
        with self.factory() as db:
            job = db.get(Job, id)
            if job is None or job.state != 'understanding':
                raise ValueError('Job must be claimed before orchestration')
            attempt = job.attempts
            upload = db.get(Upload, job.upload_id)
            storage = storage_for(self.settings, upload.storage_backend)
            preview_key = upload.preview_key
        try:
            # File reads occur outside database transactions, just like cloud calls.
            def understand():
                preview = storage.get(preview_key, 12 * 1024 * 1024)
                output = self.provider.understand(preview)
                return DiagramAnalysis.model_validate(output.model_dump() if isinstance(output, DiagramAnalysis) else output)
            analysis = self.stage(id, attempt, 'understanding', understand, AnalysisRecord)
            selected = []
            def validate():
                parameters, result, checks = select_model(analysis)
                selected.extend([parameters, result, checks])
                return {'experiment':analysis.candidate_experiment, 'parameters':parameters.model_dump(), 'checks':checks}
            self.stage(id, attempt, 'validating', validate)
            self.stage(id, attempt, 'planning_scene', lambda:plan_scene(analysis), SceneRecord)
            self.stage(id, attempt, 'selecting_simulation', lambda:plan_simulation(analysis, *selected), SimulationRecord)
            with self.factory.begin() as db:
                job = self.owned_job(db, id, attempt)
                job.state, job.locked_until = 'planned', None
        except PipelineError as error:
            if error.code != 'LEASE_LOST':
                self.fail(id, attempt, error)
        except ClientError as error:
            code = error.response.get('Error', {}).get('Code', '')
            transient = code in {'ThrottlingException', 'ServiceUnavailableException', 'ModelTimeoutException', 'InternalServerException', 'RequestTimeout'}
            self.fail(id, attempt, PipelineError('CLOUD_TEMPORARY' if transient else 'CLOUD_REJECTED',
                'Cloud provider is temporarily unavailable.' if transient else 'Cloud provider rejected the request. Check model access, region and configuration.', transient))
        except BotoCoreError:
            self.fail(id, attempt, PipelineError('CLOUD_CONNECTION', 'Cloud connection failed.', True))
        except (ValidationError, ValueError, KeyError, TypeError):
            self.fail(id, attempt, PipelineError('INVALID_STRUCTURED_OUTPUT', 'Interpretation or parameters failed strict validation.'))
        except (OSError, RuntimeError):
            self.fail(id, attempt, PipelineError('PROCESSING_FAILED', 'Processing failed; no scientific result was substituted.'))

    def fail(self, id, attempt, error):
        with self.factory.begin() as db:
            try:
                job = self.owned_job(db, id, attempt)
            except PipelineError:
                return
            job.state = 'needs_configuration' if error.code == 'MODEL_NOT_CONFIGURED' else 'unsupported' if error.code == 'UNSUPPORTED_DIAGRAM' else 'queued' if error.retryable and attempt < MAX_ATTEMPTS else 'failed'
            job.error_code, job.error_message = error.code, error.message
            job.retryable = error.retryable and attempt < MAX_ATTEMPTS
            job.locked_until, job.next_attempt_at = None, now() + timedelta(seconds=min(60, 2**attempt))
            for log in db.scalars(select(AgentExecution).where(AgentExecution.job_id == id, AgentExecution.attempt == attempt, AgentExecution.status == 'running')):
                log.status, log.error_code, log.finished_at = 'failed', error.code, now()
        logger.warning(json.dumps({'event':'job_failed', 'job_id':id, 'attempt':attempt, 'code':error.code, 'retryable':error.retryable and attempt<MAX_ATTEMPTS}))
