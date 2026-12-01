import logging
import os
from pathlib import Path
from dotenv import load_dotenv
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError
from botocore.exceptions import BotoCoreError, ClientError
import httpx
from .schemas import PARAMETERS, RunRequest, Simulation, DiagramResponse, VoiceRequest, VoiceResponse
from .models import ENGINES
from .simulation_service import run_simulation
from .registry import experiment
from .validation import validate_result
from . import services
from .version import SCHEMA_VERSION, MODEL_VERSION

load_dotenv(Path(__file__).resolve().parents[1] / '.env')
app = FastAPI(title='Paper2Lab scientific engines', version='1.0.0')
app.add_middleware(CORSMiddleware,
    allow_origins=[origin.strip() for origin in os.getenv('ALLOWED_ORIGINS', 'http://127.0.0.1:5173,http://localhost:5173').split(',') if origin.strip()],
    allow_methods=['GET', 'POST'], allow_headers=['Content-Type', 'Authorization'])
logger = logging.getLogger('paper2lab')

def parse(experiment_id: str, parameters: dict):
    if experiment_id not in PARAMETERS:
        raise HTTPException(404, 'Unsupported experiment')
    try:
        return PARAMETERS[experiment_id].model_validate(parameters)
    except ValidationError as error:
        raise HTTPException(422, error.errors(include_context=False, include_url=False)) from error

@app.get('/api/health')
def health():
    return dict(status='ok', mode='local', schemaVersion=SCHEMA_VERSION, modelVersion=MODEL_VERSION, environment=os.getenv('APP_ENV','development'),assetRegistryVersion='scientific-assets-1',experimentSpecVersion='experiment-spec-1',databaseBackend='sqlite',assetStorageBackend=os.getenv('ASSET_STORAGE','local'),integrations={
        'bedrock': 'configured' if os.getenv('BEDROCK_MODEL_ID') else 'not-configured',
        's3': 'configured' if os.getenv('S3_BUCKET') else 'not-configured',
        'elevenlabs': 'configured' if os.getenv('ELEVENLABS_API_KEY') and os.getenv('ELEVENLABS_VOICE_ID') else 'not-configured'})

@app.get('/api/experiments')
def experiments():
    return [experiment(key) for key in PARAMETERS]

@app.get('/api/experiments/{experiment_id}')
def get_experiment(experiment_id: str):
    parse(experiment_id, {})
    return experiment(experiment_id)

@app.post('/api/simulations/{experiment_id}/run', response_model=Simulation, response_model_exclude_none=True)
def run(experiment_id: str, request: RunRequest):
    params = parse(experiment_id, request.parameters)
    return run_simulation(experiment_id, params)

@app.post('/api/simulations/{experiment_id}/validate')
def validate(experiment_id: str, request: RunRequest):
    params = parse(experiment_id, request.parameters)
    checks = validate_result(run_simulation(experiment_id, params))
    return dict(valid=all(c['passed'] for c in checks), parameters=params.model_dump(), checks=checks,
                referenceTests=experiment(experiment_id)['validation'])

@app.post('/api/diagrams/analyze', response_model=DiagramResponse)
def analyze(file: UploadFile = File(...)):
    try:
        data = file.file.read(4 * 1024 * 1024 + 1)
        if len(data) > 4 * 1024 * 1024:
            raise HTTPException(413, 'Diagram must be smaller than 4 MB.')
        image_format = services.validate_image(data)
        if not os.getenv('BEDROCK_MODEL_ID'):
            raise HTTPException(503, 'Diagram recognition is not configured. Open a supported experiment from the library, or configure Bedrock on the backend.')
        return services.analyze(data, image_format)
    except HTTPException:
        raise
    except (ValueError, ValidationError) as error:
        raise HTTPException(422, 'The diagram or interpretation is invalid. Use a clear PNG/JPEG of a supported experiment.') from error
    except (BotoCoreError, ClientError) as error:
        logger.warning('Diagram provider failed: %s', type(error).__name__)
        raise HTTPException(502, 'AWS could not process this diagram. Check backend credentials, region and vision model access.') from error
    finally:
        file.file.close()

@app.post('/api/voice/explain', response_model=VoiceResponse)
def explain(request: VoiceRequest):
    params = parse(request.experiment, request.parameters)
    result = run_simulation(request.experiment, params)
    if request.experiment == 'neuron' and request.probe is not None:
        # Copy only the requested view. Never mutate a shared cached trajectory.
        result = {**result, 'series': [{**row, 'value':row['state'][request.probe], 'secondary':row['recoveryState'][request.probe]} for row in result['series']]}
    text = services.explanation(result, request.time, request.question)
    guide, guide_note = 'local', ''
    if os.getenv('BEDROCK_MODEL_ID') and os.getenv('AI_FREE_TIER_ENABLED','false').lower()!='true':
        try:
            text = services.ask_tutor(request.question, result, request.time, text)
            guide = 'bedrock'
        except (BotoCoreError, ClientError, ValueError):
            guide_note = 'Bedrock could not answer; using the curated science guide. '
    try:
        speech = services.speak(text)
        speech['guide'] = guide
        if guide_note:
            speech['note'] = guide_note + (speech.get('note') or '')
        return speech
    except httpx.HTTPError:
        return dict(text=text, provider='text-only', audio=None,
                    guide=guide, note=guide_note + 'ElevenLabs did not return audio. The calculated explanation is available below.')

# Keep legacy scientific/tutor routes intact; register the complete upload vertical slice.
from .diagram_lab.api import router as diagram_router, install_errors
from .foundation.security import FoundationIngress
app.include_router(diagram_router)
from .core_lab.api import router as core_router
app.include_router(core_router)
from .scientific_assets.api import router as scientific_asset_router
app.include_router(scientific_asset_router)
from .mechanics.api import router as mechanics_router
app.include_router(mechanics_router)
install_errors(app)
from .http_errors import install as install_http_errors
install_http_errors(app)
app.add_middleware(FoundationIngress)

# A production build can be served from the same origin as the API.
dist = Path(__file__).resolve().parents[1] / 'dist'
if dist.is_dir():
    app.mount('/', StaticFiles(directory=dist, html=True), name='frontend')
