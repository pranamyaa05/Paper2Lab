import { NodeIO } from '@gltf-transform/core';
import { ALL_EXTENSIONS } from '@gltf-transform/extensions';
import { dedup, prune, weld, quantize } from '@gltf-transform/functions';
import { mkdir, readFile, readdir, stat, writeFile } from 'node:fs/promises';
import { resolve, join, basename } from 'node:path';
import { pathToFileURL } from 'node:url';
export async function optimizeDirectory(input, output) {
  const files=(await readdir(input)).filter(name=>name.endsWith('.glb'));
  if(!files.length)throw new Error('No GLB files found. Run the Blender generator first; procedural fallbacks remain available.');
  await mkdir(output,{recursive:true});
  const io=new NodeIO().registerExtensions(ALL_EXTENSIONS);
  let source;try{source=JSON.parse(await readFile(join(input,'manifest.json'),'utf8'));}catch{source={generator:'glTF input'};}
  const manifest={version:1,generator:`${source.generator || 'glTF input'} / glTF Transform`,assets:{},statistics:[]};
  for(const name of files){
    const from=join(input,name),to=join(output,name),document=await io.read(from);
    const names=document.getRoot().listNodes().map(node=>node.getName()).filter(Boolean);
    // Quantize only display geometry. Scientific trajectories are never assets.
    // Preserve hierarchy and UV arc coordinates (16-bit precision) for picking.
    await document.transform(dedup(),weld(),...(basename(name)==='neuron.glb'?[quantize({quantizePosition:14,quantizeNormal:10,quantizeTexcoord:16})]:[]),prune({keepLeaves:true}));
    const retained=new Set(document.getRoot().listNodes().map(node=>node.getName()));
    if(names.some(name=>!retained.has(name)))throw new Error(`A named node was lost in ${name}`);
    await io.write(to,document);
    manifest.assets[basename(name,'.glb')]=`/models/${name}`;
    manifest.statistics.push({name,before:(await stat(from)).size,after:(await stat(to)).size,nodes:retained.size});
  }
  await writeFile(join(output,'manifest.json'),JSON.stringify(manifest,null,2));
  return manifest;
}
if(process.argv[1] && import.meta.url===pathToFileURL(resolve(process.argv[1])).href){
  try{const result=await optimizeDirectory(resolve(process.argv[2]||'assets/blender/raw'),resolve(process.argv[3]||'public/models'));console.log(JSON.stringify(result.statistics));}
  catch(error){console.error(error.message);process.exitCode=1;}
}
