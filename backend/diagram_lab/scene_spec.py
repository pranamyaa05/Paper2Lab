"""Bounded, topic-independent geometric data. No shaders, URLs, code or equations execute."""
import math
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator

SCENE_VERSION='scene-spec-1'
Number=Annotated[float,Field(ge=-20,le=20,allow_inf_nan=False)]
Point=tuple[Number,Number,Number]
Dimension=Annotated[float,Field(ge=.02,le=20,allow_inf_nan=False)]
Identifier=Annotated[str,Field(pattern=r'^[a-zA-Z][a-zA-Z0-9_-]{0,63}$')]


class Strict(BaseModel):
    model_config=ConfigDict(extra='forbid',allow_inf_nan=False)


class SceneMaterial(Strict):
    color:str=Field(default='#9eb9bc',pattern=r'^#[0-9a-fA-F]{6}$')
    roughness:float=Field(default=.55,ge=.05,le=1)
    metalness:float=Field(default=0,ge=0,le=1)
    opacity:float=Field(default=1,ge=.15,le=1)
    biological_texture:bool=False


class SceneComponent(Strict):
    id:Identifier
    label:str=Field(min_length=1,max_length=120)
    description:str=Field(default='',max_length=500)
    parent_id:Identifier|None=None
    geometry:Literal['group','sphere','ellipsoid','cylinder','cone','cuboid','tube','curve','extruded_profile']
    position:Point=(0,0,0)
    orientation:tuple[Annotated[float,Field(ge=-math.tau,le=math.tau)],Annotated[float,Field(ge=-math.tau,le=math.tau)],Annotated[float,Field(ge=-math.tau,le=math.tau)]]=(0,0,0)
    dimensions:tuple[Dimension,Dimension,Dimension]=(1,1,1)
    points:list[Point]=Field(default_factory=list,max_length=24)
    radius:float=Field(default=.04,ge=.01,le=.5)
    profile:list[tuple[Number,Number]]=Field(default_factory=list,max_length=24)
    material:SceneMaterial=Field(default_factory=SceneMaterial)
    inferred_depth:bool=True

    @model_validator(mode='after')
    def valid_geometry(self):
        if self.geometry in {'tube','curve'}:
            if len(self.points)<2 or any(math.dist(a,b)<.005 for a,b in zip(self.points,self.points[1:])):raise ValueError('Paths need distinct bounded points')
        elif self.points:raise ValueError('Only tubes/curves accept path points')
        if self.geometry in {'cylinder','cone'} and abs(self.dimensions[0]-self.dimensions[2])>.001:raise ValueError('Circular cylinders/cones need equal X and Z dimensions')
        if self.geometry=='sphere' and max(self.dimensions)-min(self.dimensions)>.001:raise ValueError('A sphere has equal dimensions; use ellipsoid otherwise')
        if self.geometry=='extruded_profile':
            if len(self.profile)<3:raise ValueError('A solid profile needs at least three vertices')
            area=sum(a[0]*b[1]-b[0]*a[1] for a,b in zip(self.profile,self.profile[1:]+self.profile[:1]))/2
            if abs(area)<.005:raise ValueError('Profile has no bounded area')
            if len(set(self.profile))!=len(self.profile):raise ValueError('Profile vertices must be unique; closure is implicit')
            def cross(a,b,c):return (b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0])
            edges=list(zip(self.profile,self.profile[1:]+self.profile[:1]))
            for i,(a,b) in enumerate(edges):
                for j,(c,d) in enumerate(edges):
                    if i>=j or j==i+1 or (i==0 and j==len(edges)-1):continue
                    if cross(a,b,c)*cross(a,b,d)<=0 and cross(c,d,a)*cross(c,d,b)<=0:raise ValueError('Self-intersecting profiles are not supported')
            if area<0:self.profile=list(reversed(self.profile))
        elif self.profile:raise ValueError('Only extruded solids accept a profile')
        return self


class SceneConnection(Strict):
    model_config=ConfigDict(extra='forbid',populate_by_name=True)
    from_:Identifier=Field(alias='from')
    to:Identifier
    type:Literal['connected_to','attached_to','contains','insulates','branches_to','bond_single','bond_double','hydraulic_connection','fluid_connection','electrical_connection','optical_path','mechanical_link','thermal_contact']='connected_to'
    label:str=Field(default='',max_length=120)
    path:list[Point]=Field(default_factory=list,max_length=24)
    radius:float=Field(default=.025,ge=.01,le=.2)
    color:str=Field(default='#a4bec4',pattern=r'^#[0-9a-fA-F]{6}$')


class SceneSpec(Strict):
    version:Literal['scene-spec-1']='scene-spec-1'
    topic:str=Field(min_length=1,max_length=100)
    title:str=Field(min_length=1,max_length=150)
    components:list[SceneComponent]=Field(min_length=1,max_length=40)
    connections:list[SceneConnection]=Field(default_factory=list,max_length=40)
    scientific_principles:list[Annotated[str,Field(max_length=400)]]=Field(default_factory=list,max_length=8)
    uncertain_details:list[Annotated[str,Field(max_length=300)]]=Field(default_factory=list,max_length=12)
    units:Literal['arbitrary_display_units']='arbitrary_display_units'

    @model_validator(mode='after')
    def valid_scene(self):
        ids={c.id for c in self.components}
        if len(ids)!=len(self.components):raise ValueError('Scene component IDs must be unique')
        parents={c.id:c.parent_id for c in self.components}
        for c in self.components:
            if c.geometry=='group' and not any(child.parent_id==c.id for child in self.components):raise ValueError('Assembly groups must contain actual components')
            visited={c.id};parent=c.parent_id
            while parent is not None:
                if parent not in ids or parent in visited:raise ValueError('Invalid or cyclic scene hierarchy')
                visited.add(parent);parent=parents[parent]
                if len(visited)>8:raise ValueError('Assembly hierarchy exceeds eight levels')
        for link in self.connections:
            if link.from_ not in ids or link.to not in ids or link.from_==link.to:raise ValueError('Invalid connection endpoints')
            if link.path and (len(link.path)<2 or any(math.dist(a,b)<.005 for a,b in zip(link.path,link.path[1:]))):raise ValueError('Invalid connection path')
        if not any(c.geometry!='group' for c in self.components):raise ValueError('Scene contains no actual 3D geometry')
        if sum(c.material.biological_texture for c in self.components)>8:raise ValueError('Too many biological image materials for this viewer budget')
        return self


class CalculationState(Strict):
    mass:float=Field(default=1,ge=0,le=1e6)
    volume:float=Field(default=100,gt=0,le=1e8)
    reactant:int=Field(default=1,ge=1,le=20)
    product:int=Field(default=1,ge=1,le=20)

class ViewState(Strict):
    education_mode:Literal['beginner','advanced']|None=None
    show_anatomy_labels:bool|None=None
    focus_on_select:bool|None=None
    extrusion_depth:float|None=Field(default=None,ge=.1,le=3)
    region_assignments:dict[str,str]|None=Field(default=None,max_length=8)
    show_diagram_approximation:bool|None=None
    hidden_component_ids:list[str]=Field(default_factory=list,max_length=300)
    exploded:bool=False
    selected_component_id:str|None=None
    molecule_style:Literal['ball_stick','space_filling']|None=None
    calculations:CalculationState|None=None


def blender_plan(scene:SceneSpec):
    """Convert a validated scene to a small allowlist of operations. Topic is never a builder selector."""
    nodes=[];pending={c.id:c for c in scene.components};done=set()
    while pending:
        for id,c in list(pending.items()):
            if c.parent_id and c.parent_id not in done:continue
            nodes.append(dict(id=id,kind='group',position=list(c.position),rotation=list(c.orientation),**({'parent_id':c.parent_id} if c.parent_id else {}),label=c.label,explanation=c.description))
            if c.geometry!='group':
                material=c.material
                n=dict(id='__geometry_'+id,parent_id=id,color=material.color,roughness=material.roughness,metalness=material.metalness,opacity=material.opacity,tissue=material.biological_texture)
                x,y,z=c.dimensions
                if c.geometry in {'sphere','ellipsoid'}:n.update(kind='ellipsoid',size=[x/2,y/2,z/2])
                elif c.geometry in {'cylinder','cone'}:n.update(kind=c.geometry,a=[0,-y/2,0],b=[0,y/2,0],radius=x/2)
                elif c.geometry=='cuboid':n.update(kind='box',size=list(c.dimensions))
                elif c.geometry in {'tube','curve'}:n.update(kind='tube',points=[list(p) for p in c.points],radius=c.radius,curve_mode='linear' if c.geometry=='tube' else 'smooth')
                else:n.update(kind='extruded_profile',profile=[list(p) for p in c.profile],depth=z)
                nodes.append(n)
            done.add(id);del pending[id]
    for i,link in enumerate(sorted(scene.connections,key=lambda c:(c.from_,c.to,c.type,c.label))):
        if link.path:nodes.append(dict(id=f'__connection_{i}',kind='tube',points=[list(p) for p in link.path],radius=link.radius,color=link.color,curve_mode='linear',label=link.label or link.type.replace('_',' '),explanation=f'Interpreted connection from {link.from_} to {link.to}. Path and depth are approximate, not calculated physics.'))
    return dict(kind='mesh_scene',nodes=nodes,scientific_topic=scene.topic,scene_spec_version=SCENE_VERSION,annotation='Visualization only: approximate geometry inferred from a diagram. Display scale and hidden depth are not measured. No validated dynamics solver is attached.')
