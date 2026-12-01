import hashlib
from .config import ROOT
from .contracts import AssetReference, DiagramAnalysis, SceneObject, SceneSpec, SimulationSpec
from .errors import PipelineError
from ..registry import experiment
from ..schemas import PARAMETERS
from ..simulation_service import run_simulation
from ..validation import validate_result
from ..version import SCHEMA_VERSION, MODEL_VERSION

ALLOWED_CATEGORIES = {'pendulum': {'physics'}, 'indicator': {'chemistry'}, 'neuron': {'biology', 'anatomy'}}


def select_model(analysis: DiagramAnalysis):
    id = analysis.candidate_experiment
    if id is None or analysis.confidence < .75 or not any(not c.inferred for c in analysis.components):
        raise PipelineError('UNSUPPORTED_DIAGRAM', 'The diagram lacks a sufficiently supported approved experiment interpretation.')
    if analysis.category not in ALLOWED_CATEGORIES[id]:
        raise PipelineError('UNSUPPORTED_DIAGRAM', 'The category and requested scientific model do not agree.')
    parameters = PARAMETERS[id].model_validate(analysis.parameters)
    # These are approved equations, never equations/code emitted by the model.
    result = run_simulation(id, parameters)
    checks = validate_result(result)
    if not all(check['passed'] for check in checks):
        raise PipelineError('SCIENTIFIC_VERIFICATION_FAILED', 'The selected numerical run failed its runtime invariants.')
    return parameters, result, checks


def plan_scene(analysis: DiagramAnalysis) -> SceneSpec:
    id = analysis.candidate_experiment
    if id not in PARAMETERS:
        raise PipelineError('UNSUPPORTED_DIAGRAM', 'No approved scene exists for this interpretation.')
    assets = []
    if id == 'neuron':
        path = ROOT / 'public/models/neuron.glb'
        if not path.is_file():
            raise PipelineError('ASSET_UNAVAILABLE', 'The approved neuron asset is missing; no replacement anatomy is fabricated.')
        data = path.read_bytes()
        assets = [AssetReference(id='neuron', path='/models/neuron.glb', sha256=hashlib.sha256(data).hexdigest(), bytes=len(data))]
        parts = {'soma':'CellMembrane', 'dendrites':'CellMembrane', 'axon':'AxonMembrane', 'myelin':'Myelin_0', 'terminal':'TerminalBouton_0', 'nucleus':'Nucleus'}
    else:
        parts = {'bob':'PendulumBob', 'pivot':'PendulumApparatus'} if id == 'pendulum' else {'beaker':'BeakerGlass', 'pipette':'Pipette', 'indicator':'PhenolphthaleinIndicatorBottle'}
    objects = [SceneObject(id=f'{id}.root', label=experiment(id)['title'], asset_id='neuron' if assets else None,
        annotation='Approved curated scene, not a reconstruction of the uploaded diagram.')]
    for kind, node in parts.items():
        sources = [c.id for c in analysis.components if c.kind.lower() == kind and not c.inferred]
        objects.append(SceneObject(id=f'{id}.{kind}', parent_id=f'{id}.root', label=kind, node=node,
            source_component_ids=sources, inferred=not bool(sources), annotation='Linked to observed diagram evidence.' if sources else 'Curated teaching component; not asserted as visible in the upload.'))
    return SceneSpec(experiment=id, fidelity='authored_anatomical_illustration' if assets else 'curated_procedural_apparatus',
        objects=objects, assets=assets, camera=(-.6, 1.4, 8.) if assets else (3., 2., 7.),
        materials={'source':'approved asset PBR maps' if assets else 'approved lab material presets'},
        animation_bindings={'state':'24 FHN values, interpolated in time and along normalized axon arc length'} if id == 'neuron' else {'state':'approved model snapshots'},
        interactions=['select', 'focus', 'probe' if id == 'neuron' else 'apparatus controls', 'timeline'],
        annotations=['Region coordinates refer to the normalized first-page preview.',
            'The interpretation is model-reported evidence, not independently verified pixel segmentation.',
            'Inferred curated components are explicitly labeled; the scene is not arbitrary 3D reconstruction.'])


def plan_simulation(analysis, parameters, result, checks) -> SimulationSpec:
    metadata = experiment(analysis.candidate_experiment)
    return SimulationSpec(schema_version=SCHEMA_VERSION, model_version=MODEL_VERSION, experiment=analysis.candidate_experiment,
        model=metadata['model'], equations=metadata['equations'], parameters=parameters.model_dump(),
        parameter_schema=metadata['parameters'], units=metadata['units'], initial_conditions=metadata['initialConditions'],
        controls=list(metadata['parameters']['properties']), expected_outputs=list(result['summary']),
        visualization_bindings=metadata['visualization'], limitations=metadata['limitations'],
        verification={'valid':True, 'checks':checks, 'computed_summary':result['summary'], 'engine':result['engine'],
            'scope':'Runtime invariants of this approved numerical run; not independent validation of image interpretation.'})
