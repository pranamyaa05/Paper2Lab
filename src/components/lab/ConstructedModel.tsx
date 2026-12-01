import { useFrame, useLoader } from "@react-three/fiber";
import { useEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { Part } from "@/components/three/Highlight";
import { safeCompile } from "@/lib/expr";
import type { ParamValues, PartMotionSpec, PartSpec } from "@/labs/types";

const AXIS = { x: 0, y: 1, z: 2 } as const;

/** Moves one part about its own pivot, driven by validated formulas over the sliders and time. */
function Mover({ motion, values, children }: { motion: PartMotionSpec; values: ParamValues; children: React.ReactNode }) {
  const group = useRef<THREE.Group>(null);
  const speed = useMemo(() => safeCompile(motion.speed, 1), [motion.speed]);
  const amp = useMemo(() => safeCompile(motion.amplitude, 0.3), [motion.amplitude]);
  const valuesRef = useRef(values);
  valuesRef.current = values;
  const angle = useRef(0);
  const pivot = motion.pivot ?? [0, 0, 0];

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
export function ConstructedModel({ url, parts, values, highlight, onSelect }: {
  url: string;
  parts: PartSpec[];
  values: ParamValues;
  highlight: string | null;
  onSelect: (id: string) => void;
}) {
  const gltf = useLoader(GLTFLoader, url);
  const meshes = useMemo(() => {
    gltf.scene.updateMatrixWorld(true);
    const result: { mesh: THREE.Mesh; part: PartSpec; label: [number, number, number] }[] = [];
    gltf.scene.traverse((object) => {
      if (!(object instanceof THREE.Mesh)) return;
      const part = parts.find((candidate) => candidate.id === (object.userData.partId ?? object.name));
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
      result.push({ mesh, part, label: [center.x, bounds.max.y + 0.18, center.z] });
    });
    return result;
  }, [gltf, parts]);

  useEffect(() => () => {
    meshes.forEach(({ mesh }) => {
      const materials = Array.isArray(mesh.material) ? mesh.material : [mesh.material];
      materials.forEach((material) => material.dispose());
    });
  }, [meshes]);

  useEffect(() => {
    for (const { mesh, part } of meshes) {
      const materials = Array.isArray(mesh.material) ? mesh.material : [mesh.material];
      for (const material of materials) {
        if (material instanceof THREE.MeshStandardMaterial) {
          material.emissive.set(part.color ?? "#a9c6f7");
          material.emissiveIntensity = highlight === part.id ? 0.3 : 0;
        }
      }
    }
  }, [meshes, highlight]);

  return <>{meshes.map(({ mesh, part, label }) => (
    <Part key={part.id} id={part.id} label={part.name} active={highlight === part.id} labelPosition={label} onSelect={onSelect}>
      {part.motion ? <Mover motion={part.motion} values={values}><primitive object={mesh} /></Mover> : <primitive object={mesh} />}
    </Part>
  ))}</>;
}
