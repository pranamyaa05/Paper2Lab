import json,struct
from ..diagram_lab.generation import validate_glb
from ..foundation.errors import PipelineError

def stable_source_mesh_ids(raw):
    """Normalize identifiers, never geometry, for newly retrieved community files."""
    doc=validate_glb(raw);parts=[]
    selected=doc.get('scene',0);scenes=doc.get('scenes',[])
    if type(selected) is not int or selected<0 or selected>=len(scenes) or not scenes[selected].get('nodes'):raise PipelineError('INVALID_SOURCE_SCENE','The source GLB has no valid visible scene.')
    for node in doc.get('nodes',[]):
        if 'mesh' not in node:continue
        if type(node['mesh']) is not int or not 0<=node['mesh']<len(doc['meshes']):raise PipelineError('INVALID_SOURCE_MESH','A source node references an invalid mesh.')
        index=len(parts);mesh_name=doc['meshes'][node['mesh']].get('name','');original=node.get('name') or mesh_name or f'Source part {index+1}';source_names=list(dict.fromkeys(filter(None,[node.get('name'),mesh_name])));node['name']=f'SourcePart_{index}'
        parts.append((f'source_part_{index}',node['name'],original,source_names))
    if len(parts)>=300:raise PipelineError('SOURCE_PART_BUDGET','This source has too many independently selectable parts for the educational viewer.')
    scene=scenes[selected]
    root=len(doc['nodes']);doc['nodes'].append({'name':'ScientificModelRoot','children':scene['nodes']});scene['nodes']=[root]
    previous=struct.unpack_from('<I',raw,12)[0];tail=raw[20+previous:];encoded=json.dumps(doc,separators=(',',':')).encode('utf-8');encoded+=b' '*((-len(encoded))%4)
    result=struct.pack('<III',0x46546c67,2,20+len(encoded)+len(tail))+struct.pack('<II',len(encoded),0x4e4f534a)+encoded+tail;validate_glb(result)
    return result,parts
