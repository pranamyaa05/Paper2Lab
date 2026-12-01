from typing import Literal
from pydantic import BaseModel,ConfigDict,Field,model_validator

class Strict(BaseModel):
    model_config=ConfigDict(extra='forbid',allow_inf_nan=False)

class License(Strict):
    identifier:str
    url:str=''
    attribution:str
    redistribution:bool=False
    derivatives:bool=False

class AssetComponent(Strict):
    id:str
    mesh_id:str
    label:str
    explanation:str
    source_names:list[str]=Field(default_factory=list,max_length=4)

class BiologicalContext(Strict):
    organ:str=Field(default='',max_length=100)
    species:str=Field(default='',max_length=100)
    region:str=Field(default='',max_length=100)
    laterality:Literal['','left','right','bilateral']=''
    sex:Literal['','male','female']=''
    condition:str=Field(default='',max_length=100)
    evidence:str=Field(default='',max_length=1500)

class EducationalGroup(Strict):
    id:str=Field(pattern=r'^edu_[a-z0-9_]+$')
    label:str
    members:list[str]=Field(min_length=1,max_length=300)
    modes:list[Literal['beginner','advanced']]
    explanation:str
    mapping_basis:str
    reference_url:str

class ScientificAsset(Strict):
    id:str=Field(pattern=r'^[a-zA-Z0-9_-]{1,100}$')
    topic:str
    subject:Literal['physics','chemistry','biology']
    title:str
    source:str
    source_url:str
    license:License
    asset_url:str|None=None
    format:Literal['glb','molecular_json','procedural','external_reference']
    components:list[AssetComponent]=Field(default_factory=list,max_length=300)
    geometry_validation:str
    review_status:str
    compatible_solvers:list[str]=Field(default_factory=list)
    offline_available:bool=False
    version:str
    sha256:str|None=Field(default=None,pattern=r'^[a-f0-9]{64}$')
    assumptions:list[str]=Field(default_factory=list)
    process_steps:list[dict]=Field(default_factory=list)
    molecular_data:dict|None=None
    biology:BiologicalContext|None=None
    visualization_kind:Literal['verified_anatomy','simplified_procedural']|None=None
    educational_groups:list[EducationalGroup]=Field(default_factory=list,max_length=20)

    @model_validator(mode='after')
    def permissions(self):
        if self.offline_available and not self.license.redistribution:raise ValueError('Offline packs require redistribution permission')
        if self.asset_url and not self.asset_url.startswith(('/models/','/api/diagram-lab/assets/','/api/scientific-assets/data/','/api/scientific-assets/blobs/')):raise ValueError('Use a validated local asset proxy, not arbitrary remote mesh URLs')
        ids=[c.id for c in self.components]
        if len(ids)!=len(set(ids)):raise ValueError('Duplicate scientific component IDs')
        return self

class ExperimentSpec(Strict):
    version:Literal['experiment-spec-1']='experiment-spec-1'
    asset_id:str
    scientific_topic:str
    subject:Literal['physics','chemistry','biology']
    component_to_mesh:dict[str,str]
    solver_id:str|None=None
    solver_version:str|None=None
    initial_state:dict=Field(default_factory=dict)
    parameters:dict=Field(default_factory=dict)
    valid_ranges:dict=Field(default_factory=dict)
    units:dict=Field(default_factory=dict)
    interactions:list[str]
    explanations:list[str]
    assumptions:list[str]
    attribution:License
    source_url:str
    asset_version:str
    offline_available:bool
