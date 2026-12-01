import base64
import io
import json
import math
import os
import re
import struct
import time
from urllib.parse import urlparse
import httpx
from PIL import Image
from ..foundation.errors import PipelineError


def validate_glb(data:bytes):
    if len(data)<20 or len(data)>32*1024*1024 or data[:4]!=b'glTF':raise PipelineError('INVALID_GLB','Provider did not return a bounded GLB file.')
    magic,version,length=struct.unpack_from('<III',data)
    if version!=2 or length!=len(data):raise PipelineError('INVALID_GLB','Invalid GLB version or length.')
    count,kind=struct.unpack_from('<II',data,12)
    if kind!=0x4e4f534a or 20+count>len(data):raise PipelineError('INVALID_GLB','Missing GLB JSON chunk.')
    try:document=json.loads(data[20:20+count])
    except (UnicodeDecodeError,ValueError) as error:raise PipelineError('INVALID_GLB','Invalid GLB document.') from error
    if document.get('asset',{}).get('version')!='2.0' or not document.get('meshes'):raise PipelineError('INVALID_GLB','GLB has no renderable mesh.')
    if len(document.get('meshes',[]))>100 or len(document.get('images',[]))>32 or sum(a.get('count',0) for a in document.get('accessors',[]))>3000000:
        raise PipelineError('GLB_BUDGET','Generated asset exceeds the browser geometry budget.')
    if sum(b.get('byteLength',0) for b in document.get('buffers',[]))>64*1024*1024:raise PipelineError('GLB_BUDGET','Generated buffer budget exceeded.')
    if set(document.get('extensionsRequired',[]))&{'KHR_draco_mesh_compression','EXT_meshopt_compression'}:raise PipelineError('UNSUPPORTED_COMPRESSION','This viewer requires a self-contained GLB without an external compression decoder.')
    if len(document.get('nodes',[]))>500:raise PipelineError('GLB_BUDGET','Generated node budget exceeded.')
    for accessor in document.get('accessors',[]):
        if not isinstance(accessor.get('count'),int) or accessor['count']<0:raise PipelineError('INVALID_GLB','Invalid accessor count.')
    for mesh in document['meshes']:
        if not mesh.get('primitives'):raise PipelineError('INVALID_GLB','A mesh contains no primitives.')
        for primitive in mesh['primitives']:
            position=primitive.get('attributes',{}).get('POSITION')
            if not isinstance(position,int) or position<0 or position>=len(document.get('accessors',[])) or document['accessors'][position].get('count',0)<1:
                raise PipelineError('INVALID_GLB','A primitive contains no valid vertex positions.')
    children={i:node.get('children',[]) for i,node in enumerate(document.get('nodes',[]))}
    for node in children:
        visited=set();pending=[(node,frozenset())]
        while pending:
            current,ancestors=pending.pop()
            if current not in children or current in ancestors:raise PipelineError('INVALID_GLB','Invalid or cyclic scene hierarchy.')
            if current in visited:continue
            visited.add(current);pending.extend((child,ancestors|{current}) for child in children[current])
    for entry in document.get('buffers',[])+document.get('images',[]):
        if entry.get('uri'):raise PipelineError('EXTERNAL_GLB_REFERENCE','GLB must be self-contained; external and embedded URI references are not accepted.')
    binary_offset=28+count
    pixels=0
    for entry in document.get('images',[]):
        if 'bufferView' not in entry:raise PipelineError('INVALID_GLB','An image has no bounded buffer view.')
        view=document.get('bufferViews',[])[entry['bufferView']]
        start=binary_offset+view.get('byteOffset',0);end=start+view['byteLength']
        if view.get('buffer',0)!=0 or start<binary_offset or end<start or end>len(data):raise PipelineError('INVALID_GLB','Image buffer is outside the GLB.')
        with Image.open(io.BytesIO(data[start:end])) as image:
            if max(image.size)>4096:raise PipelineError('GLB_BUDGET','Generated textures exceed 4096 pixels per side.')
            pixels+=image.width*image.height
            image.verify()
    if pixels>32*1024*1024:raise PipelineError('GLB_BUDGET','Generated texture memory budget exceeded.')
    return document


def molecule(spec,topic):
    atoms=spec.components
    by_element={e:[a for a in atoms if a.element==e and a.role=='atom'] for e in ['H','O','C']}
    pairs={frozenset([r.from_,r.to]):r.type for r in spec.relationships}
    if topic=='water_molecule' and len(atoms)==3 and len(by_element['O'])==1 and len(by_element['H'])==2:
        center=by_element['O'][0];sides=by_element['H'];angle=math.radians(104.5/2)
        positions={center.id:[0,0,0],sides[0].id:[-math.sin(angle)*1.35,math.cos(angle)*1.35,0],sides[1].id:[math.sin(angle)*1.35,math.cos(angle)*1.35,0]}
        expected={frozenset([center.id,a.id]):'bond_single' for a in sides}
        note='Bent H2O ball-and-stick structural illustration; 104.5 degree teaching geometry, arbitrary display scale. No reaction or molecular dynamics solver.'
    elif topic=='carbon_dioxide_molecule' and len(atoms)==3 and len(by_element['C'])==1 and len(by_element['O'])==2:
        center=by_element['C'][0];sides=by_element['O'];positions={center.id:[0,0,0],sides[0].id:[-1.5,0,0],sides[1].id:[1.5,0,0]}
        expected={frozenset([center.id,a.id]):'bond_double' for a in sides}
        note='Linear CO2 ball-and-stick structural illustration; 180 degree teaching geometry, arbitrary display scale. No reaction or molecular dynamics solver.'
    else:
        if topic in {'water_molecule','carbon_dioxide_molecule'}:raise PipelineError('INVALID_MOLECULAR_TOPOLOGY','Observed atom types or counts do not match the requested molecule.')
        return None
    if pairs!=expected or len(pairs)!=len(spec.relationships):raise PipelineError('INVALID_MOLECULAR_TOPOLOGY','Atom count, bond order or connectivity is incompatible with the requested molecule.')
    nodes=[dict(id='molecule',kind='group',position=[0,0,0],color='#ffffff',label='Molecule',explanation=note)]
    for atom in atoms:nodes.append(dict(id=atom.id,kind='sphere',position=positions[atom.id],radius=.42 if atom.element!='H' else .25,color={'O':'#bd6465','H':'#e3e4db','C':'#535f6a'}[atom.element],label=atom.label,explanation=f'{atom.element} atom in a structural illustration.'))
    for i,r in enumerate(spec.relationships):
        count=2 if r.type=='bond_double' else 1
        for j in range(count):nodes.append(dict(id=f'bond_{i}_{j}',kind='cylinder',a=[v+(j-.5)*.13 if k==1 and count==2 else v for k,v in enumerate(positions[r.from_])],b=[v+(j-.5)*.13 if k==1 and count==2 else v for k,v in enumerate(positions[r.to])],radius=.065,color='#98a6a8',label='Double bond' if count==2 else 'Single bond',explanation='Bond geometry is illustrative; bond dynamics are not simulated.'))
    for node in nodes[1:]:node['parent_id']='molecule'
    return dict(kind='mesh_scene',nodes=nodes,camera=[0,1,5],annotation=note)


class Meshy:
    base='https://api.meshy.ai/openapi/v1/image-to-3d'
    def __init__(self,key,client=None):self.key,self.client=key,client
    def _headers(self):return {'Authorization':f'Bearer {self.key}'}
    def create(self,data,mime):
        client=self.client or httpx.Client(timeout=httpx.Timeout(45,connect=5),follow_redirects=False)
        try:
            response=client.post(self.base,headers=self._headers(),json={'image_url':f'data:{mime};base64,{base64.b64encode(data).decode()}','ai_model':os.getenv('MESHY_MODEL','meshy-7.1'),'should_remesh':True,'target_polycount':50000,'should_texture':True,'enable_pbr':True,'target_formats':['glb']})
            response.raise_for_status();id=response.json().get('result','')
            if not re.fullmatch(r'[A-Za-z0-9_-]{1,100}',id):raise PipelineError('PROVIDER_PROTOCOL','Meshy returned an invalid task identifier.')
            return id
        finally:
            if self.client is None:client.close()
    def poll(self,id):
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,100}',id):raise ValueError('Invalid task ID')
        client=self.client or httpx.Client(timeout=httpx.Timeout(30,connect=5),follow_redirects=False)
        try:
            response=client.get(f'{self.base}/{id}',headers=self._headers());response.raise_for_status();return response.json()
        finally:
            if self.client is None:client.close()
    def download(self,url):
        parsed=urlparse(url)
        if parsed.scheme!='https' or parsed.hostname!='assets.meshy.ai' or parsed.port not in (None,443) or parsed.username or parsed.password:
            raise PipelineError('UNSAFE_ASSET_URL','Meshy asset URL is not an approved HTTPS asset host.')
        client=self.client or httpx.Client(timeout=httpx.Timeout(60,connect=5),follow_redirects=False)
        try:
            with client.stream('GET',url) as response:
                response.raise_for_status();parts=[];size=0
                for chunk in response.iter_bytes():
                    size+=len(chunk)
                    if size>32*1024*1024:raise PipelineError('GLB_BUDGET','Generated asset exceeds 32 MiB.')
                    parts.append(chunk)
            data=b''.join(parts);validate_glb(data);return data
        finally:
            if self.client is None:client.close()
