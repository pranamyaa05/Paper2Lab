from .contracts import ExperimentSpec,ScientificAsset
from .pubchem import PubChemProvider,render_nodes
from ..foundation.errors import PipelineError

def retrieval(spec,registry,store):
    """Return only compatible source assets; never fit anatomy by stretching primitives."""
    topic=spec.topic.lower()
    from .anatomy import is_biology
    if is_biology(spec):
        from .biology import retrieve_biology
        return retrieve_biology(spec,registry,store)
    names={'water_molecule':'water','carbon_dioxide_molecule':'carbon dioxide','h2o':'water','co2':'carbon dioxide'}
    if topic in names:
        from ..diagram_lab.generation import molecule
        # Preserve recognition topology validation before returning database geometry.
        molecule(spec,topic)
        return PubChemProvider(registry).retrieve(names[topic])
    if spec.components and all(c.role=='atom' for c in spec.components) and topic.endswith('_molecule'):
        return PubChemProvider(registry).retrieve(topic.removesuffix('_molecule').replace('_',' '))
    return None

def asset_render(asset):
    if asset.format=='molecular_json':
        nodes=render_nodes(asset)
        return dict(kind='mesh_scene',nodes=nodes,annotation='PubChem source coordinates and atom/bond topology. Structural visualization only; no molecular dynamics or reaction simulation.',generation_method='retrieved')
    ordered=sorted(asset.components,key=lambda c:0 if c.id in {'whole_organ','heart'} else 1)
    if asset.visualization_kind=='simplified_procedural':return dict(kind='glb',asset_url=asset.asset_url,nodes=[dict(id=c.mesh_id,kind='group',label=c.label,explanation=c.explanation) for c in ordered],annotation='Simplified educational anatomy from a fixed constrained template. Not an image-specific reconstruction or a physiological simulation.',generation_method='educational_template')
    return dict(kind='glb',asset_url=asset.asset_url,nodes=[dict(id=c.mesh_id,kind='group',label=c.label,explanation=c.explanation) for c in ordered],annotation='Retrieved anatomical reference. Source geometry retained; interaction IDs may be normalized. This is not an image-specific or patient-specific reconstruction.',generation_method='retrieved')

def experiment_spec(asset,*,model=None,simulation=None,parameters=None):
    simulation=simulation or {};schema=simulation.get('parameter_schema',{})
    ranges=schema.get('properties',schema)
    return ExperimentSpec(asset_id=asset.id,scientific_topic=asset.topic,subject=asset.subject,component_to_mesh={c.id:c.mesh_id for c in asset.components},solver_id=simulation.get('solver_id'),solver_version=simulation.get('model_version'),initial_state=simulation.get('initial_state',{}),parameters=parameters or {},valid_ranges=ranges,units=simulation.get('units',{}),interactions=['rotate','zoom','pan','select','highlight','focus','hide_show','explode']+(['scientific_parameters','run_pause'] if simulation else ['guided_process'] if asset.process_steps else ['atom_bond_inspection'] if asset.molecular_data else []),explanations=[c.explanation for c in asset.components],assumptions=asset.assumptions,attribution=asset.license,source_url=asset.source_url,asset_version=asset.version,offline_available=asset.offline_available).model_dump()

def semantic_bindings(spec,asset):
    if asset.subject=='biology':
        from .anatomy import component_bindings
        return component_bindings(spec,asset)
    aliases={'left_cardiac_atrium':'left_atrium','right_cardiac_atrium':'right_atrium','left_ventricular_chamber':'left_ventricle','right_ventricular_chamber':'right_ventricle'}
    components={c.id:c.mesh_id for c in asset.components}
    result={}
    if asset.molecular_data:
        from collections import Counter,defaultdict
        source=asset.molecular_data
        expected=Counter(c.element for c in spec.components)
        actual=Counter(a['symbol'] for a in source['atoms'])
        if expected!=actual:raise PipelineError('MOLECULAR_COMPOSITION_MISMATCH','The recognized atoms do not match the retrieved PubChem compound. Review the diagram; no molecular structure was silently substituted.')
        available=defaultdict(list)
        for atom in source['atoms']:available[atom['symbol']].append(atom['id'])
        for c in spec.components:result[c.id]=dict(role=c.role,node=available[c.element].pop(0),binding_status='mapped_by_element')
        observed={frozenset((result[r.from_]['node'],result[r.to]['node'])):{'bond_single':1,'bond_double':2}.get(r.type) for r in spec.relationships}
        bonds={frozenset((b['from_'],b['to'])):b['order'] for b in source['bonds']}
        if observed!=bonds:raise PipelineError('MOLECULAR_TOPOLOGY_MISMATCH','The diagram bonding does not match the retrieved PubChem structure.')
        return result
    for c in spec.components:
        key=c.id.lower();label=c.label.lower().replace(' ','_')
        key=aliases.get(key,key)
        result[c.id]=dict(role=c.role,node=components.get(key) or components.get(label),binding_status='mapped' if key in components or label in components else 'not_in_source_asset')
    return result
