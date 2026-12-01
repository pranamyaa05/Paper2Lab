from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator
from ..schemas import ExperimentId

Short = Annotated[str, Field(min_length=1, max_length=200)]
ObjectId = Annotated[str, Field(pattern=r'^[a-zA-Z][a-zA-Z0-9_.-]{0,63}$')]


class Contract(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False, strict=True)


class Region(Contract):
    page: int = Field(default=1, ge=1, le=20)
    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)
    width: float = Field(gt=0, le=1)
    height: float = Field(gt=0, le=1)

    @model_validator(mode='after')
    def inside_image(self):
        if self.x + self.width > 1.000001 or self.y + self.height > 1.000001:
            raise ValueError('Evidence box lies outside its image.')
        return self


class Component(Contract):
    id: ObjectId
    label: Short
    kind: Short
    inferred: bool = False
    region: Region | None = None
    uncertainty: str = Field(default='', max_length=500)

    @model_validator(mode='after')
    def observed_needs_evidence(self):
        if not self.inferred and self.region is None:
            raise ValueError('An observed component requires image-region evidence.')
        return self


class VisibleLabel(Contract):
    text: Short
    region: Region


class Relationship(Contract):
    source: ObjectId
    target: ObjectId
    relation: Short
    inferred: bool = False


class DiagramAnalysis(Contract):
    category: Literal['anatomy', 'chemistry', 'physics', 'biology', 'electrical_circuit', 'other']
    subject: Short
    topic: Short
    visible_labels: list[VisibleLabel] = Field(default_factory=list, max_length=100)
    components: list[Component] = Field(max_length=50)
    relationships: list[Relationship] = Field(default_factory=list, max_length=100)
    processes: list[Short] = Field(default_factory=list, max_length=20)
    possible_variables: list[Short] = Field(default_factory=list, max_length=20)
    candidate_experiment: ExperimentId | None
    parameters: dict = Field(default_factory=dict)
    confidence: float = Field(ge=0, le=1)
    uncertainty: str = Field(max_length=1500)
    analyzed_pages: list[int] = Field(default_factory=lambda: [1], min_length=1, max_length=1)

    @model_validator(mode='after')
    def evidence_links(self):
        ids = [c.id for c in self.components]
        if len(set(ids)) != len(ids):
            raise ValueError('Component identifiers must be unique.')
        if any(r.source not in ids or r.target not in ids for r in self.relationships):
            raise ValueError('Relationships must refer to extracted components.')
        regions = [c.region for c in self.components if c.region] + [label.region for label in self.visible_labels]
        if self.analyzed_pages != [1] or any(region.page != 1 for region in regions):
            raise ValueError('Phase 1 analyzes only the first-page preview; other pages cannot be asserted as observed.')
        return self


class AssetReference(Contract):
    id: ObjectId
    path: str = Field(pattern=r'^/models/[a-zA-Z0-9_-]+\.glb$')
    sha256: str = Field(pattern=r'^[a-f0-9]{64}$')
    bytes: int = Field(gt=0)


class SceneObject(Contract):
    id: ObjectId
    parent_id: ObjectId | None = None
    label: Short
    asset_id: ObjectId | None = None
    node: Short | None = None
    source_component_ids: list[ObjectId] = Field(default_factory=list)
    inferred: bool = True
    annotation: str = Field(max_length=500)


class SceneSpec(Contract):
    version: Literal['1.0'] = '1.0'
    renderer: Literal['paper2lab-lab-v2'] = 'paper2lab-lab-v2'
    experiment: ExperimentId
    fidelity: Literal['authored_anatomical_illustration', 'curated_procedural_apparatus']
    reconstruction: Literal[False] = False
    objects: list[SceneObject]
    assets: list[AssetReference]
    camera: tuple[float, float, float]
    materials: dict[str, str]
    animation_bindings: dict[str, str]
    interactions: list[str]
    annotations: list[str]

    @model_validator(mode='after')
    def tree_and_assets(self):
        ids = [o.id for o in self.objects]
        if len(ids) != len(set(ids)):
            raise ValueError('Scene identifiers must be unique.')
        parents = {o.id: o.parent_id for o in self.objects}
        for obj in self.objects:
            visited = {obj.id}
            parent = obj.parent_id
            while parent:
                if parent not in parents or parent in visited:
                    raise ValueError('Scene hierarchy has a missing parent or cycle.')
                visited.add(parent)
                parent = parents[parent]
            if obj.asset_id and obj.asset_id not in {a.id for a in self.assets}:
                raise ValueError('Scene refers to an unapproved/missing asset.')
        return self


class SimulationSpec(Contract):
    version: Literal['1.0'] = '1.0'
    schema_version: int
    model_version: str
    experiment: ExperimentId
    model: str
    equations: list[str]
    parameters: dict
    parameter_schema: dict
    units: dict[str, str]
    initial_conditions: str
    controls: list[str]
    expected_outputs: list[str]
    visualization_bindings: dict[str, str]
    limitations: list[str]
    verification: dict


class TutorAction(Contract):
    """Future action contract; not executable model-generated code."""
    type: Literal['highlight', 'focus', 'suggest_parameter']
    object_id: ObjectId | None = None
    parameter: ObjectId | None = None
    value: float | bool | None = None


class TutorReply(Contract):
    language: Literal['en', 'hi', 'kn']
    explanation: str = Field(min_length=1, max_length=4000)
    actions: list[TutorAction] = Field(max_length=5)
    uncertainty: str = Field(max_length=1000)


class ExperimentPackManifest(Contract):
    """Phase 3 format foundation; not a claim that packs can be downloaded yet."""
    version: Literal['1.0'] = '1.0'
    scene: SceneSpec
    simulation: SimulationSpec
    languages: list[Literal['en', 'hi', 'kn']]
    content_hashes: dict[str, Annotated[str, Field(pattern=r'^[a-f0-9]{64}$')]]
    total_bytes: int = Field(gt=0)
