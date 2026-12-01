import hashlib
import json
import os
import threading
import time
from pathlib import Path
from uuid import uuid4
import httpx
from botocore.exceptions import BotoCoreError, ClientError
from pydantic import ValidationError
from ..foundation.errors import PipelineError
from ..schemas import PARAMETERS
from ..simulation_service import run_simulation
from ..validation import validate_result
from .contracts import DiagramSpec
from .generation import molecule, validate_glb
from .providers import configured_provider, preview_for_provider
from .registry import ROOT, MODELS, REGISTRY_VERSION, cache_key, canonical_topic, match_model, simulation_spec, model_parameters
from .blender_worker import BlenderWorker, find_blender, BUILDER_VERSION
from ..core_lab.catalog import plan as core_plan
from ..core_lab.models import run as core_run, verification as core_verification
from .store import Store
from .scene_spec import blender_plan,SCENE_VERSION
from .free_tier import FREE_MODEL,policy_status,require_free_project,QuotaExceeded

ANALYSIS_VERSION='diagram-spec-3'


class Pipeline:
    def __init__(self,root:Path,provider=None,provider_name=None,blender=None):
        self.store=Store(root);self.provider=provider;self.provider_name=provider_name
        self.blender=blender or BlenderWorker(root);self.lock=threading.RLock()
        # Only exact, reviewed fixture hashes bypass an AI call. No heuristic fake recognition.
        catalog=ROOT/'public/diagrams/samples.json'
        if catalog.is_file():
            for sample in json.loads(catalog.read_text(encoding='utf-8')):
                image=ROOT/'public'/sample['image'].lstrip('/')
                if image.is_file() and hashlib.sha256(image.read_bytes()).hexdigest()==sample['sha256']:
                    spec=DiagramSpec.model_validate(sample['spec'])
                    self.store.cache_analysis(sample['sha256'],ANALYSIS_VERSION,spec.model_dump(by_alias=True),'Reviewed sample diagram (no AI call)')

    def configuration(self):
        name,_=configured_provider()
        policy_code,reason=policy_status()
        return dict(understanding_provider=name,understanding_configured=bool(name),paid_analysis_enabled=os.getenv('AI_ALLOW_PAID_REQUESTS','false').lower()=='true',
            generation_provider='Local Blender',generation_configured=bool(find_blender()),paid_generation_enabled=False,blender_available=bool(find_blender()),
            understanding_reason=reason,free_analysis_enabled=policy_code is None,recognition_policy=policy_code or 'FREE_PROJECT_ENABLED',gemini_model=os.getenv('GEMINI_MODEL',FREE_MODEL),billing_mode='free_project_only',quota_retry_after_seconds=max(0,int(self.store.provider_state('gemini_cooldown',0)-time.time())),
            registry_version=REGISTRY_VERSION,embeddings_available=False,models=MODELS+self.store.generated_models(),
            samples=json.loads((ROOT/'public/diagrams/samples.json').read_text(encoding='utf-8')) if (ROOT/'public/diagrams/samples.json').is_file() else [])

    def analyze(self,job):
        cached=self.store.analysis(job['image_hash'],ANALYSIS_VERSION) or self.store.exact_analysis(job['image_hash'],ANALYSIS_VERSION)
        if cached:
            try:return DiagramSpec.model_validate(cached[0]),cached[1],True
            except ValidationError:pass
        if self.provider is not None:
            provider,name=self.provider,self.provider_name or 'Injected test provider'
        else:
            name,create=configured_provider()
            if create is None:raise PipelineError('UNDERSTANDING_NOT_CONFIGURED','No Gemini or Bedrock image-understanding provider is configured. Use a reviewed sample, or configure an accessible provider locally.',status=503)
            require_free_project()
            cooldown=self.store.provider_state('gemini_cooldown',0)
            if cooldown>time.time():raise QuotaExceeded(int(cooldown-time.time()))
            next_request=self.store.provider_state('gemini_next_request_at',0)
            if next_request>time.time():raise PipelineError('LOCAL_RECOGNITION_THROTTLE','This app spaces uncached recognition requests. Retry in a few seconds; cached models remain available.',True,429)
            interval=max(1,min(60,float(os.getenv('AI_RECOGNITION_MIN_INTERVAL_SECONDS','2'))))
            self.store.set_provider_state('gemini_next_request_at',time.time()+interval)
            provider=create()
            self.store.update(job['id'],'analyzing_gemini',15)
        preview,mime=preview_for_provider(Path(job['original']).read_bytes())
        try:
            spec=DiagramSpec.model_validate(provider.analyze(preview,mime).model_dump(by_alias=True))
        except QuotaExceeded as error:
            # This is a local cooldown, not a guessed provider quota. No automatic retry.
            self.store.set_provider_state('gemini_cooldown',time.time()+(error.retry_after_seconds or 60))
            self.store.recognition_event(job,dict(provider=name,model=os.getenv('GEMINI_MODEL',FREE_MODEL),status='quota_exhausted',retry_after_seconds=error.retry_after_seconds))
            raise
        except Exception as error:
            self.store.recognition_event(job,dict(provider=name,status='failed',error_type=type(error).__name__,**getattr(provider,'evidence',{})))
            raw=getattr(provider,'raw_response',None)
            if raw:
                private=self.store.root/'debug';private.mkdir(exist_ok=True)
                (private/f'{job["id"]}.json').write_text(raw[:120000],encoding='utf-8')
            raise
        self.store.recognition_event(job,dict(provider=name,status='succeeded',image_mime=mime,preview_sha256=hashlib.sha256(preview).hexdigest(),**getattr(provider,'evidence',{})))
        self.store.cache_analysis(job['image_hash'],ANALYSIS_VERSION,spec.model_dump(by_alias=True),name)
        return spec,name,False

    def process(self,id):
        # A single application process serializes recognition to deduplicate concurrent hashes.
        # This prevents duplicate calls in the local MVP; multi-worker deployment needs DB leases.
        with self.lock:
            job=self.store.job(id)
            try:
                self.store.update(id,'analyzing',10)
                spec,source,analysis_hit=self.analyze(job)
                self.store.update(id,'searching_models',35)
                incompatibility=None
                try:model=match_model(spec)
                except PipelineError as error:
                    if not spec.scene_spec or error.code!='INCOMPATIBLE_MODEL':raise
                    model=None;incompatibility='The library topology is incompatible. This is a visualization only; no library solver was attached.'
                topic=canonical_topic(spec.topic)
                method='library' if model else 'procedural'
                fingerprint=(model['version'] if model else 'molecule-generator-3')+':'+BUILDER_VERSION
                asset=None
                if model and model['asset_path']:
                    path=ROOT/'public'/model['asset_path'].lstrip('/')
                    if path.is_file():
                        raw=path.read_bytes();validate_glb(raw)
                        fingerprint+=':'+hashlib.sha256(raw).hexdigest();asset=self.store.asset(raw)
                    elif model.get('family')!='core':raise PipelineError('ASSET_MISSING','The reviewed model asset is missing. No primitive anatomy was substituted.')
                key=cache_key(spec,fingerprint)
                render=self.store.model(key)
                model_hit=render is not None
                if render is not None:method=render.get('generation_method',method)
                if render is None:
                    if model:
                        self.store.update(id,'preparing_model',60)
                        if model.get('family')=='core':
                            metadata=core_plan(model['template'])
                            warning=None
                            if not asset:
                                self.store.update(id,'generating_blender',65)
                                try:asset=self.store.asset(self.blender.build(model['template'],metadata));method='blender'
                                except PipelineError as error:warning=error.message;method='procedural'
                            render=dict(kind='core_lab',experiment=model['template'],asset_url=asset,annotation=model['validation'],generation_method=method,warning=warning)
                        else:render=dict(kind='lab',experiment=model['solver_id'],asset_url=asset,annotation=model['validation'],generation_method='library')
                    else:
                        self.store.update(id,'generating_procedural',60)
                        render=molecule(spec,topic)
                        generic=False
                        if render is None and spec.scene_spec:
                            render=blender_plan(spec.scene_spec);generic=True
                            if 'heart' in topic:
                                render['annotation']+=' Anatomically credible heart reconstruction is unsupported by this builder. Chambers, walls, valves and vessel anatomy are simplified or may be missing; this is an exploratory schematic only.'
                        if render:
                            self.store.update(id,'generating_blender',70)
                            try:
                                asset=self.store.asset(self.blender.build('generic_scene' if generic else topic,spec.scene_spec.model_dump(by_alias=True) if generic else render))
                                render={**render,'kind':'glb','asset_url':asset,'annotation':render['annotation']+' Original local Blender geometry; not a measured image reconstruction.'};method='blender'
                            except PipelineError as error:render['warning']=error.message
                            if incompatibility:render['warning']=incompatibility
                            render['generation_method']=method
                    if render is not None:self.store.cache_model(key,render)
                if render is None:
                    self.store.update(id,'unsupported',100,error={'code':'UNSUPPORTED_DIAGRAM','message':'No compatible model or approved Blender/Three.js builder supports this diagram. No 2.5D popup or arbitrary anatomy reconstruction was substituted.'})
                    return
                parameters=model_parameters(model,spec.parameters) if model else {}
                if not model and 'heart' in topic:
                    render={**render,'warning':'Anatomically credible heart reconstruction is unsupported. This is an exploratory schematic: chambers, walls, valves and vessel anatomy are simplified or may be missing.'}
                simulation=simulation_spec(model,parameters) if model else None
                if model and model['solver_id']:
                    result=core_run(model['template'],parameters) if model.get('family')=='core' else run_simulation(model['solver_id'],PARAMETERS[model['solver_id']].model_validate(parameters))
                    checks=core_verification(result)['checks'] if model.get('family')=='core' else validate_result(result)
                    if not all(c['passed'] for c in checks):raise PipelineError('SCIENCE_FAILED','The approved scientific engine failed its invariants. No decorative result was substituted.')
                    simulation['verification']={'checks':checks,'computed_summary':result['summary'],'engine':result['engine']}
                payload=self.bundle(id,spec,source,analysis_hit,model_hit,model,render,method,key,simulation)
                payload['parameters']=parameters
                self.store.update(id,'ready',100,payload)
            except Exception as error:self.fail(id,error)

    def bundle(self,id,spec,source,analysis_hit,model_hit,model,render,method,key,simulation):
        core_ids={c['id'] for c in core_plan(model['template'])['components']} if model and model.get('family')=='core' else set()
        return dict(version='1.0',id=id,job_id=id,topic=canonical_topic(spec.topic),title=model['description'] if model else spec.topic.replace('_',' ').title()+' — exploratory schematic',
            analysis_version=ANALYSIS_VERSION,scene_spec=spec.scene_spec.model_dump(by_alias=True) if spec.scene_spec else None,recognition_evidence=self.store.recognition_events(id),generation_status='asset_validated' if render.get('asset_url') else 'procedural_only',
            diagram_ref=f'/api/diagram-lab/jobs/{id}/original',diagram_hash=self.store.job(id)['image_hash'],analysis=spec.model_dump(by_alias=True),analysis_source=source,
            analysis_cache_hit=analysis_hit,model_cache_hit=model_hit,model=model,render=render,generation_method=method,cache_key=key,
            simulation=simulation,parameters=spec.parameters,component_bindings={c.id:dict(role=c.role,node=c.id if c.id in core_ids else model['components'].get(c.role),interaction_name={'soma':'Soma','dendrite':'Dendrites','myelin':'Myelin','node':'NodeOfRanvier','terminal':'Terminal'}.get(c.role,c.role)) for c in spec.components} if model else {c.id:dict(role=c.role,node=c.id) for c in spec.components},
            scene_specification=dict(scientific_topic=canonical_topic(spec.topic),components=[c.model_dump() for c in spec.components],relationships=[r.model_dump(by_alias=True) for r in spec.relationships],geometry_requirements=list(dict.fromkeys(spec.geometry_requirements+({'neuron':['reviewed_anatomy','curved_tubes'],'animal_cell':['cutaway','curved_tubes'],'plant_cell':['cutaway','curved_tubes'],'dc_motor':['rigid_components','curved_tubes'],'electrical_circuit':['circuit_wiring','rigid_components']}.get(canonical_topic(spec.topic),['molecular_bonds'] if render and render.get('nodes') else ['rigid_components'])))),suggested_experiment=spec.suggested_experiment,supported_solver=model['solver_id'] if model else None,confidence=spec.confidence,validation_status='Registry compatibility and parameter checks passed' if model else 'Approved structural builder; no dynamics solver'),
            needs_review=source!='Reviewed sample diagram (no AI call)',limitations=(model['constraints'] if model else [render['annotation']] if render else ['Generated geometry is not scientifically validated.'])+['Confidence is model-reported, not scientific proof. Curated anatomy does not reproduce quantitative morphology from the upload.'])

    def generate_external(self,id,timeout_seconds=300):
        raise PipelineError('EXTERNAL_GENERATION_REMOVED','Paid mesh generation has been replaced by approved local Blender builders.',status=410)

    def fail(self,id,error):
        if isinstance(error,PipelineError):code,message=error.code,error.message
        elif isinstance(error,httpx.TimeoutException):code,message='PROVIDER_TIMEOUT','Provider request timed out. No automatic paid retry was made.'
        elif isinstance(error,httpx.HTTPStatusError):code,message='PROVIDER_REJECTED',f'Provider returned HTTP {error.response.status_code}. Check access and account limits; provider secrets are not returned.'
        elif isinstance(error,ValidationError):
            code='INVALID_SPECIFICATION'
            reasons=['.'.join(map(str,e['loc']))+': '+e['msg'] for e in error.errors(include_input=False,include_url=False)[:3]]
            message='Gemini returned JSON, but it failed local scientific/geometry validation: '+'; '.join(reasons)
        elif isinstance(error,(ValueError,KeyError,TypeError)):code,message='INVALID_SPECIFICATION','The provider specification or asset failed validation.'
        elif isinstance(error,(BotoCoreError,ClientError)):code,message='CLOUD_UNAVAILABLE','AWS could not process the diagram. Check credentials, region and image-model access.'
        else:code,message='PROCESSING_FAILED','Processing failed. No simulated provider response or replacement scientific result was used.'
        self.store.update(id,'failed',0,error={'code':code,'message':message,'retryable':getattr(error,'retryable',False),'retry_after_seconds':getattr(error,'retry_after_seconds',None)})
