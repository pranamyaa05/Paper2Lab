/** Bounded declarative input only; no remote buffers, images or generated code. */
export function validatePackGlb(bytes:Uint8Array){
 const view=new DataView(bytes.buffer,bytes.byteOffset,bytes.byteLength);
 if(bytes.length<28||view.getUint32(0,true)!==0x46546c67||view.getUint32(4,true)!==2||view.getUint32(8,true)!==bytes.length||view.getUint32(16,true)!==0x4e4f534a)throw new Error('Invalid offline GLB header.');
 const length=view.getUint32(12,true);if(length>2*1024*1024||20+length>bytes.length)throw new Error('Invalid offline GLB metadata size.');
 let doc:any;try{doc=JSON.parse(new TextDecoder().decode(bytes.subarray(20,20+length)));}catch{throw new Error('Invalid offline GLB metadata.');}
 if(doc.asset?.version!=='2.0'||!doc.meshes?.length||doc.meshes.length>300||(doc.nodes?.length??0)>500||(doc.images?.length??0)>32||(doc.accessors??[]).reduce((n:number,a:any)=>n+(Number.isInteger(a.count)&&a.count>=0?a.count:1e9),0)>3000000)throw new Error('Offline GLB exceeds the scene budget.');
 if([...(doc.buffers??[]),...(doc.images??[])].some((r:any)=>r.uri)||(doc.extensionsRequired??[]).some((e:string)=>['KHR_draco_mesh_compression','EXT_meshopt_compression'].includes(e)))throw new Error('Offline models must be self-contained and need no remote decoder.');
 const children=(doc.nodes??[]).map((n:any)=>n.children??[]);
 const visit=(index:number,path:Set<number>)=>{if(!Number.isInteger(index)||index<0||index>=children.length||path.has(index)||path.size>100)throw new Error('Invalid offline model hierarchy.');const next=new Set(path);next.add(index);for(const child of children[index])visit(child,next);};
 for(let i=0;i<children.length;i++)visit(i,new Set());
}
export function validatePackNodes(nodes:any[]){
 if(!Array.isArray(nodes)||nodes.length>300)throw new Error('Offline scene exceeds the node budget.');
 const kinds=new Set(['group','ellipsoid','sphere','cylinder','cone','tube','curve','box','torus','arc_shell','extruded_profile']);
 for(const n of nodes){
  if(typeof n.id!=='string'||n.id.length>150||!kinds.has(n.kind))throw new Error('Unsupported offline geometry.');
  for(const key of ['position','rotation','scale','size','a','b'])if(n[key]&&(!Array.isArray(n[key])||n[key].length!==3||n[key].some((v:unknown)=>typeof v!=='number'||!Number.isFinite(v)||Math.abs(v)>10000)))throw new Error('Invalid offline geometry coordinates.');
  for(const key of ['points','profile'])if(n[key]&&(!Array.isArray(n[key])||n[key].length>256||n[key].some((p:any)=>!Array.isArray(p)||p.length!==(key==='profile'?2:3)||p.some((v:unknown)=>typeof v!=='number'||!Number.isFinite(v)||Math.abs(v)>10000))))throw new Error('Offline path exceeds its coordinate budget.');
  if((n.kind==='tube'||n.kind==='curve')&&(!n.points||n.points.length<2))throw new Error('Offline curve has no valid path.');
 }
}
