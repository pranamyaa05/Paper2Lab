"""Fixed constrained teaching anatomy; never execute model-generated geometry code."""
import bpy,math
import numpy as np
from mathutils import Matrix,Vector
C=Matrix(((1,0,0),(0,0,-1),(0,1,0)))

def generate(organ,target):
    if organ not in {'lung','brain','kidney'}:raise ValueError('Unknown approved anatomy template')
    bpy.ops.object.select_all(action='SELECT');bpy.ops.object.delete(use_global=False)
    def material(name,color):
        m=bpy.data.materials.new(name);m.use_nodes=True;nodes=m.node_tree.nodes;p=nodes.get('Principled BSDF');p.inputs['Base Color'].default_value=(*color,1);p.inputs['Roughness'].default_value=.68
        p.inputs['Subsurface Weight'].default_value=.08
        size=256;y,x=np.mgrid[:size,:size];rng=np.random.default_rng(86);height=.35*np.sin(x/9)*np.cos(y/11)+rng.normal(0,.18,(size,size));dy,dx=np.gradient(height);normal=np.stack((-dx*.3,-dy*.3,np.ones_like(height)),axis=-1);normal/=np.linalg.norm(normal,axis=-1,keepdims=True)
        pixels=np.ones((size,size,4),dtype=np.float32);pixels[:,:,:3]=normal*.5+.5;im=bpy.data.images.new(name+'_micro_normal',width=size,height=size);im.pixels.foreach_set(pixels.ravel());im.colorspace_settings.name='Non-Color';im.pack();tex=nodes.new('ShaderNodeTexImage');tex.image=im;n=nodes.new('ShaderNodeNormalMap');n.inputs['Strength'].default_value=.16;m.node_tree.links.new(tex.outputs['Color'],n.inputs['Color']);m.node_tree.links.new(n.outputs['Normal'],p.inputs['Normal']);return m
    tissue=material('Soft biological tissue',(.64,.29,.30));airway=material('Visible airway',(.78,.62,.49));cerebral=material('Cerebral tissue',(.72,.52,.47));cerebellar=material('Cerebellar tissue',(.63,.39,.38));artery=material('Artery',(.58,.12,.13));vein=material('Vein',(.19,.32,.48));ureter=material('Ureter',(.79,.71,.54))
    def mesh(name,fn,mat,nu=80,nv=48):
        vertices=[];faces=[];uv=[]
        for j in range(nv+1):
            v=.0001+(math.pi-.0002)*j/nv
            for i in range(nu):vertices.append(tuple(C@Vector(fn(2*math.pi*i/nu,v))))
        for j in range(nv):
            for i in range(nu):
                k=j*nu+i;faces.append((k,j*nu+(i+1)%nu,(j+1)*nu+(i+1)%nu,k+nu))
        faces.extend([tuple(range(nu-1,-1,-1)),tuple(nv*nu+i for i in range(nu))])
        data=bpy.data.meshes.new(name);data.from_pydata(vertices,[],faces);data.materials.append(mat);data.update();obj=bpy.data.objects.new(name,data);bpy.context.collection.objects.link(obj)
        for p in data.polygons:p.use_smooth=True
        layer=data.uv_layers.new(name='Biological surface')
        for p in data.polygons:
            for idx in p.loop_indices:
                vi=data.loops[idx].vertex_index;layer.data[idx].uv=(vi%nu/nu,vi//nu/nv)
        return obj
    def tube(name,points,radius,mat):
        curve=bpy.data.curves.new(name,'CURVE');curve.dimensions='3D';curve.resolution_u=16;curve.bevel_depth=radius;curve.bevel_resolution=5;curve.use_fill_caps=True;s=curve.splines.new('BEZIER');s.bezier_points.add(len(points)-1)
        for i,(p,co) in enumerate(zip(s.bezier_points,points)):p.co=C@Vector(co);p.handle_left_type='AUTO';p.handle_right_type='AUTO';p.radius=1-.35*i/max(1,len(points)-1)
        obj=bpy.data.objects.new(name,curve);bpy.context.collection.objects.link(obj);curve.materials.append(mat);bpy.ops.object.select_all(action='DESELECT');obj.select_set(True);bpy.context.view_layer.objects.active=obj;bpy.ops.object.convert(target='MESH')
        for polygon in obj.data.polygons:polygon.use_smooth=True
        return obj
    def ellipsoid(name,center,scale,mat,fold=0):
        def f(u,v):
            r=1+fold*(.55*math.sin(11*u+2*math.sin(3*v))+.45*math.cos(17*v+1.2*math.sin(5*u)))
            return (center[0]+scale[0]*math.sin(v)*math.cos(u)*r,center[1]+scale[1]*math.cos(v)*r,center[2]+scale[2]*math.sin(v)*math.sin(u)*r)
        return mesh(name,f,mat,112 if fold else 72,64 if fold else 40)
    if organ=='lung':
        for side,xcenter,width in [('right',-1.0,.82),('left',1.0,.72)]:
            def surface(u,v,side=side,xcenter=xcenter,width=width):
                y=.15+(1.62 if side=='right' else 1.75)*math.cos(v);r=math.sin(v)*(1-.24*math.cos(v));x=xcenter+width*r*math.cos(u);z=.62*r*math.sin(u)
                medial=math.cos(u)>0 if side=='right' else math.cos(u)<0
                if side=='left' and medial:x+=.21*math.exp(-((y-.05)/.6)**2)*abs(math.cos(u))**3
                return x,y,z
            mesh(side+'_lung',surface,tissue)
        tube('trachea',[(0,2.4,.32),(0,1.8,.32),(0,1.0,.32),(0,.65,.32)],.14,airway)
        tube('right_bronchus',[(0,.65,.32),(-.28,.26,.25),(-.55,-.25,.12)],.13,airway)
        tube('left_bronchus',[(0,.65,.32),(.45,.35,.22),(.88,.14,.08)],.115,airway)
        for i in range(10):
            y=.82+i*.15;tube('cartilage_ring_'+str(i),[(.145*math.cos(t),y,.32+.145*math.sin(t)) for t in np.linspace(0,math.tau,25)],.018,airway)
        tube('right_horizontal_fissure',[(-1.68,.3,.41),(-1.25,.17,.59),(-.6,.1,.4)],.014,cerebellar)
        tube('right_oblique_fissure',[(-1.6,-.85,.36),(-1.1,-.2,.61),(-.57,.65,.3)],.014,cerebellar)
        tube('left_oblique_fissure',[(1.6,-.75,.3),(1.15,-.1,.55),(.56,.65,.25)],.014,cerebellar)
    elif organ=='brain':
        ellipsoid('cerebrum_right',(-.58,.35,0),(.61,1.0,.94),cerebral,.055);ellipsoid('cerebrum_left',(.58,.35,0),(.61,.98,.94),cerebral,.055)
        ellipsoid('cerebellum',(0,-.65,-.62),(.75,.38,.42),cerebellar,.045)
        def stem(u,v):
            t=(1-math.cos(v))/2;r=.13+.12*math.sin(v)+.06*math.exp(-((t-.4)/.16)**2);return (r*math.cos(u),-.35-1.1*t,-.18-.12*t+r*math.sin(u))
        mesh('brainstem',stem,airway)
    else:
        def kidney(u,v):
            y=1.4*math.cos(v);r=math.sin(v);x=.8*r*math.cos(u);z=.48*r*math.sin(u)
            if math.cos(u)>0:x-=.43*math.exp(-(y/.65)**2)*math.cos(u)**3
            return x,y,z
        mesh('kidney',kidney,tissue);tube('renal_artery',[(.31,.12,.02),(.65,.16,.02),(1.25,.2,.02)],.085,artery);tube('renal_vein',[(.29,-.02,.14),(.7,-.02,.17),(1.25,-.03,.18)],.11,vein);tube('ureter',[(.32,-.25,0),(.58,-.6,.02),(.65,-1.65,.03)],.075,ureter)
    bpy.ops.wm.save_as_mainfile(filepath=str(target.with_suffix('.blend')))
    bpy.ops.export_scene.gltf(filepath=str(target),export_format='GLB',export_apply=True,export_extras=True)
