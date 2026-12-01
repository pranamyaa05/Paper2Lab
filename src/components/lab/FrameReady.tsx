import {useEffect,useRef} from 'react';
import {useFrame} from '@react-three/fiber';
/** Confirm a completed render frame, rather than treating a successful download as visibility. */
export default function FrameReady({available=true,requiredObject,onRendered,revision}:{available?:boolean;requiredObject?:string;onRendered?:()=>void;revision?:string}) {
  const scheduled=useRef<number|undefined>(undefined),done=useRef(false);
  useEffect(()=>()=>{if(scheduled.current!==undefined)cancelAnimationFrame(scheduled.current);},[]);
  useEffect(()=>{done.current=false;if(scheduled.current!==undefined)cancelAnimationFrame(scheduled.current);},[available,requiredObject,revision]);
  useFrame(({scene,gl,size,invalidate})=>{
    if(done.current||!available||size.width<1||size.height<1||gl.domElement.getBoundingClientRect().width<1||requiredObject&&!scene.getObjectByName(requiredObject))return;
    done.current=true;
    // Demand rendering needs a post-draw frame: shaders install their uniforms during
    // the first draw, after useFrame. Refresh projection/probe state once it completes.
    scheduled.current=requestAnimationFrame(()=>{invalidate();onRendered?.();});
  });return null;
}
