import { RoundedBox } from '@react-three/drei';
import Asset from './Asset';
export default function Bench({chemistry=false,onStatus}:{chemistry?:boolean;onStatus?:(s:'glb'|'procedural'|'fallback')=>void}) {
  return <Asset name="workbench" onStatus={onStatus} fallback={<group name="LabWorkbench">
    <RoundedBox args={[6.8,.16,3.8]} radius={.055} smoothness={3} position={[0,-1.24,0]} receiveShadow><meshStandardMaterial color="#3a4a50" metalness={.3} roughness={.48}/></RoundedBox>
    <RoundedBox args={[6.8,.12,3.8]} radius={.035} position={[0,-1.37,0]}><meshStandardMaterial color="#1a2933" metalness={.55} roughness={.28}/></RoundedBox>
    {[-2.8,2.8].map(x=>[-1.3,1.3].map(z=><mesh key={`${x}-${z}`} position={[x,-1.8,z]}><boxGeometry args={[.12,.8,.12]}/><meshStandardMaterial color="#71818a" metalness={.85} roughness={.3}/></mesh>))}
    {chemistry && <><mesh position={[-1.2,-1.145,-1.15]} rotation={[-Math.PI/2,0,0]}><planeGeometry args={[1.6,.55]}/><meshStandardMaterial color="#d4d6c7" roughness={.9}/></mesh><mesh position={[2.5,-.7,-1.25]}><boxGeometry args={[.07,.9,.06]}/><meshStandardMaterial color="#b5c8c8" metalness={.8} roughness={.25}/></mesh><mesh position={[2.5,-1.07,-1.25]}><boxGeometry args={[.8,.13,.5]}/><meshStandardMaterial color="#303b48"/></mesh></>}
  </group>}/>;
}
