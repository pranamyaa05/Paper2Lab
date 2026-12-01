import hashlib
import json
from collections import Counter
from pathlib import Path
from ..schemas import PARAMETERS
from ..registry import experiment
from ..version import MODEL_VERSION
from ..foundation.errors import PipelineError
from .contracts import DiagramSpec, normalize
from ..core_lab.catalog import catalog, plan as core_plan
from ..core_lab.models import SCHEMAS as CORE_SCHEMAS, CORE_MODEL_VERSION

ROOT=Path(__file__).resolve().parents[2]
REGISTRY_VERSION='diagram-registry-2'
MODELS=[
    dict(model_id='simple_pendulum_v1',topic='simple_pendulum',aliases=['pendulum','oscillation','simple pendulum','nonlinear pendulum'],description='Ideal single bob, massless suspension and fixed pivot',asset_path=None,template='pendulum',components={'pivot':'PendulumPivot','string':'PendulumString','bob':'PendulumBob'},interactions=['rotate','zoom','select','drag_bob','change_length','change_gravity','pause','reset'],solver_id='pendulum',constraints=['single fixed pivot','one string','one bob','no spring or double pendulum'],validation='deterministic solver with scientific reference tests; idealized apparatus',source='Paper2Lab authored procedural apparatus',version='1'),
    dict(model_id='strong_acid_titration_v1',topic='strong_acid_titration',aliases=['phenolphthalein titration','acid base titration','hcl naoh titration'],description='Dilute HCl and NaOH with phenolphthalein',asset_path=None,template='indicator',components={'beaker':'BeakerGlass','acid':'HClReagent','base':'NaOHReagent','indicator':'PhenolphthaleinIndicatorBottle','pipette':'Pipette'},interactions=['rotate','zoom','select','drag_pipette','dose','change_concentration','replay','reset'],solver_id='indicator',constraints=['HCl','NaOH','phenolphthalein','fully dissociated dilute reagents'],validation='charge balance and volume invariants; illustrative indicator intensity',source='Paper2Lab authored procedural laboratory',version='1'),
    dict(model_id='fhn_neuron_v2',topic='neuron',aliases=['neuron','nerve cell','multipolar neuron','myelinated neuron'],description='Curated multipolar neuron with a curved axon and named anatomy',asset_path='/models/neuron.glb',template='neuron',components={'soma':'CellMembrane','dendrite':'CellMembrane','axon':'AxonMembrane','myelin':'Myelin_0','node':'NodeOfRanvier_0','terminal':'TerminalBouton_0','nucleus':'Nucleus'},interactions=['rotate','zoom','select','focus','probe','change_stimulus','cutaway','pause','reset'],solver_id='neuron',constraints=['one neuron','dimensionless FHN cable','myelin coupling proxy','not detailed ion-channel or synaptic chemistry'],validation='FHN solver reference tests; authored anatomy is illustrative and not a reconstruction',source='Original Paper2Lab Blender 5.3 asset; no runtime Blender requirement',version='2'),
]
for item in catalog():
    MODELS.append(dict(model_id=item['id']+'_v1',topic=item['id'],aliases={'dc_motor':['dc motor','electric motor','direct current motor'],'animal_cell':['animal cell','eukaryotic animal cell'],'plant_cell':['plant cell'],'electrical_circuit':['electric circuit','dc circuit','resistor circuit','series circuit','parallel circuit']}[item['id']],
        description=item['title'],asset_path=item['asset_url'],template=item['id'],family='core',components={c['role']:next(c2['id'] for c2 in item['components'] if c2['role']==c['role']) for c in item['components']},
        interactions=['rotate','zoom','select','hover','focus','reset']+(['change_parameters','start_stop'] if item['solver_id'] else ['hide_show','explode','compare_cells']),solver_id=item['solver_id'],constraints=item['assumptions'],validation=item['validation_status'],source='Original Paper2Lab Blender teaching builder / explicit Three.js fallback',version='1:'+CORE_MODEL_VERSION))


def canonical_topic(topic):
    key=normalize(topic)
    for model in MODELS:
        if key in {model['topic'],*(normalize(a) for a in model['aliases'])}:
            return model['topic']
    return {'h2o':'water_molecule','water':'water_molecule','carbon_dioxide':'carbon_dioxide_molecule','co2':'carbon_dioxide_molecule'}.get(key,key)


def role_edges(spec):
    by_id={c.id:c.role for c in spec.components}
    return {tuple(sorted((by_id[r.from_],by_id[r.to]))) for r in spec.relationships}


def compatible(spec:DiagramSpec, model):
    roles=Counter(c.role for c in spec.components)
    adjacency={c.id:set() for c in spec.components}
    for edge in spec.relationships:
        adjacency[edge.from_].add(edge.to);adjacency[edge.to].add(edge.from_)
    reached=set();pending=[spec.components[0].id]
    while pending:
        current=pending.pop()
        if current not in reached:reached.add(current);pending.extend(adjacency[current]-reached)
    if len(reached)!=len(spec.components):return False
    if model.get('family')=='core':return core_compatible(spec,model,roles)
    if any(c.inferred for c in spec.components if c.role in {'pivot','string','bob','acid','base','indicator','soma','axon'}):
        return False
    if model['solver_id']=='pendulum':
        return roles==Counter(pivot=1,string=1,bob=1) and role_edges(spec)=={('pivot','string'),('bob','string')}
    if model['solver_id']=='indicator':
        required={'beaker','acid','base','indicator'}
        labels={c.role:normalize(c.label) for c in spec.components}
        return required<=set(roles) and not(set(roles)-required-{'pipette'}) and all(roles[r]==1 for r in required) and labels.get('acid') in {'hcl','hydrochloric_acid'} and labels.get('base') in {'naoh','sodium_hydroxide'} and labels.get('indicator')=='phenolphthalein'
    allowed={('axon','soma'),('dendrite','soma'),('dendrite','dendrite'),('axon','myelin'),('axon','node'),('axon','terminal'),('nucleus','soma')}
    return roles['soma']==1 and roles['axon']==1 and not(set(roles)-set(model['components'])) and ('axon','soma') in role_edges(spec) and role_edges(spec)<=allowed


def core_compatible(spec,model,roles):
    id=model['template']
    if set(roles)-set(model['components']):return False
    if id=='dc_motor':
        expected={('rotor','shaft'),('commutator','rotor'),('brush','commutator'),('rotor','stator')}
        return all(roles[r]==1 for r in ['rotor','shaft','commutator']) and 1<=roles['stator']<=2 and 1<=roles['brush']<=2 and role_edges(spec)==expected and not any(c.inferred for c in spec.components)
    if id in {'animal_cell','plant_cell'}:
        critical={'membrane','cytoplasm','nucleus'}|({'cell_wall','vacuole','chloroplast'} if id=='plant_cell' else set())
        return critical<=set(roles) and all(roles[r]==1 for r in ['membrane','cytoplasm','nucleus']) and not any(c.inferred for c in spec.components if c.role in critical) and all(r.type in {'contains','connected_to','attached_to'} for r in spec.relationships)
    if not (roles['battery']==roles['switch']==roles['ammeter']==1 and roles['resistor']==2):return False
    # Collapse degree-two wire components, then check the actual two-resistor topology.
    graph={c.id:set() for c in spec.components}
    for r in spec.relationships:graph[r.from_].add(r.to);graph[r.to].add(r.from_)
    for c in spec.components:
        if c.role=='wire':
            if len(graph[c.id])!=2:return False
            a,b=graph[c.id];graph[a].discard(c.id);graph[b].discard(c.id);graph[a].add(b);graph[b].add(a);del graph[c.id]
    by_role={role:[c.id for c in spec.components if c.role==role] for role in ['battery','switch','ammeter','resistor']}
    battery,switch,meter=(by_role[r][0] for r in ['battery','switch','ammeter']);r1,r2=by_role['resistor']
    edges={frozenset((a,b)) for a,bs in graph.items() for b in bs}
    parallel={frozenset(e) for e in [(battery,switch),(switch,meter),(meter,r1),(meter,r2),(r1,battery),(r2,battery)]}
    series={frozenset(e) for e in [(battery,switch),(switch,meter),(meter,r1),(r1,r2),(r2,battery)]}
    reverse_series={frozenset(e) for e in [(battery,switch),(switch,meter),(meter,r2),(r1,r2),(r1,battery)]}
    mode=spec.parameters.get('mode','parallel' if edges==parallel else 'series')
    if edges==parallel and mode=='parallel':spec.parameters.setdefault('mode','parallel');return True
    return mode=='series' and edges in (series,reverse_series)


def model_parameters(model,parameters):
    schema=CORE_SCHEMAS[model['template']] if model.get('family')=='core' else PARAMETERS[model['solver_id']]
    values=schema.model_validate(parameters).model_dump()
    if model.get('family')=='core' and model['solver_id'] is None:
        from ..core_lab.models import run
        run(model['template'],values)
    return values


def match_model(spec:DiagramSpec):
    topic=canonical_topic(spec.topic)
    candidates=[m for m in MODELS if m['topic']==topic]
    for model in candidates:
        if compatible(spec,model):
            if spec.suggested_experiment not in (None,model['template']):
                raise PipelineError('INCOMPATIBLE_MODEL','The suggested solver conflicts with the observed topic and topology.')
            model_parameters(model,spec.parameters)
            return model
    if candidates or spec.suggested_experiment:
        raise PipelineError('INCOMPATIBLE_MODEL','The diagram topology or chemistry is incompatible with the available scientific model. No model was silently substituted.')
    return None


def cache_key(spec, model_version, settings=None):
    # Canonical graph uses semantic roles/elements rather than provider-specific IDs.
    components={c.id:(c.role,c.element or '',normalize(c.label)) for c in spec.components}
    graph=sorted((components[r.from_],components[r.to],r.type) if components[r.from_]<=components[r.to] else (components[r.to],components[r.from_],r.type) for r in spec.relationships)
    scene=spec.scene_spec.model_dump(by_alias=True) if spec.scene_spec else None
    if scene:
        scene['components']=sorted(scene['components'],key=lambda c:c['id'])
        scene['connections']=sorted(scene['connections'],key=lambda c:(c['from'],c['to'],c['type']))
    data=dict(topic=canonical_topic(spec.topic),components=sorted(components.values()),binding_ids=sorted((c.id,c.role) for c in spec.components),topology=graph,scene_spec=scene,parameters=spec.parameters,asset_version=model_version,solver_version=MODEL_VERSION,settings=settings or {},registry=REGISTRY_VERSION)
    return hashlib.sha256(json.dumps(data,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()


def simulation_spec(model,parameters):
    if model.get('family')=='core':
        if not model['solver_id']:return None
        metadata=core_plan(model['template'])
        return dict(solver_id=model['solver_id'],model_version=CORE_MODEL_VERSION,parameters=parameters,parameter_schema=CORE_SCHEMAS[model['template']].model_json_schema(),units={'voltage':'V','current':'A','omega':'rad/s','resistance':'Ω','magneticField':'T','load':'N m'},equations=metadata['equations'],limitations=metadata['assumptions'])
    metadata=experiment(model['solver_id'])
    return dict(solver_id=model['solver_id'],model_version=MODEL_VERSION,parameters=parameters,parameter_schema=metadata['parameters'],units=metadata['units'],equations=metadata['equations'],limitations=metadata['limitations'])
