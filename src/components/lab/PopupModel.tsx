import { useFrame } from "@react-three/fiber";
import { useEffect, useMemo, useRef, type MutableRefObject } from "react";
import * as THREE from "three";
import { mergeVertices } from "three/addons/utils/BufferGeometryUtils.js";
import { Part, glow } from "@/components/three/Highlight";
import { reliefRegions, traceReliefOutlines, type Outline } from "@/lib/analyze/relief";
import type { Segmentation } from "@/lib/analyze/segment";

export const POPUP_WIDTH = 5.2;

function smooth(t: number) {
  const value = THREE.MathUtils.clamp(t, 0, 1);
  return value * value * (3 - 2 * value);
}

function roundedLoop(loop: Outline["outer"], width: number, pageDepth: number, w: number, h: number) {
  let points = loop.map(([x, y]) => new THREE.Vector2((x / w - 0.5) * width, (0.5 - y / h) * pageDepth));
  // Round corners using neighboring pixel edges, keeping each curve close to the original mask.
  // A weighted average softens short staircase runs before rounding their corners.
  points = points.map((point, i, ring) => {
    const previous = ring[(i + ring.length - 1) % ring.length]!;
    const next = ring[(i + 1) % ring.length]!;
    return point.clone().multiplyScalar(0.5).addScaledVector(previous, 0.25).addScaledVector(next, 0.25);
  });
  for (let pass = 0; pass < 2; pass++) {
    points = points.flatMap((point, i, ring) => {
      const next = ring[(i + 1) % ring.length]!;
      return [point.clone().lerp(next, 0.25), point.clone().lerp(next, 0.75)];
    });
  }
  return points.filter((point, i, ring) => {
    const previous = ring[(i + ring.length - 1) % ring.length]!;
    const next = ring[(i + 1) % ring.length]!;
    return Math.abs((point.x - previous.x) * (next.y - point.y) - (point.y - previous.y) * (next.x - point.x)) > 1e-9;
  });
}

function buildRelief(seg: Segmentation, pageDepth: number) {
  const regions = reliefRegions(seg);
  const outlines = traceReliefOutlines(seg, new Set(regions.map((region) => region.index)));
  return regions.flatMap((region, i) => {
    const contours = outlines.get(region.index);
    if (!contours?.length) return [];
    const path = (loop: Outline["outer"]) => roundedLoop(loop, POPUP_WIDTH, pageDepth, seg.w, seg.h);
    const shapes = contours.map(({ outer, holes }) => {
      const shape = new THREE.Shape(path(outer));
      shape.holes = holes.map((hole) => new THREE.Path(path(hole)));
      return shape;
    });
    const height = 0.09 + Math.sqrt(region.area) * 0.30;
    const bevelSize = Math.min(0.8 * Math.min(POPUP_WIDTH / seg.w, pageDepth / seg.h), height * 0.30);
    const shoulder = height * 0.40;
    const raw = new THREE.ExtrudeGeometry(shapes, {
      depth: height - 2 * shoulder,
      bevelThickness: shoulder,
      bevelSize,
      bevelOffset: -bevelSize,
      bevelSegments: 5,
    });
    const position = raw.getAttribute("position");
    const uv = raw.getAttribute("uv");
    for (let v = 0; v < position.count; v++) {
      uv.setXY(v, 0.5 + position.getX(v) / POPUP_WIDTH, 0.5 + position.getY(v) / pageDepth);
    }
    raw.rotateX(-Math.PI / 2);
    raw.translate(0, shoulder, 0);
    raw.deleteAttribute("normal");
    const geometry = mergeVertices(raw);
    raw.dispose();
    geometry.computeVertexNormals();
    const color = new THREE.Color(region.color).lerp(new THREE.Color("#f2f8ed"), 0.18);
    const [x, y] = region.centroid;
    const label: [number, number] = [(x - 0.5) * POPUP_WIDTH, (y - 0.5) * pageDepth];
    return [{ region, geometry, height, color, label, delay: Math.hypot(x - 0.5, y - 0.5), level: Math.min(3.5, Math.sqrt(i + 1)) }];
  });
}

export function PopupModel({
  seg, aspect, imageUrl, progress, explode = 0.25, depth = 1, spin = false, highlight, onSelect, names,
}: {
  names?: Record<string, string> | undefined;
  seg: Segmentation;
  aspect: number;
  imageUrl: string;
  progress: MutableRefObject<number>;
  explode?: number;
  depth?: number;
  spin?: boolean;
  highlight: string | null;
  onSelect?: ((id: string) => void) | undefined;
}) {
  const pageDepth = POPUP_WIDTH / aspect;
  const root = useRef<THREE.Group>(null);
  const raised = useRef(new Map<number, THREE.Group>());
  const parts = useMemo(() => buildRelief(seg, pageDepth), [seg, pageDepth]);
  useEffect(() => () => parts.forEach(({ geometry }) => geometry.dispose()), [parts]);

  const texture = useMemo(() => {
    const map = new THREE.TextureLoader().load(imageUrl);
    map.colorSpace = THREE.SRGBColorSpace;
    map.anisotropy = 4;
    return map;
  }, [imageUrl]);
  useEffect(() => () => texture.dispose(), [texture]);

  useFrame((_, delta) => {
    if (spin && root.current) root.current.rotation.y += Math.min(delta, 0.05) * 0.4;
    for (const part of parts) {
      const group = raised.current.get(part.region.index);
      if (!group) continue;
      const rise = smooth(progress.current * 1.8 - part.delay * 0.8);
      group.visible = rise > 0.001;
      group.position.y = 0.008 + rise * explode * 0.075 * part.level;
      group.scale.y = Math.max(0.005, rise * depth);
    }
  });

  return (
    <group ref={root}>
      <mesh rotation-x={-Math.PI / 2}>
        <planeGeometry args={[POPUP_WIDTH, pageDepth]} />
        <meshStandardMaterial map={texture} roughness={0.9} />
      </mesh>
      <mesh position={[0, -0.035, 0]}>
        <boxGeometry args={[POPUP_WIDTH + 0.1, 0.06, pageDepth + 0.1]} />
        <meshStandardMaterial color="#fbf7ec" roughness={0.95} />
      </mesh>
      {parts.map(({ region, geometry, height, color, label }) => {
        const id = `region-${region.index}`;
        const active = highlight === id;
        return (
          <group key={id} ref={(group) => {
            if (group) raised.current.set(region.index, group);
            else raised.current.delete(region.index);
          }}>
            <Part id={id} active={active} label={names?.[id] ?? region.name} labelPosition={[label[0], height + 0.16, label[1]]} onSelect={onSelect}>
              <mesh geometry={geometry}>
                <meshBasicMaterial attach="material-0" map={texture} toneMapped={false}
                  color={highlight && !active ? "#dce8e3" : "#ffffff"} />
                <meshPhysicalMaterial attach="material-1" color={color} roughness={0.48} clearcoat={0.23}
                  emissive={color} emissiveIntensity={glow(active) * 0.35} />
              </mesh>
            </Part>
          </group>
        );
      })}
    </group>
  );
}
