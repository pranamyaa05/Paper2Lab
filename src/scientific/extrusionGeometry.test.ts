import {describe,it,expect} from 'vitest';
import {regionGeometry} from './extrusionGeometry';
import type {ImageRegion} from '../diagramStore';
const region:ImageRegion={id:'visible_region_1',label:'Visible region',component_id:null,mapping_status:'unassigned',contour:[[20,20],[80,20],[80,80],[20,80]],pixel_area:3600,depth:.2,color:'#aa6677',explanation:'Illustrative depth'};
describe('visible contour extrusion',()=>{
 it('has front, back and side triangles, physical thickness and a closed welded surface',()=>{
  const g=regionGeometry(region,100,100),positions=g.getAttribute('position');
  for(const material of [0,1,2])expect(g.groups.filter(v=>v.materialIndex===material).reduce((n,v)=>n+v.count,0)).toBeGreaterThan(0);
  expect(g.boundingBox!.max.z-g.boundingBox!.min.z).toBeCloseTo(.2);
  const edges=new Map<string,number>();const point=(i:number)=>[positions.getX(i),positions.getY(i),positions.getZ(i)].map(v=>v.toFixed(5)).join(',');
  for(let i=0;i<positions.count;i+=3)for(const [a,b] of [[i,i+1],[i+1,i+2],[i+2,i]]){const key=[point(a),point(b)].sort().join('|');edges.set(key,(edges.get(key)??0)+1);}
  expect([...edges.values()].every(n=>n===2)).toBe(true);g.dispose();
 });
 it('maps front texture UVs to original image coordinates',()=>{
  const g=regionGeometry(region,100,100),p=g.getAttribute('position'),uv=g.getAttribute('uv');
  for(let i=0;i<p.count;i++){expect(uv.getX(i)).toBeCloseTo(p.getX(i)/4+.5);expect(uv.getY(i)).toBeCloseTo(p.getY(i)/4+.5);}g.dispose();
 });
 it('rejects malformed or out-of-image contours',()=>{
  expect(()=>regionGeometry({...region,contour:[[0,0],[4,4]]},100,100)).toThrow();
  expect(()=>regionGeometry({...region,contour:[[0,0],[120,0],[0,30]]},100,100)).toThrow();
 });
});
