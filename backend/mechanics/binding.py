from collections import Counter
from .models import SCHEMAS,VERSION,run
from .catalog import scene
from ..foundation.errors import PipelineError

def bind(spec,registry):
    id={'spring_mass_system':'spring_mass','mass_spring':'spring_mass','spring_mass_oscillator':'spring_mass','atwood_machine':'atwood_pulley','simple_pulley':'atwood_pulley'}.get(spec.topic,spec.topic)
    if id not in SCHEMAS:return None
    def kind(c):
        role=c.role if c.role!='other' else c.type.lower().replace(' ','_')
        return {'bob':'mass','pivot':'support','fixed_support':'support'}.get(role,role)
    kinds={c.id:kind(c) for c in spec.components};counts=Counter(kinds.values());allowed={'spring','mass','support'} if id=='spring_mass' else {'pulley','mass','support'}
    primary='spring' if id=='spring_mass' else 'pulley';masses=[c.id for c in spec.components if kinds[c.id]=='mass'];primary_id=next((c.id for c in spec.components if kinds[c.id]==primary),None);supports=[c.id for c in spec.components if kinds[c.id]=='support']
    expected={frozenset((primary_id,c)) for c in [*masses,*supports]}
    observed={frozenset((r.from_,r.to)) for r in spec.relationships}
    if set(counts)-allowed or counts[primary]!=1 or len(masses)!=(1 if id=='spring_mass' else 2) or len(supports)>1 or observed!=expected or any(r.type not in {'connected_to','attached_to','mechanical_link'} for r in spec.relationships):raise PipelineError('INCOMPATIBLE_MODEL','The observed mechanics does not match the ideal supported spring or two-mass Atwood topology. No equation was attached.')
    parameters=SCHEMAS[id].model_validate(spec.parameters).model_dump();asset=registry.get(id+'-v1')
    if not asset:raise PipelineError('ASSET_MISSING','Build the authored mechanics assets before opening this experiment.')
    result=run(id,parameters);plan=scene(id);mapping={primary_id:primary}
    if id=='spring_mass':mapping[masses[0]]='mass';mapping.update({s:'support' for s in supports})
    else:
        masses=sorted(masses)
        for i,mass in enumerate(masses):mapping[mass]='mass'+str(i+1)
        if spec.parameters and any(c.lower().replace('_','') not in {'mass1','mass2','m1','m2'} for c in masses):raise PipelineError('AMBIGUOUS_MASS_BINDING','Label the two masses m1/m2 before binding printed numerical parameters to an Atwood solver.')
        mapping.update({s:'pulley' for s in supports})
    return dict(id=id,asset=asset,parameters=parameters,result=result,mapping=mapping,simulation=dict(solver_id=id,model_version=VERSION,parameters=parameters,parameter_schema=plan['parameter_schema'],units=plan['units'],equations=plan['equations'],limitations=plan['assumptions'],initial_state=result['series'][0],verification=result['verification']))
