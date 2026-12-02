import { useFrame, useLoader } from "@react-three/fiber";
import { useEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { Part, PartLabel } from "@/components/three/Highlight";
import { safeCompile } from "@/lib/expr";
import type { CircuitAssembly, ParamValues, PartKind, PartMotionSpec, PartSpec } from "@/labs/types";
import { isReplaceableComponent, type CircuitComponent } from "@/lib/sim/circuitGraph";
import { circuitSampleIndex, type UploadedCircuit } from "@/lib/sim/uploadedCircuit";
import { CircuitPart, locatePartTerminals, wireIslands, type ComponentBinding, type PartTerminals, type WireIsland } from "./CircuitParts";
import { CircuitFlow } from "./CircuitFlow";

export interface CircuitComposition {
  originalParts: PartSpec[];
  components: readonly CircuitComponent[];
  replacements: ReadonlyMap<string, CircuitComponent>;
  revision: number;
  visible: boolean;
  assembly?: CircuitAssembly | undefined;
  run: UploadedCircuit;
  flow: boolean;
  time: number;
  onBindings: (bindings: ReadonlyMap<string, PartTerminals>) => void;
  onRendered: (revision: number, rendered: string) => void;
}

const AXIS = { x: 0, y: 1, z: 2 } as const;

/** Moves one part about its own pivot, driven by validated formulas over the sliders and time. */
function Mover({
  motion,
  values,
  pivotOffset,
  isFlame,
  orbitNormal,
  children,
}: {
  motion: PartMotionSpec;
  values: ParamValues;
  pivotOffset?: [number, number, number];
  isFlame?: boolean;
  orbitNormal?: THREE.Vector3;
  children: React.ReactNode;
}) {
  const group = useRef<THREE.Group>(null);
  const speed = useMemo(() => safeCompile(motion.speed, 1), [motion.speed]);
  const amp = useMemo(() => safeCompile(motion.amplitude, 0.3), [motion.amplitude]);
  const valuesRef = useRef(values);
  valuesRef.current = values;
  const angle = useRef(0);
  const qTmp = useMemo(() => new THREE.Quaternion(), []);
  const basePivot = motion.pivot ?? [0, 0, 0];
  const pivot: [number, number, number] = pivotOffset
    ? [basePivot[0] - pivotOffset[0], basePivot[1] - pivotOffset[1], basePivot[2] - pivotOffset[2]]
    : basePivot;

  useFrame((state, delta) => {
    const g = group.current;
    if (!g) return;
    const t = state.clock.elapsedTime;
    const vars = { ...valuesRef.current, t };
    const sp = speed(vars);
    const a = amp(vars);
    const i = AXIS[motion.axis];
    g.position.set(...pivot);
    g.rotation.set(0, 0, 0);
    g.scale.setScalar(1);
    switch (motion.type) {
      case "rotate":
        g.rotation[motion.axis] = a;
        break;
      case "orbit":
      case "spin":
        angle.current += sp * Math.min(delta, 0.05);
        if (orbitNormal) {
          qTmp.setFromAxisAngle(orbitNormal, angle.current);
          g.quaternion.copy(qTmp);
        } else {
          g.rotation[motion.axis] = angle.current;
        }
        break;
      case "oscillate":
        g.rotation[motion.axis] = Math.abs(sp) < 1e-6 ? a : a * Math.sin(sp * t);
        break;
      case "slide":
        g.position.setComponent(i, pivot[i]! + (Math.abs(sp) < 1e-6 ? a : a * Math.sin(sp * t)));
        break;
      case "pulse":
        if (isFlame) {
          const f = 0.5 + 0.5 * Math.sin(sp * t * 3.2);
          g.scale.set(1 + Math.abs(a) * 0.15 * f, 1 + Math.abs(a) * 0.45 * f, 1 + Math.abs(a) * 0.15 * f);
        } else {
          g.scale.setScalar(1 + Math.abs(a) * 0.5 * (1 + Math.sin(sp * t)));
        }
        break;
      case "flow": {
        const span = Math.max(0.1, Math.abs(a));
        g.position.setComponent(i, pivot[i]! + ((((sp * t) % span) + span) % span) - span / 2);
        break;
      }
    }
  });

  return <group ref={group} position={pivot}>{children}</group>;
}

/** Sculpted 3-layer teardrop Bunsen burner flame with organic licking and sway around its fixed nozzle base. */
function FlameEffect({
  base,
  height,
  motion,
  values,
  highlight,
}: {
  base: [number, number, number];
  height: number;
  motion?: PartMotionSpec | undefined;
  values: ParamValues;
  highlight: boolean;
}) {
  const outerRef = useRef<THREE.Mesh>(null);
  const midRef = useRef<THREE.Mesh>(null);
  const coreRef = useRef<THREE.Mesh>(null);
  const speed = useMemo(() => safeCompile(motion?.speed, 1.1), [motion?.speed]);
  const amp = useMemo(() => safeCompile(motion?.amplitude, 0.35), [motion?.amplitude]);
  const valuesRef = useRef(values);
  valuesRef.current = values;

  const h = Math.max(0.32, Math.min(0.68, height || 0.45));
  const profile = useMemo(() => {
    const pts: THREE.Vector2[] = [];
    const segs = 14;
    for (let i = 0; i <= segs; i++) {
      const u = i / segs;
      const rad = Math.max(0.002, Math.sin(u * Math.PI) * (1.28 - 0.85 * u) * 0.28 * h);
      pts.push(new THREE.Vector2(rad, u * h));
    }
    return pts;
  }, [h]);
  const geom = useMemo(() => new THREE.LatheGeometry(profile, 20), [profile]);
  useEffect(() => () => geom.dispose(), [geom]);

  useFrame((state) => {
    const t = state.clock.elapsedTime;
    const vars = { ...valuesRef.current, t };
    const sp = Math.max(0.25, Math.min(4.5, Math.abs(speed(vars))));
    const intensity = Math.max(0.15, Math.min(1.8, 0.75 + Math.abs(amp(vars))));
    const w1 = Math.sin(t * sp * 6.4);
    const w2 = Math.cos(t * sp * 11.2);
    const w3 = Math.sin(t * sp * 16.5 + 1.1);
    const stretch = (1 + 0.22 * w1 + 0.1 * w2) * (0.85 + 0.22 * intensity);
    const leanZ = 0.08 * w1 + 0.04 * w3;
    const leanX = 0.06 * w2;

    if (outerRef.current) {
      outerRef.current.scale.set(1.0 - 0.08 * w1, stretch, 1.0 - 0.08 * w1);
      outerRef.current.rotation.set(leanZ, 0, leanX);
    }
    if (midRef.current) {
      midRef.current.scale.set(0.72, 0.78 * stretch, 0.72);
      midRef.current.rotation.set(leanZ * 0.85, 0, leanX * 0.85);
    }
    if (coreRef.current) {
      coreRef.current.scale.set(0.42, 0.44 * (1 + 0.1 * w2), 0.42);
      coreRef.current.rotation.set(leanZ * 0.4, 0, leanX * 0.4);
    }
  });

  return (
    <group position={base}>
      <mesh ref={outerRef} geometry={geom}>
        <meshStandardMaterial
          color="#ff7a00"
          emissive="#ff6a00"
          emissiveIntensity={highlight ? 2.4 : 1.7}
          roughness={0.18}
          transparent
          opacity={0.58}
          depthWrite={false}
          toneMapped={false}
        />
      </mesh>
      <mesh ref={midRef} geometry={geom}>
        <meshStandardMaterial
          color="#fde047"
          emissive="#f59e0b"
          emissiveIntensity={highlight ? 2.8 : 2.1}
          roughness={0.15}
          transparent
          opacity={0.86}
          depthWrite={false}
          toneMapped={false}
        />
      </mesh>
      <mesh ref={coreRef} geometry={geom}>
        <meshStandardMaterial
          color="#38bdf8"
          emissive="#0ea5e9"
          emissiveIntensity={2.6}
          roughness={0.1}
          transparent
          opacity={0.94}
          toneMapped={false}
        />
      </mesh>
    </group>
  );
}

/** Animated holes (h+, coral) and electrons (e-, cyan) drifting inside translucent p-n junction semiconductor blocks. */
function PNJunctionCarriers({
  pBounds,
  nBounds,
  values,
}: {
  pBounds: THREE.Box3;
  nBounds: THREE.Box3;
  values: ParamValues;
}) {
  const holeRefs = useRef<(THREE.Mesh | null)[]>([]);
  const elecRefs = useRef<(THREE.Mesh | null)[]>([]);
  const valuesRef = useRef(values);
  valuesRef.current = values;

  const { leftBox, rightBox, holeSwapped } = useMemo(() => {
    const pc = pBounds.getCenter(new THREE.Vector3());
    const nc = nBounds.getCenter(new THREE.Vector3());
    const combined = pBounds.clone().union(nBounds);
    return {
      leftBox: combined,
      rightBox: combined,
      holeSwapped: pc.x > nc.x,
    };
  }, [pBounds, nBounds]);

  const count = 12;
  const seeds = useMemo(
    () =>
      Array.from({ length: count }, (_, i) => ({
        phase: (i * 0.381966) % 1,
        yf: ((i * 37) % 100) / 100 - 0.5,
        zf: ((i * 61) % 100) / 100 - 0.5,
      })),
    [],
  );

  useFrame((state) => {
    const t = state.clock.elapsedTime;
    const vals = valuesRef.current;
    const rawBias =
      vals.voltage ?? vals.bias ?? vals.forward_bias ?? vals.applied_voltage ?? vals.potential ?? vals.bias_voltage ?? 1;
    const polarity = vals.reverse_bias ? -1 : vals.polarity ?? 1;
    const bias = rawBias * polarity;

    const min = leftBox.min;
    const max = rightBox.max;
    const sx = Math.max(0.4, max.x - min.x);
    const sy = Math.max(0.2, (max.y - min.y) * 0.72);
    const sz = Math.max(0.2, (max.z - min.z) * 0.72);
    const cy = (min.y + max.y) * 0.5;
    const cz = (min.z + max.z) * 0.5;
    const pDir = holeSwapped ? -1 : 1; // direction from P toward N

    const forward = bias > 0.15;
    const reverse = bias < -0.15;
    const rate = forward ? Math.min(2.4, 0.35 + bias * 0.35) : 0.18;

    for (let i = 0; i < count; i++) {
      const s = seeds[i]!;
      const hMesh = holeRefs.current[i];
      const eMesh = elecRefs.current[i];
      const prog = (t * rate + s.phase) % 1;
      const jitter = Math.sin(t * 2.5 + i) * 0.04;

      if (hMesh) {
        let u: number;
        if (forward) u = 0.08 + prog * 0.76;
        else if (reverse) u = 0.06 + (0.22 + 0.06 * Math.sin(t * 2 + i)) * ((i % 3) / 2);
        else u = 0.08 + 0.36 * s.phase + jitter;
        const x = holeSwapped ? max.x - u * sx : min.x + u * sx;
        hMesh.position.set(x, cy + s.yf * sy + jitter * pDir, cz + s.zf * sz);
      }
      if (eMesh) {
        let u: number;
        if (forward) u = 0.08 + prog * 0.76;
        else if (reverse) u = 0.06 + (0.22 + 0.06 * Math.cos(t * 2 + i)) * ((i % 3) / 2);
        else u = 0.08 + 0.36 * s.phase - jitter;
        const x = holeSwapped ? min.x + u * sx : max.x - u * sx;
        eMesh.position.set(x, cy - s.yf * sy - jitter * pDir, cz - s.zf * sz);
      }
    }
  });

  return (
    <group name="pn-junction-carriers">
      {seeds.map((_, i) => (
        <mesh key={`h-${i}`} ref={(el) => void (holeRefs.current[i] = el)}>
          <sphereGeometry args={[0.048, 12, 12]} />
          <meshStandardMaterial color="#fb7185" emissive="#f43f5e" emissiveIntensity={1.1} roughness={0.2} />
        </mesh>
      ))}
      {seeds.map((_, i) => (
        <mesh key={`e-${i}`} ref={(el) => void (elecRefs.current[i] = el)}>
          <sphereGeometry args={[0.042, 12, 12]} />
          <meshStandardMaterial color="#38bdf8" emissive="#0ea5e9" emissiveIntensity={1.2} roughness={0.2} />
        </mesh>
      ))}
    </group>
  );
}

/** Rising spherical bubbles matching ElectrolysisModel aesthetics for bubble/gas parts. */
function BubbleStream({
  bounds,
  color,
  motion,
  values,
}: {
  bounds: THREE.Box3;
  color: string;
  motion?: PartMotionSpec | undefined;
  values: ParamValues;
}) {
  const count = 14;
  const refs = useRef<(THREE.Mesh | null)[]>([]);
  const speed = useMemo(() => safeCompile(motion?.speed, 0.8), [motion?.speed]);
  const valuesRef = useRef(values);
  valuesRef.current = values;
  const center = useMemo(() => bounds.getCenter(new THREE.Vector3()), [bounds]);
  const size = useMemo(() => bounds.getSize(new THREE.Vector3()), [bounds]);
  const seeds = useMemo(
    () =>
      Array.from({ length: count }, (_, i) => ({
        phase: (i * 0.618) % 1,
        dx: Math.sin(i * 2.4) * Math.min(0.16, Math.max(0.05, size.x * 0.35)),
        dz: Math.cos(i * 1.7) * Math.min(0.16, Math.max(0.05, size.z * 0.35)),
        r: 0.028 + (i % 3) * 0.01,
      })),
    [size.x, size.z],
  );

  useFrame((state) => {
    const vars = { ...valuesRef.current, t: state.clock.elapsedTime };
    const sp = Math.max(0.2, Math.min(4, Math.abs(speed(vars))));
    const height = Math.max(0.55, size.y);
    const y0 = center.y - height * 0.45;
    for (let i = 0; i < count; i++) {
      const m = refs.current[i];
      const s = seeds[i]!;
      if (!m) continue;
      const u = (state.clock.elapsedTime * 0.42 * sp + s.phase) % 1;
      m.position.set(center.x + s.dx, y0 + u * height, center.z + s.dz);
      m.scale.setScalar(0.8 + 0.35 * Math.sin(u * Math.PI));
    }
  });

  return (
    <group>
      {seeds.map((s, i) => (
        <mesh key={i} ref={(el) => void (refs.current[i] = el)}>
          <sphereGeometry args={[s.r, 12, 12]} />
          <meshStandardMaterial color={color || "#e0f2fe"} emissive="#bae6fd" emissiveIntensity={0.45} transparent opacity={0.78} roughness={0.15} />
        </mesh>
      ))}
    </group>
  );
}

function samplePolyline(points: THREE.Vector3[], u: number): THREE.Vector3 {
  if (points.length === 0) return new THREE.Vector3();
  if (points.length === 1) return points[0]!.clone();
  const lengths: number[] = [];
  let total = 0;
  for (let i = 0; i < points.length - 1; i++) {
    const d = points[i]!.distanceTo(points[i + 1]!);
    lengths.push(d);
    total += d;
  }
  if (total < 1e-5) return points[0]!.clone();
  const target = THREE.MathUtils.clamp(u, 0, 1) * total;
  let acc = 0;
  for (let i = 0; i < lengths.length; i++) {
    const len = lengths[i]!;
    if (acc + len >= target || i === lengths.length - 1) {
      const local = len > 1e-6 ? (target - acc) / len : 0;
      return points[i]!.clone().lerp(points[i + 1]!, THREE.MathUtils.clamp(local, 0, 1));
    }
    acc += len;
  }
  return points[points.length - 1]!.clone();
}

/** Animated glowing photon / field pulse stream traveling along a ray or field path at 60 FPS. */
function PhotonStream({
  points,
  color,
  kind,
  motion,
  values,
}: {
  points: THREE.Vector3[];
  color: string;
  kind: "ray" | "field";
  motion?: PartMotionSpec | undefined;
  values: ParamValues;
}) {
  const count = kind === "ray" ? 4 : 3;
  const refs = useRef<(THREE.Mesh | null)[]>([]);
  const speed = useMemo(() => safeCompile(motion?.speed, 0.75), [motion?.speed]);
  const phase = useRef(0);
  const valuesRef = useRef(values);
  valuesRef.current = values;

  useFrame((state, delta) => {
    if (points.length < 2) return;
    const vars = { ...valuesRef.current, t: state.clock.elapsedTime };
    const sp = Math.max(0.15, Math.min(8, Math.abs(speed(vars))));
    phase.current = (phase.current + sp * Math.min(delta, 0.05) * 0.45) % 1;
    for (let i = 0; i < count; i++) {
      const m = refs.current[i];
      if (!m) continue;
      const u = (phase.current + i / count) % 1;
      const pos = samplePolyline(points, u);
      m.position.copy(pos);
      const fade = Math.sin(u * Math.PI);
      m.scale.setScalar(0.75 + 0.55 * fade);
    }
  });

  if (points.length < 2) return null;
  const radius = kind === "ray" ? 0.042 : 0.034;

  return (
    <group>
      {Array.from({ length: count }, (_, i) => (
        <mesh key={i} ref={(el) => void (refs.current[i] = el)}>
          <sphereGeometry args={[radius, 12, 12]} />
          <meshStandardMaterial
            color="#ffffff"
            emissive={color}
            emissiveIntensity={kind === "ray" ? 2.4 : 1.5}
            roughness={0.1}
            toneMapped={false}
          />
        </mesh>
      ))}
    </group>
  );
}

function inferPathPoints(mesh: THREE.Mesh, waypoints?: [number, number, number][]): THREE.Vector3[] {
  if (waypoints && waypoints.length >= 2) {
    return waypoints.map((w) => new THREE.Vector3(w[0], w[1], w[2]));
  }
  const box = new THREE.Box3().setFromObject(mesh);
  if (box.isEmpty()) return [];
  const size = box.getSize(new THREE.Vector3());
  const center = box.getCenter(new THREE.Vector3());
  const axis = size.x >= size.y && size.x >= size.z ? 0 : size.y >= size.z ? 1 : 2;
  const a = center.clone().setComponent(axis, box.min.getComponent(axis));
  const b = center.clone().setComponent(axis, box.max.getComponent(axis));
  return a.distanceTo(b) > 0.05 ? [a, b] : [];
}

function inferVisualKind(part: PartSpec, initialKind: PartKind, matOpacity: number): PartKind {
  if (initialKind === "ray" || initialKind === "field" || initialKind === "glass" || initialKind === "liquid") {
    return initialKind;
  }
  const text = `${part.id} ${part.name}`.toLowerCase();
  if (
    !/(spray|gray|array|xray)/i.test(text) &&
    /(incident_ray|refracted_ray|reflected_ray|emergent_ray|focal_ray|optical_ray|light_ray|laser_beam|light_beam|ray_\d|_ray\b|beam)/i.test(text)
  ) {
    return "ray";
  }
  if (
    /(p[-_\s]?type|n[-_\s]?type|p[-_\s]?region|n[-_\s]?region|p[-_\s]?block|n[-_\s]?block|depletion|semiconductor)/i.test(text)
  ) {
    return "glass";
  }
  if (
    !/(wool|cork|stopper|stand|clamp|burner|flame|metal|sample|handle|base|resistor|switch)/i.test(text) &&
    (/(boiling_tube|test_tube|delivery_tube|trough|beaker|flask|funnel|lens|prism|glass_tube|jar|cylinder_glass|bulb|lamp|globe|tube)/i.test(text) ||
      matOpacity < 0.55)
  ) {
    return "glass";
  }
  if (!/(wool|soaked|tube|trough|beaker)/i.test(text) && /(water|solution|acid|alkali|electrolyte|liquid)/i.test(text)) {
    return "liquid";
  }
  return initialKind;
}

function styleMaterialForKind(
  material: THREE.Material,
  kind: PartKind,
  partColor: string,
  baseEmissive: number,
  isFlame = false,
): THREE.Material {
  if (!(material instanceof THREE.MeshStandardMaterial)) return material;
  if (isFlame) {
    material.color.set(partColor || "#fbbf24");
    material.emissive.set("#ff8c1a");
    material.emissiveIntensity = 1.5;
    material.roughness = 0.2;
    material.transparent = true;
    material.opacity = 0.88;
    return material;
  }
  if (kind === "glass") {
    // Use clean WebGL alpha blending (no transmission render-target pass, which turns opaque over alpha:true Canvas)
    material.color.set(partColor === "#ffffff" ? "#dff1ff" : partColor);
    material.roughness = 0.08;
    material.metalness = 0.04;
    material.transparent = true;
    material.opacity = Math.min(material.opacity < 0.98 ? material.opacity : 0.28, 0.34);
    material.depthWrite = false;
    material.side = THREE.DoubleSide;
    material.emissive.set(partColor);
    material.emissiveIntensity = baseEmissive;
    return material;
  }
  if (kind === "liquid") {
    material.roughness = 0.14;
    material.transparent = true;
    material.opacity = Math.min(material.opacity < 0.98 ? material.opacity : 0.55, 0.62);
    material.depthWrite = false;
    material.side = THREE.DoubleSide;
    return material;
  }
  if (kind === "ray") {
    material.color.set(partColor);
    material.emissive.set(partColor);
    material.emissiveIntensity = 1.6;
    material.transparent = true;
    material.opacity = 0.36;
    material.depthWrite = false;
    material.toneMapped = false;
    return material;
  }
  if (kind === "field") {
    material.emissive.set(partColor);
    material.emissiveIntensity = 0.8;
    material.transparent = true;
    material.opacity = 0.55;
    material.depthWrite = false;
    return material;
  }
  return material;
}

/** Estimate unit normal of a ring/orbital mesh via PCA/bounding-box thinnest axis so electrons orbit strictly in the ring plane. */
function inferRingNormal(mesh: THREE.Mesh): THREE.Vector3 {
  const pos = mesh.geometry.getAttribute("position");
  if (!pos || pos.count < 6) return new THREE.Vector3(0, 0, 1);
  const v = new THREE.Vector3();
  const min = new THREE.Vector3(Infinity, Infinity, Infinity);
  const max = new THREE.Vector3(-Infinity, -Infinity, -Infinity);
  const mat = mesh.matrix;
  for (let i = 0; i < pos.count; i += Math.max(1, Math.floor(pos.count / 90))) {
    v.fromBufferAttribute(pos, i).applyMatrix4(mat);
    min.min(v);
    max.max(v);
  }
  const size = max.clone().sub(min);
  if (size.z <= size.x && size.z <= size.y) return new THREE.Vector3(0, 0, 1);
  if (size.y <= size.x && size.y <= size.z) return new THREE.Vector3(0, 1, 0);
  return new THREE.Vector3(1, 0, 0);
}

/** Display server-built solids through the same picking, bubbles, circuits, carriers, and photons as sample labs. */
export function ConstructedModel({
  url,
  parts,
  values,
  highlight,
  onSelect,
  circuit,
  visible = true,
  assemblyRevision,
  onAssemblyFrame,
}: {
  url: string;
  parts: PartSpec[];
  values: ParamValues;
  highlight: string | null;
  onSelect: (id: string) => void;
  circuit?: CircuitComposition;
  visible?: boolean;
  assemblyRevision?: string | undefined;
  onAssemblyFrame?: ((revision: string) => void) | undefined;
}) {
  const gltf = useLoader(GLTFLoader, url);
  const sourceParts = circuit?.originalParts ?? parts;
  const { meshes, orbitalNormal, pBlockBounds, nBlockBounds } = useMemo(() => {
    gltf.scene.updateMatrixWorld(true);
    const byId = new Map(sourceParts.map((p) => [p.id, p]));
    const resolveRootPivot = (part: PartSpec): [number, number, number] | undefined => {
      if (part.motion?.pivot && part.kind !== "ray" && part.kind !== "field") return part.motion.pivot;
      let cur = part.attached_to ? byId.get(part.attached_to) : undefined;
      const seen = new Set<string>([part.id]);
      while (cur && !seen.has(cur.id)) {
        seen.add(cur.id);
        if (cur.motion?.pivot && cur.kind !== "ray" && cur.kind !== "field") return cur.motion.pivot;
        cur = cur.attached_to ? byId.get(cur.attached_to) : undefined;
      }
      return undefined;
    };

    const result: {
      mesh: THREE.Mesh;
      part: PartSpec;
      kind: PartKind;
      isFlame: boolean;
      isBubble: boolean;
      isBulb: boolean;
      isElectron: boolean;
      bounds: THREE.Box3;
      center: THREE.Vector3;
      flameBase: [number, number, number];
      flameHeight: number;
      pathPoints: THREE.Vector3[];
      label: [number, number, number];
      parentId?: string;
    }[] = [];

    let burnerTop: [number, number, number] | null = null;
    let nucleusCenter: THREE.Vector3 | null = null;
    let ringNormal: THREE.Vector3 | undefined;
    let pBox: THREE.Box3 | null = null;
    let nBox: THREE.Box3 | null = null;

    gltf.scene.traverse((object) => {
      if (!(object instanceof THREE.Mesh)) return;
      const pid = (object.userData.partId ?? object.name.replace(/\.\d+$/, "")).toLowerCase();
      const b = new THREE.Box3().setFromObject(object);
      if (b.isEmpty()) return;
      const c = b.getCenter(new THREE.Vector3());
      if (/(bunsen|burner|spirit_lamp)/i.test(pid) && !/flame|fire/i.test(pid)) {
        burnerTop = [c.x, b.max.y, c.z];
      }
      if (/nucleus/i.test(pid)) nucleusCenter = c.clone();
      if (/(orbit|orbital|shell)/i.test(pid) && !/electron/i.test(pid)) {
        const tmp = object.clone();
        tmp.matrix.copy(object.matrixWorld);
        ringNormal = inferRingNormal(tmp);
      }
      if (/(^|_)p[-_]?type|p[-_]?region|p[-_]?block/i.test(pid)) pBox = pBox ? pBox.union(b) : b.clone();
      if (/(^|_)n[-_]?type|n[-_]?region|n[-_]?block/i.test(pid)) nBox = nBox ? nBox.union(b) : b.clone();
    });

    gltf.scene.traverse((object) => {
      if (!(object instanceof THREE.Mesh)) return;
      // Blender post-processing embeds static p2l_photon_* spheres for .blend; live R3F renders reactive PhotonStreams.
      if (object.name.startsWith("p2l_photon_") || object.userData.partKind === "photon") return;
      const pid = object.userData.partId ?? object.name.replace(/\.\d+$/, "");
      const part = byId.get(pid);
      if (!part) return;
      const rawKind: PartKind = (part.kind ?? object.userData.partKind ?? "solid") as PartKind;
      const color = part.color ?? "#a9c6f7";

      const mesh = object.clone();
      const materials = Array.isArray(object.material) ? object.material : [object.material];
      const baseOpacity = (materials[0] instanceof THREE.MeshStandardMaterial ? materials[0].opacity : 1) ?? 1;
      const kind = object.userData.analyticRotation === true ? "solid" : inferVisualKind(part, rawKind, baseOpacity);
      const labelText = `${part.id} ${part.name}`.toLowerCase();
      const isStaticApparatus =
        /(bunsen_burner|burner_stand|burner_base|spirit_lamp|retort_stand|ring_stand|tripod|clamp|bosshead)/i.test(labelText) &&
        !/flame/i.test(labelText);
      const isFlame = /(flame|fire)/i.test(labelText) && !/(stand|base|body|nozzle|burner_stand|burner_base|bunsen_burner)/i.test(labelText);
      const isBubble = /(bubble|bubbles|hydrogen_gas|h2_gas)/i.test(labelText);
      const isBulb = /(light_?bulb|\bbulb\b|\blamp\b)/i.test(labelText);
      const isElectron = /\belectrons?\b/i.test(labelText);
      const cloned = materials.map((material) => styleMaterialForKind(material.clone(), kind, color, 0, isFlame));
      mesh.material = Array.isArray(object.material) ? cloned : cloned[0]!;
      mesh.matrix.copy(object.matrixWorld);
      mesh.matrixAutoUpdate = false;
      mesh.updateMatrixWorld(true);
      const bounds = new THREE.Box3().setFromObject(mesh);
      const center = bounds.getCenter(new THREE.Vector3());
      const pathPoints = kind === "ray" || kind === "field" ? inferPathPoints(mesh, part.waypoints) : [];

      const flameHeight = Math.max(0.32, bounds.max.y - bounds.min.y);
      const flameBase: [number, number, number] = burnerTop ?? [center.x, bounds.min.y, center.z];

      let effectivePart = part;
      if (isStaticApparatus && part.motion) {
        effectivePart = { ...part, motion: undefined };
      } else if (isElectron && !part.motion) {
        // Ensure Bohr atomic model electrons continuously orbit around the nucleus in the orbital plane!
        const piv = nucleusCenter ?? new THREE.Vector3(0, 0, 0);
        effectivePart = {
          ...part,
          motion: { type: "orbit", axis: "z", pivot: [piv.x, piv.y, piv.z], speed: "atomic_number ? 0.65 + atomic_number * 0.2 : 1.4", amplitude: 1 },
        };
      } else if (part.motion?.type === "pulse" && !bounds.isEmpty() && !isFlame) {
        effectivePart = { ...part, motion: { ...part.motion, pivot: [center.x, center.y, center.z] } };
      }

      const pivot = effectivePart.motion?.pivot ?? resolveRootPivot(part);
      if (pivot && kind !== "ray" && kind !== "field" && !isFlame && (effectivePart.motion || part.attached_to)) {
        mesh.matrix.premultiply(new THREE.Matrix4().makeTranslation(-pivot[0], -pivot[1], -pivot[2]));
        mesh.updateMatrixWorld(true);
      }
      const parentId =
        kind !== "ray" && kind !== "field" && !isFlame && part.attached_to && byId.get(part.attached_to)?.motion && !isStaticApparatus
          ? part.attached_to
          : undefined;
      result.push({
        mesh,
        part: effectivePart,
        kind,
        isFlame,
        isBubble,
        isBulb,
        isElectron,
        bounds,
        center,
        flameBase,
        flameHeight,
        pathPoints,
        label: [isFlame ? flameBase[0] : center.x, (isFlame ? flameBase[1] + flameHeight : bounds.max.y) + 0.18, isFlame ? flameBase[2] : center.z],
        parentId,
      });
    });
    return { meshes: result, orbitalNormal: ringNormal, pBlockBounds: pBox, nBlockBounds: nBox };
  }, [gltf, sourceParts]);

  const assembly = circuit?.assembly;
  const componentIds = useMemo(() => new Set(circuit?.components.map((c) => c.id) ?? []), [circuit?.components]);
  const wireGroups = useMemo(() => {
    const groups = new Map<THREE.Mesh, WireIsland[]>();
    if (!circuit || !componentIds.size) return groups;
    for (const { mesh, part } of meshes) {
      if (!componentIds.has(part.id) && !assembly?.wires.some((w) => w.id === part.id)) {
        groups.set(mesh, wireIslands(mesh, part.id));
      }
    }
    return groups;
  }, [circuit, componentIds, assembly?.wires, meshes]);

  const bindings = useMemo(() => {
    const found = new Map<string, ComponentBinding>();
    if (!componentIds.size) return found;
    if (assembly) {
      for (const id of componentIds) {
        const p = assembly.terminals[`${id}:p`];
        const n = assembly.terminals[`${id}:n`];
        if (p && n) found.set(id, { terminals: [p, n], suppressedWires: [] });
      }
      return found;
    }
    const wires = [...wireGroups.values()].flat();
    for (const { mesh, part } of meshes) {
      if (!componentIds.has(part.id)) continue;
      const b = locatePartTerminals(mesh, wires);
      if (b) found.set(part.id, b);
    }
    return found;
  }, [meshes, componentIds, wireGroups, assembly]);

  const wireEdits = useMemo(() => {
    const activeCircuitIds = new Set([
      ...(circuit?.replacements.keys() ?? []),
      ...(circuit?.components.filter((c) => c.type === "switch" || c.type === "bulb").map((c) => c.id) ?? []),
    ]);
    const suppressed = new Set([...activeCircuitIds].flatMap((id) => bindings.get(id)?.suppressedWires ?? []));
    const updates = new Map<THREE.Mesh, THREE.Mesh>();
    if (!suppressed.size) return updates;
    for (const [wire, islands] of wireGroups) {
      if (!islands.some((island) => suppressed.has(island.key))) continue;
      const cloned = wire.clone();
      cloned.geometry = wire.geometry.clone();
      cloned.geometry.setIndex(islands.filter((island) => !suppressed.has(island.key)).flatMap((island) => island.indices));
      updates.set(wire, cloned);
    }
    return updates;
  }, [circuit?.replacements, circuit?.components, bindings, wireGroups]);

  useEffect(() => () => wireEdits.forEach((m) => m.geometry.dispose()), [wireEdits]);
  const onBindings = circuit?.onBindings;
  useEffect(() => {
    onBindings?.(new Map([...bindings].map(([id, b]) => [id, b.terminals])));
  }, [onBindings, bindings]);

  const modelRoot = useRef<THREE.Group>(null);
  const lastRendered = useRef(-1);
  const paintedAssembly = useRef<string | undefined>(undefined);
  useFrame(({ gl }) => {
    if (
      visible &&
      modelRoot.current &&
      assemblyRevision &&
      paintedAssembly.current !== assemblyRevision &&
      meshes.length === parts.length &&
      new Set(meshes.map(({ part }) => part.id)).size === parts.length
    ) {
      paintedAssembly.current = assemblyRevision;
      gl.domElement.dataset.assemblyRevision = assemblyRevision;
      requestAnimationFrame(() => onAssemblyFrame?.(assemblyRevision));
    }
    if (!circuit?.visible || lastRendered.current === circuit.revision || !modelRoot.current) return;
    const visibleParts: string[] = [];
    for (const [id, component] of circuit.replacements) {
      const replacement = modelRoot.current.getObjectByName(`circuit-${id}-${component.type}`);
      if (!replacement || replacement.children.length === 0) return;
      if (circuit.run?.componentAssets?.[id] && !replacement.getObjectByName("generated-component-body")) return;
      visibleParts.push(`${id}:${component.type}`);
    }
    const rev = circuit.revision;
    lastRendered.current = rev;
    requestAnimationFrame(() => circuit.onRendered(rev, visibleParts.join(",")));
  });

  useEffect(() => () => {
    meshes.forEach(({ mesh }) => {
      const materials = Array.isArray(mesh.material) ? mesh.material : [mesh.material];
      materials.forEach((material) => material.dispose());
    });
  }, [meshes]);

  const flow = !!(circuit?.flow && assembly);
  useEffect(() => {
    for (const { mesh, part, kind } of meshes) {
      const materials = Array.isArray(mesh.material) ? mesh.material : [mesh.material];
      for (const material of materials) {
        if (material instanceof THREE.MeshStandardMaterial) {
          if (kind === "ray") {
            material.emissive.set(part.color ?? "#a9c6f7");
            material.emissiveIntensity = highlight === part.id ? 2.4 : 1.6;
          } else if (kind === "field") {
            material.emissive.set(part.color ?? "#a9c6f7");
            material.emissiveIntensity = highlight === part.id ? 1.4 : 0.8;
          } else {
            material.emissive.set(part.color ?? "#a9c6f7");
            material.emissiveIntensity = highlight === part.id ? 0.35 : 0;
          }
          if (assembly?.wires.some((wire) => wire.id === part.id)) {
            material.transparent = flow;
            material.opacity = flow ? 0.28 : 1;
            material.depthWrite = !flow;
            material.needsUpdate = true;
          }
        }
      }
    }
  }, [meshes, highlight, assembly, flow]);

  // Compute live circuit current / bulb brightness if circuit solver is active
  const sample = circuit ? circuit.run.samples[Math.max(0, circuitSampleIndex(circuit.run, circuit.time))] : undefined;

  const topLevel = useMemo(() => meshes.filter((m) => !m.parentId), [meshes]);
  const childrenByParent = useMemo(() => {
    const map = new Map<string, typeof meshes>();
    for (const item of meshes) {
      if (!item.parentId) continue;
      const arr = map.get(item.parentId) ?? [];
      arr.push(item);
      map.set(item.parentId, arr);
    }
    return map;
  }, [meshes]);

  const genericSwitchOn = (values.switch ?? values.closed ?? values.circuit_closed ?? 1) >= 0.5 && (values.voltage ?? 5) !== 0;

  const renderItem = (item: (typeof meshes)[number], parentPivot?: [number, number, number]): React.ReactNode => {
    const { mesh, part, kind, isFlame, isBubble, isBulb, isElectron, bounds, center, flameBase, flameHeight, pathPoints, label } = item;
    const isStream = kind === "ray" || kind === "field";
    const attached = childrenByParent.get(part.id) ?? [];
    const updated = parts.find((c) => c.id === part.id) ?? part;

    const liveComp = circuit?.replacements.get(part.id) ?? circuit?.components.find((c) => (c.type === "switch" || c.type === "bulb") && c.id === part.id);
    const terminals = bindings.get(part.id)?.terminals;
    const displayedMesh = wireEdits.get(mesh) ?? mesh;
    const active = highlight === part.id;

    if (liveComp && isReplaceableComponent(liveComp.type) && terminals) {
      const power = sample?.branchPowersWatts[part.id] ?? 0;
      const brightness = liveComp.type === "bulb" ? Math.min(1, Math.sqrt(Math.max(0, power)) / 1.25) : 0;
      return (
        <Part key={part.id} id={part.id} label={updated.name} active={active} labelPosition={label} onSelect={onSelect}>
          <CircuitPart
            id={part.id}
            type={liveComp.type}
            terminals={terminals}
            active={active}
            closed={liveComp.type === "switch" && liveComp.parameters.closed}
            brightness={brightness}
            model={circuit?.run?.componentAssets?.[part.id]?.model}
          />
        </Part>
      );
    }

    const inner = (
      <>
        <Part id={part.id} label={updated.name} active={active} labelPosition={part.motion ? null : label}
          onSelect={onSelect} pickThrough={event => {
            const material = event.object instanceof THREE.Mesh ? event.object.material : undefined;
            if (!(Array.isArray(material) ? material : [material]).some(item => item?.transparent && item.opacity < .65)) return false;
            return event.intersections.some(hit => {
              for (let object: THREE.Object3D | null = hit.object; object; object = object.parent) {
                if (object.userData.componentType === "switch") return true;
              }
              return false;
            });
          }}>
          {isBubble ? (
            <BubbleStream bounds={bounds} color={part.color ?? "#e0f2fe"} motion={part.motion} values={values} />
          ) : isFlame ? (
            <FlameEffect base={flameBase} height={flameHeight} motion={part.motion} values={values} highlight={active} />
          ) : (
            <primitive object={displayedMesh} />
          )}
          {isBulb && genericSwitchOn && (
            <group position={[center.x, center.y, center.z]}>
              <mesh>
                <sphereGeometry args={[Math.max(0.08, bounds.getSize(new THREE.Vector3()).length() * 0.22), 16, 16]} />
                <meshStandardMaterial color="#fef08a" emissive="#fde047" emissiveIntensity={2.8} transparent opacity={0.75} toneMapped={false} />
              </mesh>
              <pointLight color="#fde047" intensity={2.2} distance={3.5} decay={2} />
            </group>
          )}
          {isStream && !isBubble && !isFlame && (
            <PhotonStream points={pathPoints} color={part.color ?? "#fde047"} kind={kind} motion={part.motion} values={values} />
          )}
        </Part>
        {attached.map((child) => renderItem(child, !isStream ? part.motion?.pivot : parentPivot))}
      </>
    );

    if (!isStream && !isBubble && !isFlame && part.motion) {
      const piv = part.motion.pivot ?? [0, 0, 0];
      return (
        <Mover key={part.id} motion={part.motion} values={values} pivotOffset={parentPivot} orbitNormal={isElectron ? orbitalNormal : undefined}>
          {inner}
          {active && <PartLabel label={updated.name} position={[label[0] - piv[0], label[1] - piv[1], label[2] - piv[2]]} />}
        </Mover>
      );
    }
    return <group key={part.id}>{inner}</group>;
  };

  return (
    <group ref={modelRoot}>
      {topLevel.map((item) => renderItem(item))}
      {pBlockBounds && nBlockBounds && <PNJunctionCarriers pBounds={pBlockBounds} nBounds={nBlockBounds} values={values} />}
      {flow && assembly && circuit && <CircuitFlow assembly={assembly} circuit={circuit.run} time={circuit.time} />}
    </group>
  );
}
