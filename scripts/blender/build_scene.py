"""Background exporter for fixed teaching builders. Input is data, never Python."""
import argparse
import json
import math
from pathlib import Path
import sys
import bpy
import numpy as np
from mathutils import Euler, Matrix, Vector
from mathutils.geometry import tessellate_polygon

C=Matrix(((1,0,0),(0,0,-1),(0,1,0)))
def xyz(v):return C@Vector(v)


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--input',required=True);parser.add_argument('--output',required=True)
    args=parser.parse_args(sys.argv[sys.argv.index('--')+1:])
    source=Path(args.input);target=Path(args.output)
    if source.stat().st_size>256*1024:raise ValueError('Scene input exceeds budget')
    scene=json.loads(source.read_text(encoding='utf-8'))
    if scene['builder'] in {'biology_lung','biology_brain','biology_kidney'}:
        sys.path.insert(0,str(Path(__file__).resolve().parent))
        from biology_templates import generate
        generate(scene['builder'].removeprefix('biology_'),target);return
    if scene['builder'] not in {'dc_motor','animal_cell','plant_cell','electrical_circuit','water_molecule','carbon_dioxide_molecule','generic_scene','spring_mass','atwood_pulley','physics_components'}:raise ValueError('Builder is not approved')
    nodes=scene['nodes']
    if not 1<=len(nodes)<=300 or len({n['id'] for n in nodes})!=len(nodes):raise ValueError('Invalid nodes')
    bpy.ops.object.select_all(action='SELECT');bpy.ops.object.delete(use_global=False)
    target.parent.mkdir(parents=True,exist_ok=True)
    materials={};objects={}
    def texture(name,color,normal=False):
        size=256;y,x=np.mgrid[:size,:size];u=x/size*2*math.pi;v=y/size*2*math.pi
        rng=np.random.default_rng(57);frequency=np.fft.fftfreq(size)*size;squared=frequency[:,None]**2+frequency[None,:]**2
        height=np.zeros((size,size))
        for sigma,amplitude in [(5,.55),(19,.3),(55,.15)]:
            field=np.fft.ifft2(np.fft.fft2(rng.normal(size=(size,size)))*np.exp(-squared/(2*sigma*sigma))).real
            height+=field/(field.std()+1e-12)*amplitude
        grain=np.clip(height/4,-1,1)
        pixels=np.ones((size,size,4),dtype=np.float32)
        if normal:
            dy,dx=np.gradient(height);normals=np.stack((-dx*.8,-dy*.8,np.ones_like(height)),axis=-1);normals/=np.linalg.norm(normals,axis=-1,keepdims=True)
            pixels[:,:,:3]=normals*.5+.5
        else:
            for i,c in enumerate(color):pixels[:,:,i]=np.clip(c*(1+.09*grain),0,1)
        image=bpy.data.images.new(name,width=size,height=size);image.pixels.foreach_set(pixels.ravel());image.filepath_raw=str(target.parent/f'{name}.png');image.file_format='PNG'
        if normal:image.colorspace_settings.name='Non-Color'
        image.save();image.pack();return image
    def material(n):
        color=n.get('color','#aab9bb');alpha=n.get('opacity',1);tissue=n.get('tissue',False)
        key=(color,alpha,n.get('metalness',0),n.get('roughness',.5),tissue)
        if key in materials:return materials[key]
        rgb=tuple(int(color.lstrip('#')[i:i+2],16)/255 for i in (0,2,4))
        mat=bpy.data.materials.new('Tissue_' + color.lstrip('#') if tissue else 'PBR_'+str(len(materials)));mat.use_nodes=True
        bsdf=mat.node_tree.nodes.get('Principled BSDF');bsdf.inputs['Base Color'].default_value=(*rgb,alpha);bsdf.inputs['Alpha'].default_value=alpha
        bsdf.inputs['Metallic'].default_value=n.get('metalness',0);bsdf.inputs['Roughness'].default_value=n.get('roughness',.62 if tissue else .45)
        if alpha<1:mat.surface_render_method='DITHERED'
        if tissue:
            tex=mat.node_tree.nodes.new('ShaderNodeTexImage');tex.image=texture('Biological_'+color.lstrip('#'),rgb);mat.node_tree.links.new(tex.outputs['Color'],bsdf.inputs['Base Color'])
            normal=mat.node_tree.nodes.new('ShaderNodeTexImage');normal.image=texture('Normal_'+color.lstrip('#'),rgb,True)
            mapping=mat.node_tree.nodes.new('ShaderNodeNormalMap');mapping.inputs['Strength'].default_value=.23
            mat.node_tree.links.new(normal.outputs['Color'],mapping.inputs['Color']);mat.node_tree.links.new(mapping.outputs['Normal'],bsdf.inputs['Normal'])
        materials[key]=mat;return mat
    def mesh(name,verts,faces,uvs=None):
        data=bpy.data.meshes.new(name);data.from_pydata([xyz(v) for v in verts],[],faces);data.update()
        obj=bpy.data.objects.new(name,data);bpy.context.collection.objects.link(obj)
        uv=data.uv_layers.new(name='UVMap')
        for polygon in data.polygons:
            polygon.use_smooth=True
            for loop in polygon.loop_indices:
                index=data.loops[loop].vertex_index
                uv.data[loop].uv=uvs[index] if uvs else (verts[index][0]*.3,verts[index][1]*.3)
        return obj
    for n in nodes:
        name,kind=n['id'],n['kind']
        if kind=='group':obj=bpy.data.objects.new(name,None);bpy.context.collection.objects.link(obj)
        elif kind in {'sphere','ellipsoid'}:
            sx,sy,sz=n.get('size',[n.get('radius',.4)]*3);verts=[];uvs=[];faces=[];rings=20;segments=40
            cut=n.get('cutaway',False)
            for j in range(rings+1):
                theta=math.pi*j/rings
                for i in range(segments+1):
                    phi=(math.pi if cut else 0)+(math.pi if cut else 2*math.pi)*i/segments
                    organic=1+(.008*math.sin(7*theta+3*phi)*math.sin(11*phi) if n.get('tissue') else 0)
                    verts.append([sx*math.sin(theta)*math.cos(phi)*organic,sy*math.cos(theta)*organic,sz*math.sin(theta)*math.sin(phi)*organic]);uvs.append((i/segments,j/rings))
            for j in range(rings):
                for i in range(segments):a=j*(segments+1)+i;faces.append((a,a+1,a+segments+2,a+segments+1))
            obj=mesh(name,verts,faces,uvs)
        elif kind=='box':
            bpy.ops.mesh.primitive_cube_add(size=1);obj=bpy.context.object;obj.name=name;obj.scale=xyz(n.get('size',[.5]*3));obj.scale=Vector(abs(v) for v in obj.scale)
            bpy.ops.object.transform_apply(location=False,rotation=False,scale=True)
            bevel=obj.modifiers.new('Rounded edges','BEVEL');bevel.width=min(n.get('size',[.5]*3))*.14;bevel.segments=3
        elif kind in {'cylinder','cone'}:
            a,b=xyz(n['a']),xyz(n['b'])
            if kind=='cone':bpy.ops.mesh.primitive_cone_add(vertices=32,radius1=n.get('radius',.1),radius2=0,depth=(b-a).length)
            else:bpy.ops.mesh.primitive_cylinder_add(vertices=24,radius=n.get('radius',.06),depth=(b-a).length)
            obj=bpy.context.object;obj.name=name;obj.location=(a+b)/2;obj.rotation_mode='QUATERNION';obj.rotation_quaternion=(b-a).to_track_quat('Z','Y')
        elif kind in {'tube','curve'}:
            curve=bpy.data.curves.new(name,'CURVE');curve.dimensions='3D';curve.resolution_u=10;curve.bevel_depth=n.get('radius',.05);curve.bevel_resolution=3
            if n.get('curve_mode')=='linear':
                spline=curve.splines.new('POLY');spline.points.add(len(n['points'])-1)
                for point,co in zip(spline.points,n['points']):point.co=(*xyz(co),1)
            else:
                spline=curve.splines.new('BEZIER');spline.bezier_points.add(len(n['points'])-1)
                for point,co in zip(spline.bezier_points,n['points']):point.co=xyz(co);point.handle_left_type='AUTO';point.handle_right_type='AUTO'
            obj=bpy.data.objects.new(name,curve);bpy.context.collection.objects.link(obj)
        elif kind=='torus':
            verts=[];faces=[]
            for i in range(49):
                a=i/48*2*math.pi
                for j in range(13):
                    b=j/12*2*math.pi;r=n['radius']+n.get('thickness',.05)*math.cos(b);verts.append([r*math.cos(a),r*math.sin(a),n.get('thickness',.05)*math.sin(b)])
            for i in range(48):
                for j in range(12):a=i*13+j;faces.append((a,a+13,a+14,a+1))
            obj=mesh(name,verts,faces)
        elif kind=='extruded_profile':
            points=[Vector((p[0],p[1],0)) for p in n['profile']];count=len(points);depth=n['depth']
            verts=[[p.x,p.y,-depth/2] for p in points]+[[p.x,p.y,depth/2] for p in points];faces=[]
            indices={(p.x,p.y):i for i,p in enumerate(points)}
            for tri in tessellate_polygon([points]):
                # Blender 5.3 returns flattened vertex indices; older versions
                # return Vector instances. Both refer to this single polygon.
                ids=[p if isinstance(p,int) else indices[(p.x,p.y)] for p in tri];faces.append(tuple(reversed(ids)));faces.append(tuple(i+count for i in ids))
            for i in range(count):j=(i+1)%count;faces.append((i,j,j+count,i+count))
            obj=mesh(name,verts,faces)
        elif kind=='arc_shell':
            verts=[];faces=[]
            for i in range(33):
                a=math.radians(n['start']+(n['end']-n['start'])*i/32)
                for r,z in [(n['inner'],-n['depth']/2),(n['outer'],-n['depth']/2),(n['outer'],n['depth']/2),(n['inner'],n['depth']/2)]:verts.append([r*math.cos(a),r*math.sin(a),z])
            for i in range(32):
                for j in range(4):a=i*4+j;b=i*4+(j+1)%4;faces.append((a,b,b+4,a+4))
            faces.extend([(3,2,1,0),(128,129,130,131)]);obj=mesh(name,verts,faces)
        else:raise ValueError('Unsupported geometry kind')
        if kind!='group':obj.data.materials.append(material(n))
        if 'position' in n:obj.location=xyz(n['position'])
        if 'scale' in n:obj.scale=Vector((n['scale'][0],n['scale'][2],n['scale'][1]))
        if 'rotation' in n:obj.rotation_mode='QUATERNION';obj.rotation_quaternion=(C@Euler(n['rotation'],'XYZ').to_matrix()@C.inverted()).to_quaternion()
        if n.get('parent_id'):
            if n['parent_id'] not in objects:raise ValueError('Parent must precede child')
            obj.parent=objects[n['parent_id']]
        obj['component_id']=n.get('parent_id',name);objects[name]=obj
    bpy.ops.object.select_all(action='SELECT')
    bpy.context.view_layer.objects.active=next(o for o in objects.values() if o.type in {'MESH','CURVE'})
    bpy.ops.object.convert(target='MESH')
    bpy.ops.export_scene.gltf(filepath=str(target),export_format='GLB',export_yup=True,export_animations=False,export_cameras=False,export_lights=False,export_apply=True,export_extras=True)
    print(json.dumps({'exported':target.name,'bytes':target.stat().st_size,'objects':len(objects),'builder':scene['builder'],'blender':bpy.app.version_string}))


if __name__=='__main__':main()
