import { useFrame, useLoader } from "@react-three/fiber";
import { Component, Suspense, useContext, useEffect, useMemo, useRef, type ReactNode } from "react";
import * as THREE from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { Part, PartRegistry, glow } from "@/components/three/Highlight";
import { mulberry } from "@/components/three/textures";
import { firesActionPotential } from "@/lib/sim/neuron";

const SOMA = new THREE.Vector3(-2.6, 0, 0);
const AXON_START = -1.6;
const AXON_END = 2.5;
const MYELIN_X = [-1.2, -0.42, 0.36, 1.14, 1.92];
const NODES = [AXON_START, -0.81, -0.03, 0.75, 1.53, 2.31, AXON_END];
const BULBS: [number, number, number][] = [
  [3.35, 0.55, 0.25],
  [3.45, 0.05, -0.35],
  [3.3, -0.5, 0.2],
  [3.15, 0.15, 0.55],
];
const POST = new THREE.Vector3(3.95, 0.62, 0.25);

const C = {
  cell: "#f6d79a",
  nucleus: "#e59a84",
  myelin: "#a8dcef",
  pulse: "#ff6fa8",
  post: "#f3c3d4",
};

function mapNeuronMeshToPartId(meshName: string): string {
  const n = meshName.toLowerCase();
  if (n.includes("dendrite")) return "dendrite";
  if (n.includes("hillock")) return "hillock";
  if (n.includes("myelin") || n.includes("cutawaylamella") || n.includes("schwann")) return "myelin";
  if (n.includes("axon") || n.includes("nodeofranvier")) return "axon";
  if (n.includes("terminal") || n.includes("bouton")) return "terminal";
  if (n.includes("postsynaptic") || n.includes("synap") || n.includes("receptor") || n.includes("vesicle")) return "synapse";
  return "soma";
}

class NeuronGlbErrorBoundary extends Component<
  { fallback: ReactNode; children: ReactNode },
  { failed: boolean }
> {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  render() {
    return this.state.failed ? this.props.fallback : this.props.children;
  }
}

function GlbNeuronModel({
  myelinated,
  stimulusMv,
  fireKey,
  highlight,
  onSelect,
}: {
  myelinated: boolean;
  stimulusMv: number;
  fireKey: number;
  highlight: string | null;
  onSelect?: ((id: string) => void) | undefined;
}) {
  const gltf = useLoader(GLTFLoader, "/models/neuron.glb");
  const registry = useContext(PartRegistry);
  const pulse = useRef<THREE.Mesh>(null);
  const state = useRef({ t: -1, release: -1 });
  const fires = firesActionPotential(stimulusMv);

  const { scene, partMap, axonRange } = useMemo(() => {
    const cloned = gltf.scene.clone(true);
    const map = new Map<string, THREE.Mesh[]>();
    cloned.traverse((obj) => {
      if ((obj as THREE.Mesh).isMesh) {
        const mesh = obj as THREE.Mesh;
        mesh.material = Array.isArray(mesh.material)
          ? mesh.material.map((m) => m.clone())
          : mesh.material.clone();
      }
    });
    cloned.updateMatrixWorld(true);
    const rawBox = new THREE.Box3().setFromObject(cloned);
    if (!rawBox.isEmpty()) {
      const size = rawBox.getSize(new THREE.Vector3());
      const center = rawBox.getCenter(new THREE.Vector3());
      const s = 6.2 / Math.max(size.x, size.y, size.z, 0.001);
      cloned.scale.multiplyScalar(s);
      cloned.position.set(-center.x * s, -center.y * s, -center.z * s);
      cloned.updateMatrixWorld(true);
    }
    const axonBox = new THREE.Box3();
    cloned.traverse((obj) => {
      if (!(obj as THREE.Mesh).isMesh) return;
      const mesh = obj as THREE.Mesh;
      const pid = mapNeuronMeshToPartId(mesh.name);
      const list = map.get(pid) ?? [];
      list.push(mesh);
      map.set(pid, list);
      if (pid === "axon") axonBox.expandByObject(mesh);
    });
    const fullBox = new THREE.Box3().setFromObject(cloned);
    const range: [number, number] = !axonBox.isEmpty()
      ? [axonBox.min.x, axonBox.max.x]
      : [fullBox.min.x * 0.4, fullBox.max.x * 0.6];
    return { scene: cloned, partMap: map, axonRange: range };
  }, [gltf.scene]);

  useEffect(() => {
    if (!registry) return;
    partMap.forEach((meshes, pid) => {
      const set = registry.get(pid) ?? new Set();
      meshes.forEach((m) => set.add(m));
      registry.set(pid, set);
    });
    return () => {
      partMap.forEach((meshes, pid) => {
        const set = registry.get(pid);
        if (set) meshes.forEach((m) => set.delete(m));
      });
    };
  }, [registry, partMap]);

  useEffect(() => {
    partMap.forEach((meshes, pid) => {
      const active = highlight === pid;
      meshes.forEach((mesh) => {
        if (pid === "myelin") mesh.visible = myelinated;
        const mats = Array.isArray(mesh.material) ? mesh.material : [mesh.material];
        for (const m of mats) {
          if (m instanceof THREE.MeshStandardMaterial) {
            m.emissive.set(active ? "#38bdf8" : "#000000");
            m.emissiveIntensity = active ? 0.55 : 0;
          }
        }
      });
    });
  }, [partMap, highlight, myelinated]);

  useEffect(() => {
    if (!fireKey) return;
    state.current.t = 0;
    state.current.release = -1;
  }, [fireKey]);

  useFrame((_, rawDelta) => {
    const dt = Math.min(rawDelta, 0.05);
    const st = state.current;
    if (st.t < 0) return;
    st.t += dt;
    if (!fires) {
      if (pulse.current) pulse.current.visible = false;
      if (st.t > 0.8) st.t = -1;
      return;
    }
    const dur = myelinated ? 0.85 : 2.1;
    const p = st.t / dur;
    if (pulse.current) {
      pulse.current.visible = p <= 1;
      pulse.current.position.set(THREE.MathUtils.lerp(axonRange[0], axonRange[1], Math.min(1, p)), 0, 0);
    }
    if (p >= 1) st.t = -1;
  });

  return (
    <group>
      <primitive
        object={scene}
        onClick={(e: { stopPropagation: () => void; object: THREE.Object3D }) => {
          e.stopPropagation();
          onSelect?.(mapNeuronMeshToPartId(e.object.name));
        }}
        onPointerOver={() => {
          document.body.style.cursor = "pointer";
        }}
        onPointerOut={() => {
          document.body.style.cursor = "default";
        }}
      />
      <mesh ref={pulse} visible={false}>
        <sphereGeometry args={[0.2, 20, 20]} />
        <meshStandardMaterial color={C.pulse} emissive={C.pulse} emissiveIntensity={1.6} transparent opacity={0.85} />
      </mesh>
    </group>
  );
}

function useTubes() {
  return useMemo(() => {
    const rnd = mulberry(7);
    const dendrites: THREE.TubeGeometry[] = [];
    const angles = [95, 125, 150, 175, 200, 228, 255, 60, 300];
    angles.forEach((deg) => {
      const a = (deg * Math.PI) / 180;
      const d = new THREE.Vector3(Math.cos(a), Math.sin(a), (rnd() - 0.5) * 0.8).normalize();
      const pts = [SOMA.clone().addScaledVector(d, 0.45)];
      let cur = pts[0]!.clone();
      for (let i = 0; i < 3; i++) {
        cur = cur.clone().addScaledVector(d, 0.42 + rnd() * 0.15).add(new THREE.Vector3((rnd() - 0.5) * 0.25, (rnd() - 0.5) * 0.25, (rnd() - 0.5) * 0.25));
        pts.push(cur);
      }
      dendrites.push(new THREE.TubeGeometry(new THREE.CatmullRomCurve3(pts), 16, 0.055, 6));
      const mid = pts[2]!;
      const side = d.clone().applyAxisAngle(new THREE.Vector3(0, 0, 1), rnd() > 0.5 ? 0.7 : -0.7);
      const b = [mid, mid.clone().addScaledVector(side, 0.35), mid.clone().addScaledVector(side, 0.65).add(new THREE.Vector3(0, 0, (rnd() - 0.5) * 0.3))];
      dendrites.push(new THREE.TubeGeometry(new THREE.CatmullRomCurve3(b), 10, 0.035, 6));
    });
    const terminals = BULBS.map((b) => {
      const end = new THREE.Vector3(...b);
      const mid = new THREE.Vector3(AXON_END + 0.35, end.y * 0.4, end.z * 0.4);
      return new THREE.TubeGeometry(new THREE.CatmullRomCurve3([new THREE.Vector3(AXON_END - 0.05, 0, 0), mid, end]), 12, 0.045, 6);
    });
    return { dendrites, terminals };
  }, []);
}

function ProceduralNeuron({
  myelinated,
  stimulusMv,
  fireKey,
  highlight,
  onSelect,
}: {
  myelinated: boolean;
  stimulusMv: number;
  fireKey: number;
  highlight: string | null;
  onSelect?: ((id: string) => void) | undefined;
}) {
  const tubes = useTubes();
  useEffect(() => () => [...tubes.dendrites, ...tubes.terminals].forEach((g) => g.dispose()), [tubes]);

  const pulse = useRef<THREE.Mesh>(null);
  const somaMat = useRef<THREE.MeshStandardMaterial>(null);
  const bulbMats = useRef<(THREE.MeshStandardMaterial | null)[]>([]);
  const transmitters = useRef<(THREE.Mesh | null)[]>([]);
  const state = useRef({ t: -1, release: -1, flicker: 0 });

  const fires = firesActionPotential(stimulusMv);

  useEffect(() => {
    if (!fireKey) return;
    state.current = { t: 0, release: -1, flicker: fires ? 0 : 1 };
  }, [fireKey, fires]);

  useFrame((_, rawDelta) => {
    const dt = Math.min(rawDelta, 0.05);
    const st = state.current;
    if (st.t >= 0) {
      st.t += dt;
      if (!fires) {
        st.flicker = Math.max(0, 1 - st.t * 1.4);
        if (st.t > 0.8) st.t = -1;
      } else {
        const dur = myelinated ? 0.72 : 2.1;
        const p = st.t / dur;
        if (pulse.current) {
          pulse.current.visible = p <= 1;
          if (myelinated) {
            const idx = Math.min(NODES.length - 1, Math.floor(p * NODES.length));
            const frac = p * NODES.length - idx;
            const x = NODES[idx]! + (frac < 0.35 ? 0 : (NODES[Math.min(NODES.length - 1, idx + 1)]! - NODES[idx]!) * ((frac - 0.35) / 0.65));
            pulse.current.position.set(x, 0, 0);
            pulse.current.scale.setScalar(1.15);
          } else {
            pulse.current.position.set(AXON_START + (AXON_END - AXON_START) * Math.min(1, p), 0, 0);
            pulse.current.scale.setScalar(1);
          }
        }
        if (p >= 1) {
          st.t = -1;
          st.release = 0;
        }
      }
    }
    if (somaMat.current) {
      const base = highlight === "soma" ? 0.55 : 0;
      const stim = st.t >= 0 && st.t < 0.35 ? 0.6 * (1 - st.t / 0.35) : st.flicker * 0.35 * (stimulusMv / 20);
      somaMat.current.emissiveIntensity = base + stim;
    }
    const rel = st.release;
    if (rel >= 0) st.release += dt;
    bulbMats.current.forEach((m) => {
      if (m) m.emissiveIntensity = (highlight === "terminal" ? 0.55 : 0) + (rel >= 0 && rel < 1.2 ? 0.9 * (1 - rel / 1.2) : 0);
    });
    transmitters.current.forEach((m, i) => {
      if (!m) return;
      if (rel < 0 || rel > 1.8) {
        m.visible = false;
        return;
      }
      m.visible = true;
      const u = Math.min(1, rel / 1.4);
      const from = BULBS[i % BULBS.length]!;
      m.position.set(
        THREE.MathUtils.lerp(from[0], POST.x - 0.14, u),
        THREE.MathUtils.lerp(from[1], POST.y + (i - 3) * 0.06, u),
        THREE.MathUtils.lerp(from[2], POST.z + Math.sin(i) * 0.05, u),
      );
    });
    if (rel > 2.2) st.release = -1;
  });

  const is = (id: string) => highlight === id;

  return (
    <group position={[-0.5, 0, 0]}>
      <Part id="dendrite" active={is("dendrite")} label="Dendrites" labelPosition={[-3.9, 1.3, 0]} onSelect={onSelect}>
        {tubes.dendrites.map((g, i) => (
          <mesh key={i} geometry={g}>
            <meshStandardMaterial color={C.cell} emissive={C.cell} emissiveIntensity={glow(is("dendrite"))} roughness={0.5} />
          </mesh>
        ))}
      </Part>
      <Part id="soma" active={is("soma")} label="Soma · nucleus" labelPosition={[-2.6, 0.95, 0]} onSelect={onSelect}>
        <mesh position={SOMA}>
          <sphereGeometry args={[0.62, 40, 40]} />
          <meshStandardMaterial ref={somaMat} color={C.cell} emissive="#ffd08a" transparent opacity={0.82} roughness={0.4} />
        </mesh>
        <mesh position={[-2.55, 0.05, 0.12]}>
          <sphereGeometry args={[0.26, 24, 24]} />
          <meshStandardMaterial color={C.nucleus} roughness={0.5} />
        </mesh>
      </Part>
      <Part id="hillock" active={is("hillock")} label="Axon hillock" labelPosition={[-1.85, -0.6, 0]} onSelect={onSelect}>
        <mesh position={[-1.8, 0, 0]} rotation-z={Math.PI / 2}>
          <cylinderGeometry args={[0.09, 0.3, 0.55, 20]} />
          <meshStandardMaterial color={C.cell} emissive={C.cell} emissiveIntensity={glow(is("hillock"))} roughness={0.5} />
        </mesh>
      </Part>
      <Part id="axon" active={is("axon")} label="Axon" labelPosition={[0.4, -0.55, 0]} onSelect={onSelect}>
        <mesh position={[(AXON_START + AXON_END) / 2, 0, 0]} rotation-z={Math.PI / 2}>
          <cylinderGeometry args={[0.085, 0.085, AXON_END - AXON_START, 16]} />
          <meshStandardMaterial color="#f1c47c" emissive={C.cell} emissiveIntensity={glow(is("axon"))} roughness={0.5} />
        </mesh>
      </Part>
      {myelinated && (
        <Part id="myelin" active={is("myelin")} label="Myelin sheath" labelPosition={[0.36, 0.6, 0]} onSelect={onSelect}>
          {MYELIN_X.map((x) => (
            <mesh key={x} position={[x, 0, 0]} rotation-z={Math.PI / 2}>
              <capsuleGeometry args={[0.2, 0.42, 8, 20]} />
              <meshStandardMaterial color={C.myelin} emissive={C.myelin} emissiveIntensity={glow(is("myelin"))} transparent opacity={0.92} roughness={0.25} />
            </mesh>
          ))}
        </Part>
      )}
      <Part id="terminal" active={is("terminal")} label="Axon terminals" labelPosition={[3.2, -0.9, 0]} onSelect={onSelect}>
        {tubes.terminals.map((g, i) => (
          <mesh key={i} geometry={g}>
            <meshStandardMaterial color={C.cell} roughness={0.5} />
          </mesh>
        ))}
        {BULBS.map((b, i) => (
          <mesh key={i} position={b}>
            <sphereGeometry args={[0.13, 20, 20]} />
            <meshStandardMaterial ref={(m) => void (bulbMats.current[i] = m)} color={C.cell} emissive="#ffb37a" roughness={0.4} />
          </mesh>
        ))}
      </Part>
      <Part id="synapse" active={is("synapse")} label="Synapse" labelPosition={[4.05, 1.15, 0.25]} onSelect={onSelect}>
        <mesh position={POST} scale={[0.35, 0.6, 0.6]}>
          <sphereGeometry args={[0.5, 24, 24]} />
          <meshStandardMaterial color={C.post} emissive={C.post} emissiveIntensity={glow(is("synapse"))} roughness={0.5} />
        </mesh>
        {Array.from({ length: 7 }, (_, i) => (
          <mesh key={i} ref={(m) => void (transmitters.current[i] = m)} visible={false}>
            <sphereGeometry args={[0.035, 10, 10]} />
            <meshStandardMaterial color="#5fb3d9" emissive="#5fb3d9" emissiveIntensity={0.6} />
          </mesh>
        ))}
      </Part>
      <mesh ref={pulse} visible={false}>
        <sphereGeometry args={[0.17, 20, 20]} />
        <meshStandardMaterial color={C.pulse} emissive={C.pulse} emissiveIntensity={1.4} transparent opacity={0.85} />
      </mesh>
    </group>
  );
}

export function NeuronModel(props: {
  myelinated: boolean;
  stimulusMv: number;
  fireKey: number;
  highlight: string | null;
  onSelect?: ((id: string) => void) | undefined;
}) {
  const fallback = <ProceduralNeuron {...props} />;
  return (
    <NeuronGlbErrorBoundary fallback={fallback}>
      <Suspense fallback={fallback}>
        <GlbNeuronModel {...props} />
      </Suspense>
    </NeuronGlbErrorBoundary>
  );
}
