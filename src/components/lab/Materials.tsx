import * as THREE from 'three';
export function GlassMaterial() { return <meshPhysicalMaterial color="#d8eaf1" transmission={0.72} transparent opacity={0.28} thickness={0.07} ior={1.46} roughness={0.065} side={THREE.DoubleSide} depthWrite={false} />; }
export function MetalMaterial({color='#b7c3ca'}:{color?:string}) { return <meshStandardMaterial color={color} metalness={.86} roughness={.24} />; }
export function LiquidMaterial({color}:{color:THREE.ColorRepresentation}) { return <meshPhysicalMaterial color={color} transparent opacity={.82} roughness={.13} metalness={.06} clearcoat={.55} />; }
