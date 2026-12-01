import re
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator
from .scene_spec import SceneSpec
from ..scientific_assets.contracts import BiologicalContext

ROLES = ('pivot','string','bob','soma','dendrite','axon','myelin','node','terminal','nucleus','beaker','acid','base','indicator','pipette','atom','rotor','stator','shaft','commutator','brush','membrane','cytoplasm','mitochondrion','er','golgi','ribosome','cell_wall','vacuole','chloroplast','battery','switch','resistor','wire','ammeter','spring','mass','pulley','support','other')


def normalize(value: str) -> str:
    return re.sub(r'[^a-z0-9]+', '_', value.casefold()).strip('_')


class Component(BaseModel):
    model_config = ConfigDict(extra='forbid')
    id: str = Field(pattern=r'^[a-zA-Z][a-zA-Z0-9_-]{0,63}$')
    type: str = Field(min_length=1, max_length=50)
    label: str = Field(default='', max_length=150)
    role: Literal[*ROLES] = 'other'
    element: Literal['H','C','O'] | None = None
    inferred: bool = False

    @model_validator(mode='after')
    def canonical_role(self):
        if not self.label:
            self.label = self.id.replace('_', ' ')
        if self.role == 'other':
            aliases = {'support':'pivot','connector':'string','mass':'bob','dendrites':'dendrite','cell_body':'soma','terminals':'terminal','phenolphthalein':'indicator','hcl':'acid','naoh':'base','cell_membrane':'membrane','mitochondria':'mitochondrion','endoplasmic_reticulum':'er','golgi_apparatus':'golgi','ribosomes':'ribosome','chloroplasts':'chloroplast','central_vacuole':'vacuole','stator_magnets':'stator','armature':'rotor','brushes':'brush'}
            for value in [self.id, self.label, self.type]:
                key=normalize(value)
                role=aliases.get(key,key)
                if role in ROLES and role!='other':
                    self.role=role
                    break
        return self


class Relationship(BaseModel):
    model_config = ConfigDict(extra='forbid', populate_by_name=True)
    from_: str = Field(alias='from', max_length=64)
    to: str = Field(max_length=64)
    type: Literal['connected_to','attached_to','contains','insulates','branches_to','bond_single','bond_double','hydraulic_connection','fluid_connection','electrical_connection','optical_path','mechanical_link','thermal_contact'] = 'connected_to'


class DiagramSpec(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    topic: str = Field(min_length=1, max_length=100)
    subject: str = Field(default='Science', max_length=100)
    components: list[Component] = Field(min_length=1, max_length=40)
    relationships: list[Relationship] = Field(max_length=80)
    suggested_experiment: Literal['pendulum','indicator','neuron','dc_motor','animal_cell','plant_cell','electrical_circuit'] | None = None
    geometry_requirements:list[Literal['reviewed_anatomy','cutaway','curved_tubes','rigid_components','molecular_bonds','circuit_wiring']]=Field(default_factory=list,max_length=6)
    parameters: dict = Field(default_factory=dict)
    confidence: float = Field(ge=0, le=1)
    uncertainty: str = Field(default='', max_length=1500)
    scene_spec:SceneSpec|None=None
    biology:BiologicalContext|None=None

    @model_validator(mode='after')
    def valid_graph(self):
        ids=[c.id for c in self.components]
        if len(ids)!=len(set(ids)):
            raise ValueError('Component IDs must be unique')
        seen=set()
        by_id={c.id:c for c in self.components}
        for r in self.relationships:
            if r.from_ not in by_id or r.to not in by_id or r.from_==r.to:
                raise ValueError('Relationship has missing endpoints or a self-loop')
            key=(tuple(sorted([r.from_,r.to])),r.type)
            if key in seen:
                raise ValueError('Duplicate relationship')
            seen.add(key)
            roles={by_id[r.from_].role,by_id[r.to].role}
            if r.type=='insulates' and roles!={'myelin','axon'}:
                raise ValueError('Insulation must connect myelin and axon')
            if r.type.startswith('bond_') and roles!={'atom'}:
                raise ValueError('Bonds must connect atoms')
        self.topic=normalize(self.topic)
        if self.scene_spec and set(ids)!={c.id for c in self.scene_spec.components}:raise ValueError('Semantic and geometric component IDs must match')
        return self
