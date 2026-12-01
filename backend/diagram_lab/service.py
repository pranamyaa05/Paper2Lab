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
from ..scientific_assets.registry import ScientificAssetRegistry
from ..scientific_assets.binding import retrieval,asset_render,experiment_spec,semantic_bindings
from ..mechanics.binding import bind as bind_mechanics
from ..scientific_assets.providers import DiscoveryRequired

ANALYSIS_VERSION='diagram-spec-3'


class Pipeline:
    def __init__(self,root:Path,provider=None,provider_name=None,blender=None):
        self.store=Store(root);self.provider=provider;self.provider_name=provider_name
        self.assets=ScientificAssetRegistry(root)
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
            unreviewed_schematics_enabled=os.getenv('ALLOW_UNREVIEWED_SCHEMATICS','false').lower()=='true',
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
                selected_asset_id=job['payload'].get('recognition_context',{}).get('asset_id')
                forced_view=job['payload'].get('recognition_context',{}).get('visualization_mode')
                if (selected_asset_id or forced_view) and job['payload'].get('analysis'):
                    spec=DiagramSpec.model_validate(job['payload']['analysis']);source=job['payload'].get('analysis_source','Saved diagram analysis');analysis_hit=True
                else:spec,source,analysis_hit=self.analyze(job)
                chosen_species=job['payload'].get('recognition_context',{}).get('species')
                if chosen_species:
                    from ..scientific_assets.contracts import BiologicalContext
                    spec.biology=(spec.biology or BiologicalContext()).model_copy(update={'species':chosen_species})
                if forced_view in {'extrusion','reference'}:
                    self.publish_image_view(id,spec,source,analysis_hit,job,None,forced_view);return
                self.store.update(id,'searching_models',35)
                incompatibility=None
                try:model=match_model(spec)
                except PipelineError as error:
                    if not spec.scene_spec or error.code!='INCOMPATIBLE_MODEL':raise
                    model=None;incompatibility='The library topology is incompatible. This is a visualization only; no library solver was attached.'
                topic=canonical_topic(spec.topic)
                mechanical=bind_mechanics(spec,self.assets) if model is None else None
                if mechanical:
                    scientific_asset=mechanical['asset'];render=asset_render(scientific_asset);render['mechanics']=mechanical['id'];render['generation_method']='library';render['annotation']=' '.join(scientific_asset.assumptions)
                    raw=(ROOT/'public'/scientific_asset.asset_url.lstrip('/')).read_bytes();validate_glb(raw);render['asset_url']=self.store.asset(raw)
                    key=cache_key(spec,scientific_asset.version);hit=self.store.model(key) is not None;self.store.cache_model(key,render)
                    payload=self.bundle(id,spec,source,analysis_hit,hit,None,render,'library',key,mechanical['simulation'])
                    payload.update(asset=scientific_asset.model_dump(),experiment_spec=experiment_spec(scientific_asset,simulation=mechanical['simulation'],parameters=mechanical['parameters']),parameters=mechanical['parameters'],scene_spec=None,title=scientific_asset.title,limitations=scientific_asset.assumptions,component_bindings={c.id:dict(role=c.role,node=mechanical['mapping'].get(c.id)) for c in spec.components})
                    self.store.update(id,'ready',100,payload);return
                try:
                    if selected_asset_id:
                        from ..scientific_assets.anatomy import rank
                        selected=self.assets.get(selected_asset_id)
                        match=rank(spec,selected) if selected else {'compatible':False,'reason':'Imported asset is not registered'}
                        if not match['compatible']:raise PipelineError('INCOMPATIBLE_SOURCE',match['reason'])
                        retrieved=(selected,True,dict(state='matched',origin='manual_import',coverage=match['coverage'],scope=match['scope'],unavailable=match['unavailable'],discovery_called=False,explanation='User-selected licensed reference attached to this experiment. Missing diagram components remain unavailable.'))
                    elif forced_view=='template':
                        from ..scientific_assets.biology import retrieve_template
                        retrieved=retrieve_template(spec,self.assets)
                        if retrieved is None:raise PipelineError('NO_ANATOMY_TEMPLATE','No compatible constrained teaching template is available.')
                    else:retrieved=retrieval(spec,self.assets,self.store) if model is None else None
                except DiscoveryRequired as required:
                    self.publish_image_view(id,spec,source,analysis_hit,job,required.detail,'extrusion');return
                if retrieved:
                    scientific_asset,retrieval_hit=retrieved[:2]
                    discovery=retrieved[2] if len(retrieved)>2 else None
                    render=asset_render(scientific_asset)
                    if render.get('asset_url'):
                        if render['asset_url'].startswith('/api/diagram-lab/assets/'):
                            from ..scientific_assets.storage import storage
                            raw=storage(self.store.root/'assets').read(scientific_asset.sha256)
                            if raw is None:raise PipelineError('ASSET_MISSING','The indexed source model is missing from configured storage.')
                        else:raw=(ROOT/'public'/render['asset_url'].lstrip('/')).read_bytes()
                        document=validate_glb(raw)
                        actual_names={node.get('name') for node in document.get('nodes',[])}
                        if scientific_asset.subject=='biology' and any(c.mesh_id not in actual_names for c in scientific_asset.components):raise PipelineError('SOURCE_BINDING_INVALID','Registered anatomical mesh IDs are absent from the actual GLB.')
                        if any(member not in actual_names for group in scientific_asset.educational_groups for member in group.members):raise PipelineError('SOURCE_BINDING_INVALID','Educational region members are absent from the actual GLB.')
                        if scientific_asset.sha256 and hashlib.sha256(raw).hexdigest()!=scientific_asset.sha256:raise PipelineError('ASSET_INTEGRITY','The scientific asset does not match its registered checksum.')
                        render['asset_url']=self.store.asset(raw)
                    key=cache_key(spec,'scientific-retrieval-1:'+scientific_asset.version+':'+(scientific_asset.sha256 or ''))
                    model_hit=self.store.model(key) is not None
                    self.store.cache_model(key,render)
                    method='educational_template' if scientific_asset.visualization_kind=='simplified_procedural' else 'retrieved'
                    payload=self.bundle(id,spec,source,analysis_hit,model_hit,None,render,method,key,None)
                    payload.update(asset=scientific_asset.model_dump(),experiment_spec=experiment_spec(scientific_asset),component_bindings=semantic_bindings(spec,scientific_asset),scene_spec=None,parameters={},title=scientific_asset.title,limitations=scientific_asset.assumptions,needs_review=True)
                    if discovery:payload['discovery']=discovery
                    if chosen_species:payload['recognition_context']={'species':chosen_species}
                    if selected_asset_id:payload.setdefault('recognition_context',{})['asset_id']=selected_asset_id
                    if forced_view:payload.setdefault('recognition_context',{})['visualization_mode']=forced_view
                    payload['scene_specification']['validation_status']=scientific_asset.geometry_validation
                    if scientific_asset.molecular_data:payload['generation_status']='source_coordinates_validated'
                    self.store.update(id,'ready',100,payload)
                    return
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
                        # Biological anatomy must come from a licensed source, not
                        # a bounded-but-unvalidated collection of AI primitives.
                        biological=any(word in spec.subject.lower() for word in ('biolog','anatom','medicin','neuro','physiolog','botan','zoolog')) or topic in {'neuron','animal_cell','plant_cell'} or any(word in topic for word in ('heart','kidney','urinary','brain','lung','liver'))
                        if biological:
                            self.store.update(id,'unsupported',100,error={'code':'ANATOMICAL_ASSET_REQUIRED','message':'No compatible licensed anatomical asset is available. Explore NIH 3D at https://3d.nih.gov/discover; no crude anatomical reconstruction was substituted.'})
                            return
                        if render is None and spec.scene_spec and os.getenv('ALLOW_UNREVIEWED_SCHEMATICS','false').lower()=='true':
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
                    simulation['initial_state']=result['series'][0] if result['series'] else result['summary']
                payload=self.bundle(id,spec,source,analysis_hit,model_hit,model,render,method,key,simulation)
                payload['parameters']=parameters
                registered=self.assets.get(model['model_id']) if model else None
                if registered:
                    payload['asset']=registered.model_dump()
                    payload['experiment_spec']=experiment_spec(registered,model=model,simulation=simulation,parameters=parameters)
                self.store.update(id,'ready',100,payload)
            except Exception as error:self.fail(id,error)

    def publish_image_view(self,id,spec,source,analysis_hit,job,discovery=None,mode='extrusion'):
        from ..scientific_assets.segmentation import segment,VERSION
        result=segment(Path(job['original']).read_bytes(),spec) if mode=='extrusion' else {'status':'reference_only','regions':[],'limitation':'Original 2D image only; no depth or segmentation claimed.'}
        raised=result['status']=='contours_validated'
        annotation='2.5D image extrusion from validated visible contours. Depth is illustrative; back/side faces are artificial and contain no hidden anatomy.' if raised else 'Original 2D reference. Reliable segmentation was unavailable; no 2.5D extrusion or 3D reconstruction is claimed.'
        render=dict(kind='image_extrusion' if raised else 'diagram_reference',nodes=[],annotation=annotation,image_extrusion=result)
        payload=self.bundle(id,spec,source,analysis_hit,False,None,render,'image_extrusion' if raised else 'reference_2d',cache_key(spec,VERSION+mode),None)
        payload.update(scene_spec=None,title=spec.topic.replace('_',' ').title()+(' - image extrusion' if raised else ' - original 2D reference'),parameters={},limitations=[annotation,result['limitation']],generation_status='visible_contours_validated' if raised else 'reference_only',component_bindings={c.id:dict(role=c.role,node=next((r['id'] for r in result['regions'] if r.get('component_id')==c.id),None)) for c in spec.components})
        if discovery:payload['discovery']=discovery
        payload['recognition_context']={**job['payload'].get('recognition_context',{}),'visualization_mode':mode}
        self.store.update(id,'discovery_required' if discovery else 'ready',100,payload)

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
