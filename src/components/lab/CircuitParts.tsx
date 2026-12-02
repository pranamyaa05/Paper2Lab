import * as THREE from "three";
import { Suspense, useMemo, useRef, type ReactElement } from "react";
import { useFrame } from "@react-three/fiber";
import { useGLTF } from "@react-three/drei";
import { CIRCUIT_COMPONENTS, type ReplaceableComponentType } from "@/lib/sim/circuitGraph";

type Point = [number, number, number];
export type PartTerminals = [Point, Point];

type BodyProps = { color: string; material: ReactElement; closed: boolean; brightness?: number };
export const CIRCUIT_ASSETS = {
  resistor: { model: "linear resistance", color: "#c98a55", body: ResistorBody, compatibility: "Positive resistance" },
  bulb: { model: "incandescent filament", color: "#fbbf24", body: BulbBody, compatibility: "Positive filament resistance" },
  inductor: { model: "ideal inductance", color: "#bd6336", body: InductorBody, compatibility: "Positive inductance and compatible initial current" },
  capacitor: { model: "ideal capacitance", color: "#4f94dd", body: CapacitorBody, compatibility: "Positive capacitance and compatible initial voltage" },
  voltage_source: { model: "independent DC or sinusoidal source", color: "#427e63", body: SourceBody, compatibility: "One source in the uploaded series circuit" },
  switch: { model: "open circuit or closed finite resistance", color: "#d9ac42", body: SwitchBody, compatibility: "Positive on-resistance and a solvable topology" },
} satisfies Record<ReplaceableComponentType, {
  model: string; color: string; body: (props: BodyProps) => ReactElement; compatibility: string;
}>;

/** Shared terminal locations in factory coordinates. Parameters and units come from CIRCUIT_COMPONENTS. */
export const CIRCUIT_ASSET_TERMINALS: PartTerminals = [[-.5, 0, 0], [.5, 0, 0]];
export function circuitAsset(type: ReplaceableComponentType) {
  return { ...CIRCUIT_ASSETS[type], terminals: CIRCUIT_ASSET_TERMINALS, parameters: CIRCUIT_COMPONENTS[type] };
}

export interface WireIsland {
  key: string;
  vertices: THREE.Vector3[];
  indices: number[];
}

/** Find independently separable wire fragments, welding shared GLB positions. */
export function wireIslands(wire: THREE.Mesh, key: string): WireIsland[] {
  const positions = wire.geometry.getAttribute("position");
  const index = wire.geometry.index;
  const parent = Array.from({ length: positions.count }, (_, i) => i);
  const points = new Map<string, number>();
  function root(i: number): number {
    while (parent[i] !== i) {
      parent[i] = parent[parent[i]!]!;
      i = parent[i]!;
    }
    return i;
  }
  for (let i = 0; i < positions.count; i++) {
    const position = [positions.getX(i), positions.getY(i), positions.getZ(i)].map(x => Math.round(x * 100000)).join(",");
    const existing = points.get(position);
    if (existing === undefined) points.set(position, i);
    else parent[i] = existing;
  }
  const order = Array.from({ length: index?.count ?? positions.count }, (_, i) => index?.getX(i) ?? i);
  for (let i = 0; i < order.length; i += 3) {
    const first = root(order[i]!);
    parent[root(order[i + 1]!)] = first;
    parent[root(order[i + 2]!)] = first;
  }
  const groups = new Map<number, number[]>();
  for (let i = 0; i < order.length; i += 3) {
    const id = root(order[i]!);
    const group = groups.get(id) ?? [];
    if (!groups.has(id)) groups.set(id, group);
    group.push(order[i]!, order[i + 1]!, order[i + 2]!);
  }
  return [...groups.values()].map((indices, i) => ({
    key: `${key}:${i}`, indices,
    vertices: [...new Set(indices)].map(vertex => new THREE.Vector3().fromBufferAttribute(positions, vertex).applyMatrix4(wire.matrixWorld)),
  }));
}

export interface ComponentBinding { terminals: PartTerminals; suppressedWires: string[] }

/** Bind a named mesh to nearby wire surfaces on opposite ends of its long axis. */
export function locatePartTerminals(part: THREE.Mesh, wires: WireIsland[]): ComponentBinding | undefined {
  const bounds = new THREE.Box3().setFromObject(part);
  const dimensions = bounds.getSize(new THREE.Vector3());
  const axes = [0, 1, 2].sort((a, b) => dimensions.getComponent(b) - dimensions.getComponent(a));
  const axis = axes[0]!;
  const length = dimensions.getComponent(axis);
  if (!Number.isFinite(length) || length < .055 || length / dimensions.getComponent(axes[1]!) < 1.35) return;
  const center = bounds.getCenter(new THREE.Vector3());
  const ends = [bounds.min, bounds.max].map(end => center.clone().setComponent(axis, end.getComponent(axis)));
  const tolerance = Math.max(.07, length * .62);
  const nearest = ends.map(end => ({ point: end, distance: Infinity }));
  const suppressedWires: string[] = [];
  for (const wire of wires) {
    const crossDistance = (point: THREE.Vector3) => Math.hypot(...axes.slice(1).map(index => point.getComponent(index) - center.getComponent(index)));
    const local = wire.vertices.filter(point => crossDistance(point) < length * .25);
    const lower = local.some(point => point.getComponent(axis) < center.getComponent(axis) - length * .28);
    const upper = local.some(point => point.getComponent(axis) > center.getComponent(axis) + length * .28);
    const crossesMiddle = local.some(point => Math.abs(point.getComponent(axis) - center.getComponent(axis)) < length * .2);
    const confined = wire.vertices.every(point => crossDistance(point) <= length * .29 &&
      Math.abs(point.getComponent(axis) - center.getComponent(axis)) <= length * .69);
    if (lower && upper && (crossesMiddle || confined)) {
      if (!confined) return;
      suppressedWires.push(wire.key);
      continue;
    }
    for (const point of wire.vertices) {
      if (crossDistance(point) > length * .23) continue;
      for (const [index, end] of ends.entries()) {
        const axial = point.getComponent(axis) - center.getComponent(axis);
        if (index === 0 ? axial > -length * .32 : axial < length * .32) continue;
        const distance = end.distanceTo(point);
        if (distance < nearest[index]!.distance) nearest[index] = { point, distance };
      }
    }
  }
  if (nearest.some(end => end.distance > tolerance)) return;
  return { terminals: nearest.map(end => end.point.toArray()) as PartTerminals, suppressedWires };
}

function Rod({ length, radius, x, color }: { length: number; radius: number; x: number; color: string }) {
  return <mesh position={[x, 0, 0]} rotation={[0, 0, Math.PI / 2]}>
    <cylinderGeometry args={[radius, radius, length, 20]} />
    <meshStandardMaterial color={color} metalness={.55} roughness={.33} />
  </mesh>;
}

function ResistorBody({ color }: BodyProps) {
  return <>
    <Rod length={.58} radius={.11} x={0} color={color} />
    {[-.17, -.07, .04, .17].map((x, i) => <Rod key={x} length={.037} radius={.115} x={x} color={["#48291f", "#202938", "#c84831", "#edc556"][i]!} />)}
  </>;
}

function CapacitorBody({ material }: BodyProps) {
  return <>{[-.08, .08].map(x => <mesh key={x} position={[x, 0, 0]} rotation={[0, 0, Math.PI / 2]}>
    <cylinderGeometry args={[.17, .17, .045, 32]} />{material}
  </mesh>)}</>;
}

function InductorBody({ material }: BodyProps) {
  const coil = useMemo(() => {
    const points = Array.from({ length: 161 }, (_, i) => {
      const fraction = i / 160;
      const angle = fraction * Math.PI * 12;
      return new THREE.Vector3(-.28 + .56 * fraction, Math.sin(angle) * .105, Math.cos(angle) * .105);
    });
    points.unshift(new THREE.Vector3(-.28, 0, 0));
    points.push(new THREE.Vector3(.28, 0, 0));
    return new THREE.CatmullRomCurve3(points);
  }, []);
  return <mesh><tubeGeometry args={[coil, 176, .027, 8, false]} />{material}</mesh>;
}

function SourceBody({ material }: BodyProps) {
  return <mesh rotation={[Math.PI / 2, 0, 0]}><cylinderGeometry args={[.28, .28, .13, 32]} />{material}</mesh>;
}

function BulbBody({ brightness = 0 }: BodyProps) {
  const glow = Math.max(0, Math.min(1, brightness));
  const filamentColor = glow > 0.04 ? "#fde047" : "#64748b";
  return (
    <group>
      {/* Metallic screw collars holding the glass globe */}
      <Rod length={0.14} radius={0.075} x={-0.21} color="#94a3b8" />
      <Rod length={0.14} radius={0.075} x={0.21} color="#94a3b8" />
      {/* Inner tungsten filament loop that lights up warm yellow when current flows */}
      <mesh position={[0, 0.06, 0]} rotation={[0, 0, Math.PI / 2]}>
        <torusGeometry args={[0.065, 0.013, 8, 20, Math.PI]} />
        <meshStandardMaterial
          color={filamentColor}
          emissive="#facc15"
          emissiveIntensity={glow > 0.04 ? 1.2 + glow * 3.8 : 0}
          roughness={0.2}
          toneMapped={false}
        />
      </mesh>
      {/* Soft warm yellow glow aura + live scene illumination when circuit is closed */}
      {glow > 0.04 && (
        <>
          <mesh position={[0, 0.06, 0]}>
            <sphereGeometry args={[0.14, 18, 16]} />
            <meshStandardMaterial
              color="#fef08a"
              emissive="#fde047"
              emissiveIntensity={1.5 + glow * 2.2}
              transparent
              opacity={0.18 + glow * 0.42}
              depthWrite={false}
              toneMapped={false}
            />
          </mesh>
          <pointLight position={[0, 0.08, 0]} color="#fde047" intensity={0.4 + glow * 2.8} distance={3.5} decay={2} />
        </>
      )}
      {/* Transparent glass globe */}
      <mesh position={[0, 0.05, 0]}>
        <sphereGeometry args={[0.2, 24, 20]} />
        <meshStandardMaterial
          color={glow > 0.04 ? "#fef9c3" : "#e0f2fe"}
          emissive="#fde047"
          emissiveIntensity={glow * 0.45}
          transparent
          opacity={0.28}
          roughness={0.08}
          metalness={0.05}
          depthWrite={false}
          side={THREE.DoubleSide}
        />
      </mesh>
    </group>
  );
}

function SwitchBody({ closed, material }: BodyProps) {
  const hinge = useRef<THREE.Group>(null);
  const initial = useRef(closed ? 0 : .65);
  useFrame((_, delta) => {
    if (hinge.current) hinge.current.rotation.z = THREE.MathUtils.damp(hinge.current.rotation.z, closed ? 0 : .65, 18, delta);
  });
  return (
    <group>
      <mesh position={[-0.28, 0, 0]}>
        <cylinderGeometry args={[0.04, 0.04, 0.08, 12]} />
        <meshStandardMaterial color="#d9ac42" metalness={0.6} roughness={0.3} />
      </mesh>
      <mesh position={[0.28, 0, 0]}>
        <cylinderGeometry args={[0.04, 0.04, 0.08, 12]} />
        <meshStandardMaterial color="#d9ac42" metalness={0.6} roughness={0.3} />
      </mesh>
      <group ref={hinge} position={[-.28, .02, 0]} rotation={[0, 0, initial.current]} name="switch-blade" userData={{ closed }}>
        <mesh position={[.28, 0, 0]}><boxGeometry args={[.56, .048, .08]} />{material}</mesh>
      </group>
    </group>
  );
}

function CustomBody({ model }: { model: string }) {
  const { scene } = useGLTF(model);
  const [body, scale, center] = useMemo(() => {
    const bounds = new THREE.Box3().setFromObject(scene);
    const scale = .58 / bounds.getSize(new THREE.Vector3()).x;
    return [scene.clone(), scale, bounds.getCenter(new THREE.Vector3()).multiplyScalar(-scale)] as const;
  }, [scene]);
  return <group name="generated-component-body" scale={scale} position={center}><primitive object={body} /></group>;
}

export function CircuitPart({ id, type, terminals, active, closed, brightness = 0, model }: {
  id: string; type: ReplaceableComponentType; terminals: PartTerminals; active: boolean; closed: boolean; brightness?: number; model?: string | undefined;
}) {
  const asset = circuitAsset(type);
  const Body = asset.body;
  const [position, quaternion, size] = useMemo(() => {
    const p = new THREE.Vector3(...terminals[0]);
    const n = new THREE.Vector3(...terminals[1]);
    const alignment = n.clone().sub(p);
    const length = alignment.length();
    return [p.lerp(n, .5), new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(1, 0, 0), alignment.normalize()), length] as const;
  }, [terminals]);
  const material = <meshStandardMaterial color={asset.color} roughness={.38} metalness={.22} emissive={asset.color} emissiveIntensity={active ? .3 : 0} />;
  return <group name={`circuit-${id}-${type}`} userData={{ partId: id, componentType: type }} position={position} quaternion={quaternion} scale={size}>
    <Rod length={type === "capacitor" ? .42 : .22} radius={.023} x={type === "capacitor" ? -.29 : -.39} color="#c9d5dd" />
    <Rod length={type === "capacitor" ? .42 : .22} radius={.023} x={type === "capacitor" ? .29 : .39} color="#c9d5dd" />
    {model ? <Suspense fallback={null}><CustomBody model={model} /></Suspense> : <Body color={asset.color} closed={closed} brightness={brightness} material={material} />}
  </group>;
}
