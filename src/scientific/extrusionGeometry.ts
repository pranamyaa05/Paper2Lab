import * as THREE from 'three';
import type {ImageRegion} from '../diagramStore';
/** Real closed contour extrusion. Front UVs use original image coordinates. */
export function regionGeometry(region:ImageRegion,width:number,height:number){
 if(region.contour.length<3||region.contour.length>128||!region.contour.every(p=>p.length===2&&p.every(Number.isFinite)&&p[0]>=0&&p[0]<=width&&p[1]>=0&&p[1]<=height))throw new Error('Invalid visible contour');
 const scale=4/Math.max(width,height),points=region.contour.map(([x,y])=>new THREE.Vector2((x-width/2)*scale,(height/2-y)*scale));
 const shape=new THREE.Shape(points);shape.closePath();const geometry=new THREE.ExtrudeGeometry(shape,{depth:region.depth,steps:1,bevelEnabled:false});
 const position=geometry.getAttribute('position'),normal=geometry.getAttribute('normal'),uv=geometry.getAttribute('uv');
 for(let i=0;i<position.count;i++)uv.setXY(i,position.getX(i)/(width*scale)+.5,position.getY(i)/(height*scale)+.5);
 geometry.clearGroups();let material=-1,start=0;
 for(let i=0;i<position.count;i+=3){const next=normal.getZ(i)>.99?0:normal.getZ(i)<-.99?1:2;if(next!==material){if(material>=0)geometry.addGroup(start,i-start,material);start=i;material=next;}}
 if(material>=0)geometry.addGroup(start,position.count-start,material);geometry.computeBoundingBox();return geometry;
}
