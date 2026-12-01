"""Blender 4.x: deterministic, named, low-poly, Y-up GLB laboratory kit.

Run: blender --background --python scripts/blender/generate_lab.py -- --output assets/blender/raw
The graphics are apparatus only. Calculated liquid and membrane states remain in React.
"""
import argparse
import json
import math
import sys
from pathlib import Path
import bpy
from mathutils import Vector

ROOT = None

def xyz(p):
    # Contract coordinates are Three.js / glTF Y-up; Blender uses Z-up.
    return (p[0], -p[2], p[1])

def material(name, color, metal=0, rough=.4, transmission=0, alpha=1):
    m=bpy.data.materials.new(name);m.use_nodes=True
    shader=m.node_tree.nodes.get('Principled BSDF')
    shader.inputs['Base Color'].default_value=(*color,alpha)
    shader.inputs['Metallic'].default_value=metal
    shader.inputs['Roughness'].default_value=rough
    shader.inputs['Transmission Weight'].default_value=transmission
    shader.inputs['Alpha'].default_value=alpha
    shader.inputs['IOR'].default_value=1.46
    m.diffuse_color=(*color,alpha)
    return m

def finish(obj,name,mat):
    obj.name=name;obj.parent=ROOT
    if mat:obj.data.materials.append(mat)
    if obj.type=='MESH':
        for face in obj.data.polygons:face.use_smooth=True
    return obj

def sphere(name,p,r,mat,scale=(1,1,1),segments=24):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=segments,ring_count=12,radius=r,location=xyz(p))
    obj=bpy.context.object;obj.scale=(scale[0],scale[2],scale[1]);return finish(obj,name,mat)

def rod(name,a,b,r,mat,vertices=24):
    va,vb=Vector(xyz(a)),Vector(xyz(b));delta=vb-va
    bpy.ops.mesh.primitive_cylinder_add(vertices=vertices,radius=r,depth=delta.length,location=(va+vb)/2)
    obj=bpy.context.object;obj.rotation_mode='QUATERNION';obj.rotation_quaternion=Vector((0,0,1)).rotation_difference(delta)
    return finish(obj,name,mat)

def box(name,p,size,mat,bevel=.025):
    bpy.ops.mesh.primitive_cube_add(size=1,location=xyz(p));obj=bpy.context.object
    obj.scale=(size[0],size[2],size[1]);bpy.ops.object.transform_apply(location=False,rotation=False,scale=True)
    modifier=obj.modifiers.new('Soft machined edges','BEVEL');modifier.width=bevel;modifier.segments=2
    bpy.context.view_layer.objects.active=obj;bpy.ops.object.modifier_apply(modifier=modifier.name)
    return finish(obj,name,mat)

def lathe(name,profile,mat,segments=48):
    vertices=[xyz((r*math.cos(i*2*math.pi/segments),y,r*math.sin(i*2*math.pi/segments))) for r,y in profile for i in range(segments)]
    faces=[]
    for row in range(len(profile)-1):
        for i in range(segments):
            j=(i+1)%segments;faces.append((row*segments+i,(row+1)*segments+i,(row+1)*segments+j,row*segments+j))
    mesh=bpy.data.meshes.new(name+'Geometry');mesh.from_pydata(vertices,[],faces);mesh.update()
    obj=bpy.data.objects.new(name,mesh);bpy.context.collection.objects.link(obj);return finish(obj,name,mat)

def branch(name,points,r,mat):
    curve=bpy.data.curves.new(name+'Curve','CURVE');curve.dimensions='3D';curve.resolution_u=6;curve.bevel_depth=r;curve.bevel_resolution=2
    spline=curve.splines.new('BEZIER');spline.bezier_points.add(len(points)-1)
    for point,co in zip(spline.bezier_points,points):point.co=xyz(co);point.handle_left_type='AUTO';point.handle_right_type='AUTO'
    obj=bpy.data.objects.new(name,curve);bpy.context.collection.objects.link(obj);finish(obj,name,mat)
    bpy.context.view_layer.objects.active=obj;obj.select_set(True);bpy.ops.object.convert(target='MESH');obj.select_set(False)
    return obj

def begin(name):
    global ROOT
    bpy.ops.object.select_all(action='SELECT');bpy.ops.object.delete(use_global=False)
    ROOT=bpy.data.objects.new(name,None);bpy.context.collection.objects.link(ROOT)

def build(name,mat):
    glass,metal,bench,amber,polymer,tissue,nucleus=mat
    if name=='beaker':
        lathe('BeakerGlass',[(0,0),(.76,0),(.79,.06),(.79,2.15),(.83,2.2),(.75,2.2),(.73,2.12),(.73,.08),(0,.08)],glass)
        # Lip / calibrated wall dimensions match the calculated 250 mL fill geometry.
    elif name in ('pipette','dropper'):
        lathe('PipetteGlass' if name=='pipette' else 'DropperGlass',[(0,0),(.018,0),(.048,.18),(.06,.3),(.075,1.05),(.06,1.08)],glass,32)
        sphere('PipetteBulb',(0,1.2,0),.145,polymer,(1,1.2,1))
        for i in range(5):rod(f'PipetteMark_{i}',(-.04,.35+i*.11,.072),(.045,.35+i*.11,.072),.005,metal,8)
    elif name=='measuring-cylinder':
        lathe('CylinderGlass',[(0,0),(.36,0),(.36,.07),(.19,.07),(.19,1.75),(.17,1.75),(.17,.1),(0,.1)],glass,40)
    elif name=='reagent-container':
        lathe('ReagentBottle',[(0,0),(.29,0),(.32,.04),(.32,.78),(.25,.94),(.16,.98),(.16,1.05),(0,1.05)],amber,40)
        rod('ReagentCap',(0,.98,0),(0,1.16,0),.19,polymer)
    elif name=='workbench':
        box('WorkbenchTop',(0,-1.24,0),(6.8,.16,3.8),bench,.05)
        box('WorkbenchEdge',(0,-1.37,0),(6.8,.1,3.8),metal,.025)
        for i,x in enumerate([-2.8,2.8]):
            for j,z in enumerate([-1.3,1.3]):box(f'WorkbenchLeg_{i}_{j}',(x,-1.8,z),(.12,.8,.12),metal,.012)
    elif name=='neuron':
        raise ValueError('Use generate_neuron.py for the anatomical neuron. The legacy kit must not replace it.')

def main():
    args=sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else []
    parser=argparse.ArgumentParser();parser.add_argument('--output',default=str(Path(__file__).resolve().parents[2]/'assets/blender/raw'))
    output=Path(parser.parse_args(args).output).resolve();output.mkdir(parents=True,exist_ok=True)
    mats=[material('Borosilicate glass',(.72,.84,.9),rough=.065,transmission=.75,alpha=.28),material('Brushed steel',(.52,.61,.66),metal=.86,rough=.25),material('Lab bench composite',(.055,.085,.095),rough=.48),material('Amber reagent glass',(.28,.1,.035),rough=.2,alpha=.9),material('Lab polymer',(.22,.36,.34),rough=.5),material('Neuron membrane',(.33,.35,.56),rough=.4),material('Nucleus material',(.15,.09,.3),rough=.45)]
    names=['beaker','pipette','dropper','measuring-cylinder','workbench','reagent-container']
    for name in names:
        begin(name);build(name,mats)
        bpy.ops.export_scene.gltf(filepath=str(output/f'{name}.glb'),export_format='GLB',export_yup=True,export_animations=False,export_cameras=False,export_lights=False,export_apply=True,export_extras=True)
    (output/'manifest.json').write_text(json.dumps({'version':1,'generator':f'Blender {bpy.app.version_string}','assets':{name:f'{name}.glb' for name in names}},indent=2),encoding='utf-8')
    print(f'Generated {len(names)} named GLB assets in {output}')

if __name__=='__main__':main()
