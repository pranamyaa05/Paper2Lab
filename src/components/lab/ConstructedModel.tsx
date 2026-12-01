import { useFrame, useLoader } from "@react-three/fiber";
import { useEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { Part, PartLabel } from "@/components/three/Highlight";
import { safeCompile } from "@/lib/expr";
import type { CircuitAssembly, ParamValues, PartMotionSpec, PartSpec } from "@/labs/types";
import type { CircuitComponent } from "@/lib/sim/circuitGraph";
import type { UploadedCircuit } from "@/lib/sim/uploadedCircuit";
import { CircuitPart, locatePartTerminals, wireIslands, type ComponentBinding, type PartTerminals, type WireIsland } from "./CircuitParts";
import { isReplaceableComponent } from "@/lib/sim/circuitGraph";
import { CircuitFlow } from "./CircuitFlow";
import { useSimulationFrame } from "./SimulationClock";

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
function Mover({ motion, values, children }: { motion: PartMotionSpec; values: ParamValues; children: React.ReactNode }) {
  const group = useRef<THREE.Group>(null);
  const speed = useMemo(() => safeCompile(motion.speed, 1), [motion.speed]);
  const amp = useMemo(() => safeCompile(motion.amplitude, 0.3), [motion.amplitude]);
  const valuesRef = useRef(values);
  valuesRef.current = values;
  const angle = useRef(0);
  const previousTime = useRef(0);
  const pivot = motion.pivot ?? [0, 0, 0];

  useSimulationFrame((t, delta) => {
    const g = group.current;
    if (!g) return;
    if (t < previousTime.current) angle.current = 0;
    previousTime.current = t;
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
      case "spin":
        angle.current += sp * Math.min(delta, 0.05);
        g.rotation[motion.axis] = angle.current;
        break;
      case "oscillate":
        g.rotation[motion.axis] = a * Math.sin(sp * t);
        break;
      case "slide":
        g.position.setComponent(i, pivot[i]! + a * Math.sin(sp * t));
        break;
      case "pulse":
        g.scale.setScalar(1 + Math.abs(a) * 0.5 * (1 + Math.sin(sp * t)));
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

/** Display server-built solids through the same picking, bubbles and camera registry as the sample labs. */
export function ConstructedModel({ url, parts, values, highlight, onSelect, circuit, visible, assemblyRevision, onAssemblyFrame }: {
  url: string;
  parts: PartSpec[];
  values: ParamValues;
  highlight: string | null;
  onSelect: (id: string) => void;
  circuit?: CircuitComposition;
  visible: boolean;
  assemblyRevision?: string | undefined;
  onAssemblyFrame?: ((revision: string) => void) | undefined;
}) {
  const gltf = useLoader(GLTFLoader, url);
  const sourceParts = circuit?.originalParts ?? parts;
  const meshes = useMemo(() => {
    gltf.scene.updateMatrixWorld(true);
    const result: { mesh: THREE.Mesh; part: PartSpec; label: [number, number, number] }[] = [];
    gltf.scene.traverse((object) => {
      if (!(object instanceof THREE.Mesh)) return;
      const part = sourceParts.find((candidate) => candidate.id === (object.userData.partId ?? object.name));
      if (!part) return;
      const mesh = object.clone();
      const materials = Array.isArray(object.material) ? object.material : [object.material];
      const cloned = materials.map((material) => material.clone());
      mesh.material = Array.isArray(object.material) ? cloned : cloned[0]!;
      mesh.matrix.copy(object.matrixWorld);
      mesh.matrixAutoUpdate = false;
      mesh.updateMatrixWorld(true);
      const bounds = new THREE.Box3().setFromObject(mesh);
      const center = bounds.getCenter(new THREE.Vector3());
      // A moving part is re-based on its pivot so rotations turn about the axle, not the model centre.
      const pivot = part.motion?.pivot;
      if (pivot) {
        mesh.matrix.premultiply(new THREE.Matrix4().makeTranslation(-pivot[0], -pivot[1], -pivot[2]));
        mesh.updateMatrixWorld(true);
      }
      const anchor = object.userData.labelPosition;
      const label: [number, number, number] = Array.isArray(anchor) && anchor.length === 3 && anchor.every(Number.isFinite)
        ? [anchor[0], anchor[1], anchor[2]]
        : [center.x, bounds.max.y + 0.18, center.z];
      result.push({ mesh, part, label });
    });
    return result;
  }, [gltf, sourceParts]);

  const componentIds = circuit?.components.map(component => component.id).join(":");
  const assembly = circuit?.assembly;
  const wireGroups = useMemo<Map<THREE.Mesh, WireIsland[]>>(() => componentIds && !assembly ? new Map(meshes.flatMap(({ mesh, part }, index) =>
    /^(?:connecting )?wires?(?:\s+\d+)?$/i.test(part.name.trim()) && !part.motion && !Array.isArray(mesh.material)
      ? [[mesh, wireIslands(mesh, String(index))] as const] : [])) : new Map(), [meshes, componentIds, assembly]);
  const bindings = useMemo(() => {
    const found = new Map<string, ComponentBinding>();
    if (!componentIds) return found;
    if (assembly && !assembly.wires.every(wire => meshes.some(({ part, mesh }) => part.id === wire.id &&
      mesh.userData.wireFrom === wire.from && mesh.userData.wireTo === wire.to))) return found;
    for (const id of componentIds.split(":")) {
      const hits = meshes.filter(({ part }) => part.id === id);
      if (hits.length !== 1 || hits[0]!.part.motion) continue;
      if (assembly && hits[0]!.mesh.userData.componentType !== assembly.components.find(part => part.id === id)?.type) continue;
      const p = assembly?.terminals[`${id}:p`], n = assembly?.terminals[`${id}:n`];
      const binding = p && n ? { terminals: [p, n] as PartTerminals, suppressedWires: [] }
        : locatePartTerminals(hits[0]!.mesh, [...wireGroups.values()].flat());
      if (binding) found.set(id, binding);
    }
    return found;
  }, [meshes, componentIds, wireGroups, assembly]);
  const wireEdits = useMemo(() => {
    const suppressed = new Set([...circuit?.replacements.keys() ?? []].flatMap(id => bindings.get(id)?.suppressedWires ?? []));
    const updates = new Map<THREE.Mesh, THREE.Mesh>();
    if (!suppressed.size) return updates;
    for (const [wire, islands] of wireGroups) {
      if (!islands.some(island => suppressed.has(island.key))) continue;
      const mesh = wire.clone();
      mesh.geometry = wire.geometry.clone();
      mesh.geometry.setIndex(islands.filter(island => !suppressed.has(island.key)).flatMap(island => island.indices));
      updates.set(wire, mesh);
    }
    return updates;
  }, [circuit?.replacements, bindings, wireGroups]);
  useEffect(() => () => wireEdits.forEach(mesh => mesh.geometry.dispose()), [wireEdits]);
  const onBindings = circuit?.onBindings;
  useEffect(() => {
    onBindings?.(new Map([...bindings].map(([id, binding]) => [id, binding.terminals])));
  }, [onBindings, bindings]);

  const modelRoot = useRef<THREE.Group>(null);
  const lastRendered = useRef(-1);
  const paintedAssembly = useRef<string | undefined>(undefined);
  useFrame(({ gl }) => {
    if (visible && modelRoot.current && assemblyRevision && paintedAssembly.current !== assemblyRevision &&
        meshes.length === parts.length && new Set(meshes.map(({ part }) => part.id)).size === parts.length) {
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
    const revision = circuit.revision;
    lastRendered.current = revision;
    // The frame callback runs before Three draws. Acknowledge after that frame.
    requestAnimationFrame(() => circuit.onRendered(revision, visibleParts.join(",")));
  });

  useEffect(() => () => {
    meshes.forEach(({ mesh }) => {
      const materials = Array.isArray(mesh.material) ? mesh.material : [mesh.material];
      materials.forEach((material) => material.dispose());
    });
  }, [meshes]);

  const flow = !!(circuit?.flow && assembly);
  useEffect(() => {
    for (const { mesh, part } of meshes) {
      const materials = Array.isArray(mesh.material) ? mesh.material : [mesh.material];
      for (const material of materials) {
        if (material instanceof THREE.MeshStandardMaterial) {
          material.emissive.set(part.color ?? "#a9c6f7");
          material.emissiveIntensity = highlight === part.id ? 0.3 : 0;
          if (assembly?.wires.some(wire => wire.id === part.id)) {
            material.transparent = flow;
            material.opacity = flow ? .28 : 1;
            material.depthWrite = !flow;
            material.needsUpdate = true;
          }
        }
      }
    }
  }, [meshes, highlight, assembly, flow]);

  return <group ref={modelRoot}>{meshes.map(({ mesh, part, label }, index) => {
    const parentId = mesh.userData.decorates;
    if (typeof parentId === "string" && circuit?.replacements.has(parentId)) return null;
    const updated = parts.find(candidate => candidate.id === part.id) ?? part;
    const replacement = circuit?.replacements.get(part.id);
    const terminals = bindings.get(part.id)?.terminals;
    const displayedMesh = wireEdits.get(mesh) ?? mesh;
    const active = highlight === part.id;
    const pivot = part.motion?.pivot ?? [0, 0, 0];
    return (
      <Part key={`${part.id}-${index}`} id={part.id} label={updated.name} active={active} labelPosition={part.motion ? null : label} onSelect={onSelect}>
        {replacement && isReplaceableComponent(replacement.type) && terminals
          ? <CircuitPart id={part.id} type={replacement.type} terminals={terminals} active={active}
              closed={replacement.type === "switch" && replacement.parameters.closed} model={circuit?.run?.componentAssets?.[part.id]?.model} />
          : part.motion ? <Mover motion={part.motion} values={values}>
            <primitive object={displayedMesh} />
            {active && <PartLabel label={updated.name} position={[label[0] - pivot[0], label[1] - pivot[1], label[2] - pivot[2]]} />}
          </Mover> : <primitive object={displayedMesh} />}
      </Part>
    );
  })}{flow && assembly && circuit && <CircuitFlow assembly={assembly} circuit={circuit.run} time={circuit.time} />}</group>;
}
