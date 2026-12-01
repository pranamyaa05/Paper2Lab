"""Original, bounded teaching geometry. This is an allowlist, not generated Python."""
import copy
import math
import json
from pathlib import Path
from .models import SCHEMAS, CORE_MODEL_VERSION

ROOT=Path(__file__).resolve().parents[2]
GEOMETRY_VERSION='core-geometry-4'
IDS=('dc_motor','animal_cell','plant_cell','electrical_circuit')


def plan(id):
    if id not in IDS:raise ValueError('Unsupported core experiment')
    nodes=[];components=[]
    def part(id,label,role,description):
        components.append(dict(id=id,label=label,role=role,description=description))
        nodes.append(dict(id=id,kind='group',label=label))
        return id
    def node(id,kind,parent=None,**values):
        nodes.append(dict(id=id,kind=kind,**({'parent_id':parent} if parent else {}),**values))
    def sphere(id,parent,pos,size,color,**kwargs):node(id,'ellipsoid',parent,position=pos,size=size,color=color,**kwargs)
    def tube(id,parent,points,radius,color,**kwargs):node(id,'tube',parent,points=points,radius=radius,color=color,**kwargs)
    def box(id,parent,pos,size,color,**kwargs):node(id,'box',parent,position=pos,size=size,color=color,**kwargs)
    def rod(id,parent,a,b,radius,color,**kwargs):node(id,'cylinder',parent,a=a,b=b,radius=radius,color=color,**kwargs)
    def mitochondrion(id,pos,scale=1):
        part(id,id.replace('_',' ').title(),'mitochondrion','A double-membrane organelle; inner folds (cristae) support aerobic ATP production. Shape is a teaching approximation.')
        nodes[-1].update(position=pos,scale=[scale]*3)
        sphere(id+'_envelope',id,[0,0,0],[.46,.22,.25],'#c3866e',cutaway=True,tissue=True)
        for i in range(6):
            x=-.32+i*.12
            tube(id+f'_crista_{i}',id,[[x,-.1,.12],[x-.04,.06,.16],[x+.02,.12,.1],[x+.05,-.09,.13]],.022,'#e4b095',tissue=True)
    if id=='dc_motor':
        part('rotor','Rotor / armature','rotor','A wound armature rotates in the field. Torque is k·i; k = 0.12 B in this deliberately simplified model.')
        node('RotorMotion','group','rotor')
        box('ArmatureCore','RotorMotion',[0,0,0],[.72,1.12,.7],'#788a93',metalness=.8)
        for i in range(12):
            z=-.38+i*.069
            tube(f'CopperWinding_{i}','RotorMotion',[[-.43,-.62,z],[.43,-.62,z],[.43,.62,z],[-.43,.62,z],[-.43,-.62,z]],.027,'#bf7850',metalness=.8)
        part('shaft','Shaft','shaft','Carries the computed rotor angle to a mechanical load. The displayed angle integrates angular speed.')
        rod('ShaftMesh','shaft',[0,0,-1.35],[0,0,1.65],.11,'#bcc9cb',metalness=.9)
        box('ShaftMarker','RotorMotion',[0,.15,1.5],[.04,.2,.1],'#d8b773',metalness=.6)
        part('stator','Stator magnets','stator','A pair of opposite magnetic poles supplies the prescribed field B; field saturation and armature reaction are omitted.')
        node('NorthMagnet','arc_shell','stator',inner=1.,outer=1.3,depth=1.2,start=120,end=240,color='#b95e64',roughness=.55)
        node('SouthMagnet','arc_shell','stator',inner=1.,outer=1.3,depth=1.2,start=-60,end=60,color='#597e9c',roughness=.55)
        part('commutator','Split-ring commutator','commutator','Two conducting halves reverse coil current mechanically. Ideal commutation is averaged by the numerical model.')
        node('CommutatorMotion','group','commutator')
        for i in range(2):node(f'CommutatorHalf_{i}','arc_shell','CommutatorMotion',position=[0,0,1.02],inner=.12,outer=.27,depth=.35,start=i*180+4,end=(i+1)*180-4,color='#c49362',metalness=.75)
        part('brushes','Carbon brushes','brush','Stationary carbon contacts supply current to the rotating split ring. Contact losses and sparks are not simulated.')
        for sign in [-1,1]:box(f'Brush_{sign}','brushes',[sign*.4,0,1.02],[.28,.19,.27],'#394750',roughness=.9)
        box('MotorBase',None,[0,-1.42,0],[3.5,.18,3.5],'#304955',metalness=.45)
        for z in [-.95,1.4]:
            box('BearingSupport_'+str(z),None,[0,-.75,z],[.3,1.25,.2],'#90a0a1',metalness=.75)
            node('Bearing_'+str(z),'torus',position=[0,0,z],radius=.22,thickness=.075,color='#b6a580',metalness=.8)
        title='DC motor';subject='Physics';description='Supply voltage, magnetic field and load compete through an explicit torque and back-EMF model.'
        equations=['i = (V - kω) / R', 'J dω/dt = k i - bω - τ_load; dθ/dt = ω', 'k = 0.12 B; R = 2 Ω, J = 0.01 kg m², b = 0.002 N m s']
        assumptions=['Quasi-static armature current: inductance omitted; ideal averaged commutation and constant field.', 'Non-reversing constant resisting load; static stall prevents backward motion. No heating, saturation or torque ripple.', 'Start/stop pauses the model clock; reset returns to rest. Parameter changes continue from the current state.']
        camera=[4.5,3.1,6]
    elif id in ('animal_cell','plant_cell'):
        plant=id=='plant_cell'
        if plant:
            part('cell_wall','Cell wall','cell_wall','A stiff cellulose-rich wall surrounds the membrane. The front and top are sectioned away for inspection.')
            for suffix,pos,size in [('back',[0,0,-1.38],[4,.16,2.8]),('left',[-1.95,0,0],[.15,2.8,2.8]),('right',[1.95,0,0],[.15,2.8,2.8]),('bottom',[0,-1.35,0],[4,.16,2.8])]:
                if suffix=='back':size=[4,2.8,.15]
                box('Wall_'+suffix,'cell_wall',pos,size,'#88a46b',tissue=True,opacity=.7)
        part('cell_membrane','Cell membrane','membrane','A selective lipid boundary controls exchange. This cutaway opens the cell so internal organelles can be inspected.')
        sphere('MembraneSurface','cell_membrane',[0,0,0],[1.8,1.25,1.3] if plant else [2,1.4,1.45],'#b7c596' if plant else '#d4a3a5',cutaway=True,opacity=.27,tissue=True)
        part('cytoplasm','Cytoplasm','cytoplasm','Aqueous cytosol surrounds the organelles. This illustration omits the full cytoskeletal and molecular complexity.')
        sphere('CytoplasmVolume','cytoplasm',[0,0,-.05],[1.72,1.18,1.2] if plant else [1.9,1.3,1.32],'#b1c49c' if plant else '#d5baa5',cutaway=True,opacity=.12,tissue=True)
        nucleus=[-1.1,.35,.15] if plant else [-.6,.25,.1]
        part('nucleus','Nucleus','nucleus','The nuclear envelope encloses chromatin; the dense nucleolus assembles ribosomal subunits. Relative sizes are schematic.')
        nodes[-1]['position']=nucleus
        sphere('NuclearEnvelope','nucleus',[0,0,0],[.53,.49,.5],'#8b739e',cutaway=True,tissue=True)
        sphere('Nucleolus','nucleus',[.08,.02,.05],[.2,.18,.19],'#c59db9',tissue=True)
        for i in range(5):tube(f'Chromatin_{i}','nucleus',[[-.3+i*.1,-.2,.22],[-.2+i*.09,.18,.15],[-.1+i*.07,.24,.1]],.022,'#b899bd',tissue=True)
        if plant:
            part('central_vacuole','Central vacuole','vacuole','The large central vacuole stores solutes and supports turgor. Its enclosing tonoplast is represented by this blue boundary.')
            sphere('VacuoleMembrane','central_vacuole',[.35,-.05,-.15],[.92,.96,.86],'#76b9c8',opacity=.58,tissue=True)
            for i,pos in enumerate([[-1.35,-.7,.35],[1.28,.65,.45],[1.35,-.75,.3]]):
                cid=f'chloroplast_{i+1}';part(cid,f'Chloroplast {i+1}','chloroplast','Chloroplasts convert light energy into chemical energy; stacked thylakoids (grana) are visible in this cutaway.')
                nodes[-1]['position']=pos
                sphere(cid+'_envelope',cid,[0,0,0],[.4,.21,.26],'#5c9c72',cutaway=True,tissue=True)
                for j in range(3):
                    for k in range(4):rod(f'{cid}_granum_{j}_{k}',cid,[-.22+j*.21,-.08+k*.04,0],[-.22+j*.21,-.06+k*.04,0],.075,'#b2c77a',tissue=True)
            mitochondrion('mitochondrion_1',[-.1,-1,.55],.68)
        else:
            mitochondrion('mitochondrion_1',[1.05,.5,.28])
            mitochondrion('mitochondrion_2',[.45,-.8,.3],.8)
            mitochondrion('mitochondrion_3',[-1.2,-.65,.25],.65)
            part('endoplasmic_reticulum','Endoplasmic reticulum','er','A folded membrane network near the nucleus. Rough ER bears ribosomes; smooth ER supports lipid synthesis. These folds are illustrative.')
            for j in range(5):
                x=-.35+j*.14
                tube(f'ERFold_{j}','endoplasmic_reticulum',[[x,-.35,-.2],[x+.4,-.2,-.4],[x+.45,.2,-.3],[x+.2,.65,-.25],[x-.1,.7,-.2]],.07,'#9cabc0',tissue=True)
            part('golgi','Golgi apparatus','golgi','A stack of flattened cisternae modifies and sorts proteins and lipids into transport vesicles.')
            for j in range(5):tube(f'GolgiCisterna_{j}','golgi',[[.6+j*.04,-.3+j*.13,.8],[1.05,-.4+j*.13,.65],[1.45-j*.04,-.26+j*.13,.75]],.055,'#ccad7e',tissue=True)
            part('ribosomes','Ribosomes','ribosome','Ribosomes translate messenger RNA into proteins. Their number and displayed size are exaggerated for visibility.')
            for i in range(30):
                angle=i*2.39996;r=.65+(i%4)*.25
                sphere(f'Ribosome_{i}','ribosomes',[r*math.cos(angle),.9*math.sin(angle),.25+(i%3)*.1],[.038,.038,.038],'#e5cfb0',tissue=True)
        title='Plant cell' if plant else 'Animal cell';subject='Biology';description='Inspect a sectioned eukaryotic cell, reveal individual organelles and compare plant and animal structures.'
        equations=[];assumptions=['Original educational approximation: relative sizes, counts and spacing are schematic, not quantitative microscopy.', 'Cutaway surfaces open membranes to reveal internal structures. No biochemical dynamics solver is attached.', 'Exploded view separates components for inspection; it is not a biological motion simulation.']
        camera=[4.6,3.2,6.7]
    else:
        part('battery','Battery','battery','An ideal voltage source; internal resistance, charge depletion and transient capacitance are omitted.')
        box('BatteryBody','battery',[-2,.37,0],[.65,.6,1.4],'#8d7050',metalness=.3)
        for name,z,color in [('Positive',-.75,'#d29568'),('Negative',.75,'#8caec4')]:rod('Battery'+name,'battery',[-2,.5,z],[-2,.73,z],.1,color,metalness=.8)
        part('switch','Switch','switch','Opening this upstream switch breaks both possible paths. Current is exactly zero when open.')
        for x in [-1,0]:rod('SwitchContact_'+str(x),'switch',[x,.35,-1.2],[x,.7,-1.2],.075,'#c6ab78',metalness=.8)
        node('SwitchBlade','group','switch',position=[-1,.7,-1.2])
        rod('SwitchBladeMesh','SwitchBlade',[0,0,0],[1,0,0],.055,'#c1c8bd',metalness=.8)
        part('ammeter','Ammeter','ammeter','An ideal zero-resistance ammeter measures total source current. The displayed reading comes from Ohm and Kirchhoff laws.')
        box('AmmeterCase','ammeter',[.6,.45,-1.2],[.65,.4,.65],'#adc4bf',metalness=.2)
        box('AmmeterDisplay','ammeter',[.6,.67,-1.2],[.45,.02,.3],'#203f47')
        for i,pos in [(1,[1.6,.55,-.4]),(2,[1.6,.55,1.])]:
            cid=f'resistor_{i}';part(cid,f'Resistor {i}','resistor','An ideal resistor dissipates I²R. In series the same current crosses each resistor; parallel branches share voltage.')
            nodes[-1]['position']=pos
            rod(f'ResistorBody_{i}',cid,[0,0,-.28],[0,0,.28],.14,'#c7ae87',roughness=.65)
            for j in range(4):rod(f'ResistorBand_{i}_{j}',cid,[0,0,-.2+j*.13],[0,0,-.17+j*.13],.145,['#7a4d42','#5b6970','#916746','#b39457'][j])
            rod(f'ResistorLead_{i}',cid,[0,0,-.5],[0,0,.5],.03,'#bbc2ba',metalness=.8)
        part('wires','Connecting wires','wire','Conducting paths match the selected topology. This is a lumped ideal-circuit model, not electron drift or electromagnetic field simulation.')
        tube('SourceLead','wires',[[-2,.73,-.75],[-2,.7,-1.2],[-1,.7,-1.2]],.035,'#c58a70')
        tube('MeterLead','wires',[[0,.7,-1.2],[.25,.7,-1.2]],.035,'#c58a70')
        node('WireSeries','group','wires')
        for i,points in enumerate([[[.95,.7,-1.2],[1.6,.6,-1.2],[1.6,.55,-.9]],[[1.6,.55,.1],[1.6,.55,.5]],[[1.6,.55,1.5],[1.6,.55,1.8],[-2,.6,1.8],[-2,.73,.75]]]):tube(f'SeriesWire_{i}','WireSeries',points,.035,'#9cb7c3')
        node('WireParallel','group','wires')
        for i,points in enumerate([[[.95,.7,-1.2],[1.6,.55,-1.2],[1.6,.55,-.9]],[[.95,.7,-1.2],[0,.55,-.6],[0,.55,.3]],[[1.6,.55,.1],[1.6,.55,1.8],[0,.55,1.8],[-2,.6,1.8],[-2,.73,.75]],[[0,.55,1.3],[0,.55,1.8]]]):tube(f'ParallelWire_{i}','WireParallel',points,.035,'#9cb7c3')
        box('CircuitBoard',None,[0,.08,0],[5.5,.18,4.2],'#335663',roughness=.65)
        title='Electrical circuit';subject='Physics';description='Build a closed path, compare two resistors in series and parallel, and measure calculated current.'
        equations=['I = V / R_eq (closed); I = 0 (open)', 'Series: R_eq = R1 + R2', 'Parallel: 1/R_eq = 1/R1 + 1/R2; I = I1 + I2', 'P = V I = I1²R1 + I2²R2']
        assumptions=['Ideal source, switch, wires and ammeter; purely resistive steady DC.', 'Exactly two positive resistors. No battery depletion, heating feedback or switching transients.', 'Switch and wiring geometry update with the selected topology; rotation is camera orbit, not decorative dynamics.']
        camera=[5,6.5,7]
    solver=id if id in ('dc_motor','electrical_circuit') else None
    asset_url=f'/models/core/{id}.glb'
    manifest=ROOT/'public/models/manifest.json'
    if manifest.is_file():asset_url=json.loads(manifest.read_text(encoding='utf-8')).get('assets',{}).get(id,asset_url)
    return dict(id=id,title=title,subject=subject,description=description,components=components,nodes=nodes,camera=camera,solver_id=solver,
        model_version=CORE_MODEL_VERSION,geometry_version=GEOMETRY_VERSION,defaults=SCHEMAS[id]().model_dump(),equations=equations,assumptions=assumptions,
        validation_status='Equations have reference tests; original geometry is an educational approximation.' if solver else 'Educational anatomical approximation; not microscopy or a biochemical simulation.',asset_url=asset_url)


def catalog():return [plan(id) for id in IDS]
