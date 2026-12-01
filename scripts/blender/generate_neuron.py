"""Original anatomical exhibit asset. Run with Blender 5.x --background --python ...

Surface meshes, tapered arbors, continuous arc-length UV axon, layered myelin,
and packed image maps are authored here. No downloaded model or texture is used.
The independent FHN model is not evaluated or modified by this script.
"""
import argparse
import json
import math
import random
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[2]
SPEC = json.loads((ROOT / 'shared/neuron-anatomy.json').read_text())
RNG = random.Random(73521)


def xyz(p):
    return (p[0], -p[2], p[1])


def mesh(name, vertices, faces, mat, uvs=None, **extras):
    data = bpy.data.meshes.new(name + 'Geometry')
    data.from_pydata([xyz(p) for p in vertices], [], faces)
    data.update()
    obj = bpy.data.objects.new(name, data)
    bpy.context.collection.objects.link(obj)
    data.materials.append(mat)
    for polygon in data.polygons:
        polygon.use_smooth = True
    if uvs:
        layer = data.uv_layers.new(name='UVMap')
        for loop in data.loops:
            layer.data[loop.index].uv = uvs[loop.vertex_index]
    for key, value in extras.items():
        obj[key] = value
    return obj


def image(name, rgb, output, noncolor=False):
    height, width = rgb.shape[:2]
    img = bpy.data.images.new(name, width=width, height=height, alpha=True)
    if noncolor:
        img.colorspace_settings.name = 'Non-Color'
    rgba = np.ones((height, width, 4), dtype=np.float32)
    rgba[:, :, :3] = np.clip(rgb, 0, 1)
    img.pixels.foreach_set(rgba.ravel())
    img.filepath_raw = str(output / f'{name}.png')
    img.file_format = 'PNG'
    img.save()
    img.pack()
    return img


def material(name, rgb, output, seed, sheath=False):
    """Image-based PBR: texture nodes survive GLB export, unlike Noise nodes."""
    n = 512
    y, x = np.mgrid[0:n, 0:n] / n
    rng = np.random.default_rng(seed)
    height = np.zeros_like(x)
    frequency=np.fft.fftfreq(n)*n
    squared=frequency[:,None]**2+frequency[None,:]**2
    # Isotropic, multiscale microtexture; no directional wood-like striping.
    for f, amplitude in [(4,.19),(14,.12),(44,.075),(120,.035)]:
        field=np.fft.ifft2(np.fft.fft2(rng.normal(size=x.shape))*np.exp(-squared/(2*f*f))).real
        height+=field/field.std()*amplitude
    if sheath:
        height += .075 * np.sin(math.tau * 62*x + .6*np.sin(math.tau*3*y))
    base = np.array(rgb)[None, None, :] * (1 + height[:, :, None] * .11)
    base += height[:, :, None] * np.array([.035, .006, -.008])
    dy, dx = np.gradient(height)
    normal = np.stack((-dx*2, -dy*2, np.ones_like(x)), axis=-1)
    normal /= np.linalg.norm(normal, axis=-1, keepdims=True)
    normal = normal*.5+.5
    rough = np.clip(.64 + height*.18, .4, .85)
    orm = np.stack((np.ones_like(rough), rough, np.zeros_like(rough)), axis=-1)
    maps = [image(name+'_Color', base, output), image(name+'_Normal', normal, output, True), image(name+'_ORM', orm, output, True)]
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    bsdf = nodes.get('Principled BSDF')
    bsdf.inputs['Metallic'].default_value = 0
    bsdf.inputs['Roughness'].default_value = .64
    bsdf.inputs['IOR'].default_value = 1.38
    bsdf.inputs['Subsurface Weight'].default_value = .065
    bsdf.inputs['Subsurface Radius'].default_value = (.7, .3, .18)
    bsdf.inputs['Specular IOR Level'].default_value = .27
    tex = [nodes.new('ShaderNodeTexImage') for _ in maps]
    for node, img in zip(tex, maps):
        node.image = img
    links.new(tex[0].outputs['Color'], bsdf.inputs['Base Color'])
    normal_node = nodes.new('ShaderNodeNormalMap')
    normal_node.inputs['Strength'].default_value = .55 if not sheath else .38
    links.new(tex[1].outputs['Color'], normal_node.inputs['Color'])
    links.new(normal_node.outputs['Normal'], bsdf.inputs['Normal'])
    separate = nodes.new('ShaderNodeSeparateColor')
    links.new(tex[2].outputs['Color'], separate.inputs['Color'])
    links.new(separate.outputs['Green'], bsdf.inputs['Roughness'])
    links.new(separate.outputs['Blue'], bsdf.inputs['Metallic'])
    return mat


def plain(name, color, rough=.7):
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*color, 1)
    mat.use_nodes = True
    shader = mat.node_tree.nodes.get('Principled BSDF')
    shader.inputs['Base Color'].default_value = (*color, 1)
    shader.inputs['Roughness'].default_value = rough
    shader.inputs['Specular IOR Level'].default_value = .25
    return mat


def organic(name, center, scale, mat, amount=.06, rings=24, sides=40):
    vertices, faces, uv = [], [], []
    for j in range(rings+1):
        phi = math.pi*j/rings
        # Avoid degenerate pole triangles during remeshing.
        phi = max(.001, min(math.pi-.001, phi))
        for i in range(sides+1):
            theta = math.tau*i/sides
            r = 1+amount*(math.sin(3*theta+.6)*math.sin(phi)**2+.5*math.cos(5*phi+theta))
            vertices.append((center[0]+scale[0]*r*math.sin(phi)*math.cos(theta), center[1]+scale[1]*r*math.cos(phi), center[2]+scale[2]*r*math.sin(phi)*math.sin(theta)))
            uv.append((i/sides, j/rings))
    for j in range(rings):
        for i in range(sides):
            a=j*(sides+1)+i
            faces.append((a,a+1,a+sides+2,a+sides+1))
    return mesh(name, vertices, faces, mat, uv)


def bezier(points, count=25):
    a,b,c,d = [Vector(p) for p in points]
    return [a*(1-t)**3+b*3*(1-t)**2*t+c*3*(1-t)*t*t+d*t**3 for t in np.linspace(0,1,count)]


def arc_path():
    points=[]
    for segment in SPEC['axonBezier']:
        points.extend(bezier(segment, 129)[0 if not points else 1:])
    distance=[0.]
    for a,b in zip(points, points[1:]):
        distance.append(distance[-1]+(b-a).length)
    length=distance[-1]
    return [Vector([np.interp(t*length, distance, [p[k] for p in points]) for k in range(3)]) for t in np.linspace(0,1,257)], length


def sweep(name, path, radii, mat, sides=12, arc_start=0, arc_end=1, opening=0, caps=True):
    vertices, faces, uvs=[], [], []
    previous=None
    for j, p in enumerate(path):
        tangent=(path[min(j+1,len(path)-1)]-path[max(0,j-1)]).normalized()
        normal=Vector((0,0,1)) if previous is None else previous
        normal=(normal-tangent*normal.dot(tangent)).normalized()
        previous=normal
        binormal=tangent.cross(normal).normalized()
        radius=radii[j] if isinstance(radii,list) else radii
        for i in range(sides+1):
            angle=opening/2+(math.tau-opening)*i/sides
            r=float(radius)*(1+.023*math.sin(5*angle+j*.27))
            vertices.append(tuple(p+r*(math.cos(angle)*normal+math.sin(angle)*binormal)))
            uvs.append((arc_start+(arc_end-arc_start)*j/(len(path)-1), i/sides))
    for j in range(len(path)-1):
        for i in range(sides):
            a=j*(sides+1)+i
            faces.append((a,a+1,a+sides+2,a+sides+1))
    # Discs are internal to arbor joints; myelin ends are modeled separately.
    if not opening and caps:
        faces.append(tuple(reversed(range(sides))))
        faces.append(tuple((len(path)-1)*(sides+1)+i for i in range(sides)))
    return mesh(name,vertices,faces,mat,uvs,arcStart=arc_start,arcEnd=arc_end)


def joined(objects, name):
    bpy.ops.object.select_all(action='DESELECT')
    for obj in objects:
        obj.select_set(True)
    bpy.context.view_layer.objects.active=objects[0]
    bpy.ops.object.join()
    objects[0].name=name
    return objects[0]


def fused(objects, name, voxel=.025, ratio=.48):
    obj=joined(objects,name)
    remesh=obj.modifiers.new('Continuous biological junctions','REMESH')
    remesh.mode='VOXEL';remesh.voxel_size=voxel;remesh.use_smooth_shade=True
    bpy.ops.object.modifier_apply(modifier=remesh.name)
    smooth=obj.modifiers.new('Relax junction curvature','SMOOTH');smooth.factor=1.1;smooth.iterations=3
    bpy.ops.object.modifier_apply(modifier=smooth.name)
    decimate=obj.modifiers.new('Exhibit mesh budget','DECIMATE');decimate.ratio=ratio
    bpy.ops.object.modifier_apply(modifier=decimate.name)
    bpy.ops.object.mode_set(mode='EDIT');bpy.ops.mesh.select_all(action='SELECT');bpy.ops.uv.smart_project(angle_limit=1.05,island_margin=.015);bpy.ops.object.mode_set(mode='OBJECT')
    for face in obj.data.polygons:
        face.use_smooth=True
    return obj


def main():
    args=sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else []
    parser=argparse.ArgumentParser();parser.add_argument('--output',default=str(ROOT/'assets/blender/neuron-raw'))
    output=Path(parser.parse_args(args).output).resolve();output.mkdir(parents=True,exist_ok=True)
    tex_dir=output/'textures';tex_dir.mkdir(exist_ok=True)
    bpy.ops.object.select_all(action='SELECT');bpy.ops.object.delete(use_global=False)
    membrane=material('Membrane_microstructure',(.58,.32,.35),tex_dir,71)
    myelin=material('Myelin_lipid_lamellae',(.82,.73,.53),tex_dir,93,True)
    axoplasm=material('Axolemma_fibrils',(.68,.39,.285),tex_dir,42)
    nucleus_mat=material('Nuclear_envelope',(.35,.27,.43),tex_dir,62)
    pale=plain('Lamellar_cross_section',(.8,.68,.43))
    dark=plain('Lamellar_boundary',(.36,.29,.2))
    vesicle_mat=plain('Synaptic_vesicles',(.62,.77,.72))
    receptor_mat=plain('Postsynaptic_receptors',(.25,.45,.47))
    soma=organic('Soma',SPEC['soma'],(.68,.76,.53),membrane,.12,32,56)
    core=[soma]
    fine=[]
    # Irregular directions, lengths and bifurcations; no radial repeated branch kit.
    directions=[(-.94,.45,.18),(-.8,-.5,-.08),(-.22,1,.06),(-.12,-1,-.17),(-1,.05,-.35),(-.6,.8,-.2),(.38,.85,-.1),(.24,-.82,.13)]
    center=Vector(SPEC['soma'])
    def grow(start,direction,length,radius,depth,index):
        direction=direction.normalized()
        bend=Vector((RNG.uniform(-.2,.1),RNG.uniform(-.32,.32),RNG.uniform(-.22,.22)))
        end=start+direction*length+bend
        path=bezier([start,start+direction*length*.33,start+direction*length*.72+bend,end],21 if depth>1 else 13)
        end_radius=max(.007,radius*.46)
        radii=[radius*(1-q)+end_radius*q for q in np.linspace(0,1,len(path))]
        path=[Vector((p.x,p.y*.76,p.z)) for p in path]
        branch=sweep(f'DendriticBranch_{index}',path,radii,membrane,12 if depth>1 else 8)
        (core if depth==3 else fine).append(branch)
        if depth:
            # Open the arbor in the display plane while retaining real depth.
            for child,sign in enumerate([-1,1]):
                angle=RNG.uniform(.32,.7)*sign
                rotated=Vector((direction.x*math.cos(angle)-direction.y*math.sin(angle),direction.x*math.sin(angle)+direction.y*math.cos(angle),direction.z+RNG.uniform(-.18,.18)))
                grow(end-direction*.07,rotated,length*RNG.uniform(.53,.72),end_radius*1.08,depth-1,f'{index}_{child}')
    for i,direction in enumerate(directions):
        d=Vector(direction).normalized()
        grow(center+d*.36,d,RNG.uniform(.75,1.16),RNG.uniform(.115,.16),3,str(i))
    hillock=sweep('AxonHillock',bezier([center+Vector((.35,-.04,0)),Vector((-2.04,-.06,0)),Vector((-1.98,-.06,0)),Vector(SPEC['axonBezier'][0][0])],25),[.25*(1-q)**1.3+.059 for q in np.linspace(0,1,25)],membrane,24)
    core.append(hillock)
    cell=fused(core+fine,'CellMembrane',.012,.18)
    cell['anatomy']='Continuous soma, primary dendritic roots and axon hillock; raycast location distinguishes structures.'
    organic('Nucleus',(-2.61,.015,.02),(.3,.35,.255),nucleus_mat,.07)
    organic('Nucleolus',(-2.62,.025,.215),(.09,.1,.075),dark,.08,16,24)
    path,length=arc_path()
    axon=sweep('AxonMembrane',path,[.067-.013*q for q in np.linspace(0,1,len(path))],axoplasm,20)
    axon['activityCoordinate']='TEXCOORD_0.x = normalized arc length, compartment coordinate = 23*s'
    for i,(a,b) in enumerate(SPEC['internodes']):
        sub=[path[round(t*256)] for t in np.linspace(a,b,41)]
        radii=[.078+( .11+.008*math.sin(i*2.1))*math.sin(math.pi*q)**.3*(1+.018*math.sin(q*math.tau*7+i)) for q in np.linspace(0,1,len(sub))]
        sheath=sweep(f'Myelin_{i}',sub,radii,myelin,24,arc_start=a,arc_end=b,caps=False)
        sheath['anatomy']='One shaped internode; nodes are exposed axolemma between internodes.'
        # A real open wedge with alternating layers, shown in the educational cutaway.
        if i==2:
            for layer in range(5):
                radius=.087+layer*.02
                sweep(f'CutawayLamella_{layer}',sub,[min(r,radius) for r in radii],pale if layer%2 else dark,24,arc_start=a,arc_end=b,opening=math.pi*.85)
    for i,((_,a),(b,_)) in enumerate(zip(SPEC['internodes'],SPEC['internodes'][1:])):
        sub=[path[round(t*256)] for t in np.linspace(a,b,9)]
        sweep(f'NodeOfRanvier_{i}',sub,.072,axoplasm,16,arc_start=a,arc_end=b)
    terminals=[]
    endpoints=[(4.08,.68,0),(4.3,.06,.12),(3.92,-.79,.1),(3.51,1.04,-.1),(3.58,-.37,-.34)]
    for i,endpoint in enumerate(endpoints):
        start=path[-1] if i<3 else Vector((3.22,.32,0))
        end=Vector(endpoint)
        branch=sweep(f'TerminalBranch_{i}',bezier([start,start+Vector((.28,(-.1 if i%2 else .3),.04)),end-Vector((.25,.08,0)),end],33),[.065*(1-q)+.035*q for q in np.linspace(0,1,33)],membrane,12)
        bouton=organic(f'Bouton_{i}',endpoint,(.16,.13,.12),membrane,.14,20,28)
        terminals.append(fused([branch,bouton],f'TerminalBouton_{i}',.014))
    organic('PostsynapticMembrane',(4.13,1.03,0),(.38,.09,.27),plain('Receiving_membrane',(.33,.52,.49)),.08,20,36)
    vesicles=[]
    for i in range(15):
        p=(4.08+RNG.uniform(-.1,.1),.68+RNG.uniform(-.065,.065),RNG.uniform(-.055,.055))
        vesicles.append(organic(f'Vesicle_{i}',p,(.025,.025,.025),vesicle_mat,.05,8,12))
    joined(vesicles,'SynapticVesicles')
    receptors=[]
    for i in range(7):
        receptors.append(organic(f'Receptor_{i}',(3.91+i*.07,.93,.03),(.018,.055,.018),receptor_mat,.02,8,12))
    joined(receptors,'SynapticReceptors')
    # Export only authored mesh objects; lighting and interaction remain in R3F.
    bpy.context.scene['assetLicense']='CC0-1.0; original Paper2Lab procedural anatomical illustration'
    bpy.context.scene['geometryScale']='Schematic relative dimensions; myelin thickness and synaptic gap enlarged for teaching'
    for obj in bpy.context.scene.objects:
        if obj.type=='MESH':
            obj.data.validate(verbose=True)
            bpy.context.view_layer.objects.active=obj
            triangulate=obj.modifiers.new('Export tangent-safe triangles','TRIANGULATE')
            bpy.ops.object.modifier_apply(modifier=triangulate.name)
            obj.data.validate(verbose=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(output/'neuron.blend'))
    bpy.ops.export_scene.gltf(filepath=str(output/'neuron.glb'),export_format='GLB',export_yup=True,export_animations=False,export_cameras=False,export_lights=False,export_apply=True,export_extras=True,export_tangents=True)
    objects=[o for o in bpy.context.scene.objects if o.type=='MESH']
    report={'blender':bpy.app.version_string,'generator':'generate_neuron.py','license':'CC0-1.0','meshes':len(objects),'triangles':sum(sum(len(p.vertices)-2 for p in o.data.polygons) for o in objects),'axonDisplayLength':length,'textures':[p.name for p in tex_dir.glob('*.png')],'glbBytes':(output/'neuron.glb').stat().st_size}
    (output/'generation-report.json').write_text(json.dumps(report,indent=2))
    (output/'manifest.json').write_text(json.dumps({'version':1,'generator':f'Blender {bpy.app.version_string} / original anatomical neuron','assets':{'neuron':'neuron.glb'}},indent=2))
    print('PAPER2LAB_NEURON_EXPORT '+json.dumps(report))


if __name__=='__main__':
    main()
