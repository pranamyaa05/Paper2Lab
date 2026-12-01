import assert from 'node:assert/strict';
import {readFile,stat} from 'node:fs/promises';
import {NodeIO} from '@gltf-transform/core';
import {ALL_EXTENSIONS} from '@gltf-transform/extensions';
const manifest=JSON.parse(await readFile('public/models/manifest.json','utf8'));
assert.equal(manifest.assets.neuron,'/models/neuron.glb');
assert.match(manifest.generator,/Blender 5\.3\.0/);
const path='public/models/neuron.glb',doc=await new NodeIO().registerExtensions(ALL_EXTENSIONS).read(path),root=doc.getRoot();
assert.match(root.getAsset().generator,/glTF-Transform/);
const nodes=root.listNodes(),names=nodes.map(n=>n.getName());
for(const name of ['CellMembrane','AxonMembrane','Myelin_0','Myelin_4','NodeOfRanvier_0','Nucleus','TerminalBouton_0','SynapticVesicles','PostsynapticMembrane'])assert.ok(names.includes(name),`Missing ${name}`);
assert.ok(!names.some(n=>/^AxonSegment_/.test(n)),'The axon must be continuous, not a 24-cylinder asset');
const axon=nodes.find(n=>n.getName()==='AxonMembrane').getMesh().listPrimitives()[0];
const uv=axon.getAttribute('TEXCOORD_0'),coordinates=Array.from({length:uv.getCount()},(_,i)=>uv.getElement(i,[])[0]);
assert.ok(Math.min(...coordinates)<.00002&&Math.max(...coordinates)>.99998,'Arc coordinate must cover the entire axon');
const mats=root.listMaterials();
for(const name of ['Membrane_microstructure','Myelin_lipid_lamellae','Axolemma_fibrils']) {
  const material=mats.find(m=>m.getName()===name);
  assert.ok(material?.getBaseColorTexture(),`${name} has no color texture`);
  assert.ok(material.getNormalTexture(),`${name} has no normal texture`);
  assert.ok(material.getMetallicRoughnessTexture(),`${name} has no roughness texture`);
}
let triangles=0;
for(const mesh of root.listMeshes())for(const primitive of mesh.listPrimitives())triangles+=(primitive.getIndices()?.getCount()??primitive.getAttribute('POSITION').getCount())/3;
assert.ok(triangles<150000,'Neuron exceeds its display geometry budget');
const report={path,bytes:(await stat(path)).size,meshes:root.listMeshes().length,nodes:nodes.length,triangles,textures:root.listTextures().length,continuousAxon:true,arcUvRange:[Math.min(...coordinates),Math.max(...coordinates)],generator:manifest.generator};
console.log(JSON.stringify(report,null,2));
