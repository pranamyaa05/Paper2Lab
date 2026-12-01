"""Single component list on the wire, split into domain views after validation."""
from pydantic import Field,model_validator
from .contracts import Component,DiagramSpec
from .scene_spec import Strict,SceneComponent,SceneConnection,SceneSpec
from typing import Literal

class RecognizedComponent(SceneComponent):
    type:str=Field(min_length=1,max_length=50)
    role:Component.model_fields['role'].annotation='other'
    element:Literal['H','C','O']|None=None
    inferred:bool=False

    @model_validator(mode='before')
    @classmethod
    def ignore_inapplicable_radius(cls,value):
        # Dimensions exclusively size non-path primitives. The wire contract
        # requests every field; an unused radius must not become a second size.
        if isinstance(value,dict) and value.get('geometry') not in {'tube','curve'}:
            return {**value,'radius':.04}
        return value

class RecognitionOutput(Strict):
    topic:str=Field(min_length=1,max_length=100)
    subject:str=Field(default='Science',max_length=100)
    title:str=Field(min_length=1,max_length=150)
    components:list[RecognizedComponent]=Field(min_length=1,max_length=40)
    relationships:list[SceneConnection]=Field(default_factory=list,max_length=40)
    suggested_experiment:DiagramSpec.model_fields['suggested_experiment'].annotation=None
    parameters:dict=Field(default_factory=dict)
    confidence:float=Field(ge=0,le=1)
    uncertainty:str=Field(default='',max_length=1500)
    scientific_principles:list[str]=Field(default_factory=list,max_length=8)
    uncertain_details:list[str]=Field(default_factory=list,max_length=12)
    organ:str=Field(default='',max_length=100)
    species:str=Field(default='',max_length=100)
    anatomical_region:str=Field(default='',max_length=100)

    def diagram(self):
        semantic={'type','role','element','inferred'}
        scene=SceneSpec(topic=self.topic,title=self.title,components=[SceneComponent.model_validate(c.model_dump(exclude=semantic)) for c in self.components],connections=self.relationships,scientific_principles=self.scientific_principles,uncertain_details=self.uncertain_details)
        return DiagramSpec(topic=self.topic,subject=self.subject,components=[Component.model_validate(c.model_dump(include={'id','label'}|semantic)) for c in self.components],relationships=[{'from':r.from_,'to':r.to,'type':r.type} for r in self.relationships],suggested_experiment=self.suggested_experiment,parameters=self.parameters,confidence=self.confidence,uncertainty=self.uncertainty,scene_spec=scene,biology={'organ':self.organ,'species':self.species,'region':self.anatomical_region})
