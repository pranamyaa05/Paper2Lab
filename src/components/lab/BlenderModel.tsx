import { useGLTF } from "@react-three/drei";
import { useFrame } from "@react-three/fiber";
import { useContext, useEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import { PartRegistry } from "@/components/three/Highlight";
import type { LabSpec, ParamValues } from "@/labs/types";

interface BlenderModelProps {
  spec: LabSpec;
  values: ParamValues;
  highlight: string | null;
  onSelect?: (id: string) => void;
}

/**
 * Renders high-fidelity, separated-component 3D models generated via Blender 5.3 MCP.
 * Runs 60 FPS interactive WebGL scientific kinematics for both geometric and organic models.
 */
export function BlenderModel({ spec, values, highlight, onSelect }: BlenderModelProps) {
  const { modelUrl, parts, title, subject } = spec;
  if (!modelUrl) return null;

  const gltf = useGLTF(modelUrl);
  const registry = useContext(PartRegistry);

  // Deep clone and auto-fit NIH/OpenStax/curated GLB scenes into a uniform ~3.8-unit centered stage
  const scene = useMemo(() => {
    const cloned = gltf.scene.clone(true);
    cloned.traverse((obj) => {
      if ((obj as THREE.Mesh).isMesh) {
        const mesh = obj as THREE.Mesh;
        mesh.material = Array.isArray(mesh.material)
          ? mesh.material.map((m) => m.clone())
          : mesh.material.clone();
      }
    });
    cloned.updateMatrixWorld(true);
    const box = new THREE.Box3().setFromObject(cloned);
    if (!box.isEmpty()) {
      const size = box.getSize(new THREE.Vector3());
      const center = box.getCenter(new THREE.Vector3());
      const maxDim = Math.max(size.x, size.y, size.z, 0.001);
      if (maxDim < 1.8 || maxDim > 5.5 || center.length() > 0.7) {
        const s = 3.8 / maxDim;
        cloned.scale.multiplyScalar(s);
        cloned.position.set(-center.x * s, -center.y * s, -center.z * s);
        cloned.updateMatrixWorld(true);
      }
    }
    return cloned;
  }, [gltf.scene]);

  // Map of part ID to mesh objects (supports 1:1 mesh IDs as well as NIH educational_group member arrays)
  const partMap = useMemo(() => {
    const map = new Map<string, THREE.Mesh[]>();

    scene.traverse((obj) => {
      if ((obj as THREE.Mesh).isMesh) {
        const mesh = obj as THREE.Mesh;
        const nameLower = mesh.name.toLowerCase();
        const stripped = nameLower.replace(/^obj_/, "").replace(/_mesh$/, "");

        const matchedParts = parts.filter((p) => {
          const pid = p.id.toLowerCase();
          if (
            p.members?.some((m) => {
              const ml = m.toLowerCase();
              return ml === nameLower || ml === stripped;
            })
          ) {
            return true;
          }
          return (
            nameLower === pid ||
            stripped === pid ||
            nameLower.includes(pid) ||
            pid.includes(stripped) ||
            pid.includes(nameLower)
          );
        });

        if (matchedParts.length > 0) {
          for (const p of matchedParts) {
            if (!map.has(p.id)) map.set(p.id, []);
            map.get(p.id)!.push(mesh);
          }
          return;
        }

        // Common biological/mechanical aliases fallback
        let aliasId: string | undefined;
        if (nameLower.includes("bob")) aliasId = parts.find((p) => p.id.toLowerCase().includes("bob"))?.id;
        else if (nameLower.includes("rod")) aliasId = parts.find((p) => p.id.toLowerCase().includes("rod"))?.id;
        else if (nameLower.includes("mount")) aliasId = parts.find((p) => p.id.toLowerCase().includes("mount"))?.id;
        else if (nameLower.includes("wall")) aliasId = parts.find((p) => p.id.toLowerCase().includes("wall"))?.id;
        else if (nameLower.includes("nuc")) aliasId = parts.find((p) => p.id.toLowerCase().includes("nuc"))?.id;
        else if (nameLower.includes("vac")) aliasId = parts.find((p) => p.id.toLowerCase().includes("vac"))?.id;

        const finalId = aliasId || mesh.name;
        if (!map.has(finalId)) map.set(finalId, []);
        map.get(finalId)!.push(mesh);
      }
    });
    return map;
  }, [scene, parts]);

  // Register each part's meshes in the camera focus highlight registry
  useEffect(() => {
    if (!registry) return;
    partMap.forEach((meshes, partId) => {
      if (meshes.length > 0) {
        const set = registry.get(partId) ?? new Set();
        meshes.forEach((m) => set.add(m));
        registry.set(partId, set);
      }
    });
    return () => {
      partMap.forEach((meshes, partId) => {
        const set = registry.get(partId);
        if (set) meshes.forEach((m) => set.delete(m));
      });
    };
  }, [registry, partMap]);

  // Highlight effect
  useEffect(() => {
    partMap.forEach((meshes, partId) => {
      const isHighlighted = highlight && (partId === highlight || partId.toLowerCase().includes(highlight.toLowerCase()));
      meshes.forEach((mesh) => {
        if (mesh.material && !Array.isArray(mesh.material)) {
          const mat = mesh.material as THREE.MeshStandardMaterial;
          if (mat.emissive) {
            if (isHighlighted) {
              mat.emissive.set("#38bdf8");
              mat.emissiveIntensity = 0.6;
            } else {
              mat.emissive.set("#000000");
              mat.emissiveIntensity = 0;
            }
          }
        }
      });
    });
  }, [highlight, partMap]);

  // Kinematic animation references
  const swingGroup = useRef<THREE.Group>(null);
  const isPendulum = useMemo(
    () => title.toLowerCase().includes("pendulum") || parts.some((p) => p.id.toLowerCase().includes("bob")),
    [title, parts]
  );
  const isCell = useMemo(
    () => (title.toLowerCase().includes("cell") || subject === "biology") && partMap.has("vacuole"),
    [title, subject, partMap]
  );

  // Group swinging parts under a pivot
  useEffect(() => {
    if (isPendulum && swingGroup.current) {
      const group = swingGroup.current;
      group.clear();

      // Find rod and bob meshes and move them into the swinging group
      partMap.forEach((meshes, partId) => {
        const idLower = partId.toLowerCase();
        if (idLower.includes("bob") || idLower.includes("rod") || idLower.includes("mass")) {
          meshes.forEach((m) => {
            if (m.parent !== group) {
              m.position.y -= 1.9;
              group.add(m);
            }
          });
        }
      });
    }
  }, [isPendulum, partMap]);

  // 60 FPS Scientific Kinematics Loop
  useFrame((state) => {
    const t = state.clock.elapsedTime;

    if (isPendulum && swingGroup.current) {
      // Harmonic pendulum motion: theta(t) = theta0 * cos(omega * t)
      const deg = values.angle ?? values.theta ?? 45;
      const length = values.length ?? values.L ?? 1.0;
      const g = values.gravity ?? values.g ?? 9.81;
      const omega = Math.sqrt(Math.max(0.1, g / Math.max(0.2, length)));
      const amplitudeRad = (deg * Math.PI) / 180;
      // Planar swing on Z axis
      swingGroup.current.rotation.z = amplitudeRad * Math.sin(omega * t);
    }

    if (isCell) {
      // Dynamic organic turgor respiration
      const vacMeshes = partMap.get("vacuole") || [];
      const turgor = values.turgor ?? values.energy ?? 50;
      const pulse = 1.0 + Math.sin(t * 1.8) * 0.04 * (turgor / 50);
      vacMeshes.forEach((m) => m.scale.set(0.9 * pulse, 1.1 * pulse, 0.8 * pulse));
    }
  });

  return (
    <group position={[0, -0.3, 0]}>
      {/* Static/Ceiling base elements */}
      <primitive
        object={scene}
        onClick={(e: { stopPropagation: () => void; object: THREE.Object3D }) => {
          e.stopPropagation();
          const mesh = e.object as THREE.Mesh;
          // Prefer more specific (smaller group) part IDs when multiple groups contain the clicked mesh
          const hits = [...partMap.entries()]
            .filter(([, meshes]) => meshes.includes(mesh))
            .sort((a, b) => a[1].length - b[1].length);
          if (hits[0]) onSelect?.(hits[0][0]);
        }}
        onPointerOver={() => {
          document.body.style.cursor = "pointer";
        }}
        onPointerOut={() => {
          document.body.style.cursor = "default";
        }}
      />

      {/* Dynamic swinging kinematic assembly for pendulums */}
      {isPendulum && (
        <group ref={swingGroup} position={[0, 1.9, 0]} />
      )}
    </group>
  );
}
