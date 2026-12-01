import { useFrame } from "@react-three/fiber";
import { useMemo, useRef } from "react";
import * as THREE from "three";
import type { CircuitAssembly } from "@/labs/types";
import { circuitSampleIndex, type UploadedCircuit } from "@/lib/sim/uploadedCircuit";

function WireFlow({ wire, circuit, time, report }: { wire: CircuitAssembly["wires"][number]; circuit: UploadedCircuit; time: number; report: boolean }) {
  const path = useMemo(() => {
    const curve = new THREE.CurvePath<THREE.Vector3>();
    const points = wire.points.map(point => new THREE.Vector3(...point));
    for (let i = 1; i < points.length; i++) curve.add(new THREE.LineCurve3(points[i - 1]!, points[i]!));
    return curve;
  }, [wire.points]);
  const [componentId, terminal] = wire.from.split(":") as [string, "p" | "n"];
  const trace = useMemo(() => {
    const sign = terminal === "n" ? 1 : -1;
    const currents = circuit.samples.map(sample => sign * (sample.branchCurrentsAmps[componentId] ?? 0));
    const peak = Math.max(...currents.map(Math.abs));
    const integral = [0];
    for (let i = 1; i < currents.length; i++) {
      const dt = circuit.samples[i]!.timeSeconds - circuit.samples[i - 1]!.timeSeconds;
      integral.push(integral[i - 1]! + (currents[i - 1]! + currents[i]!) * dt / 2);
    }
    return { currents, peak, integral };
  }, [circuit, componentId, terminal]);
  const particles = useRef<(THREE.Mesh | null)[]>([]);
  const count = Math.max(2, Math.round(path.getLength() * 4));

  useFrame(({ gl }) => {
    const index = circuitSampleIndex(circuit, time);
    const amps = trace.currents[index] ?? 0;
    const active = trace.peak > 1e-10 && Math.abs(amps) > 1e-10;
    const duration = circuit.samples.at(-1)!.timeSeconds;
    // Integrating the measured sign over the solved samples makes a seek
    // deterministic and keeps a paused frame still.
    const travel = active ? (trace.integral[index] ?? 0) / (trace.peak * duration * path.getLength()) * 3.2 : 0;
    if (report) {
      gl.domElement.dataset.currentDirection = active ? amps > 0 ? "forward" : "reverse" : "zero";
      gl.domElement.dataset.currentMarkers = active ? String(count) : "0";
      gl.domElement.dataset.flowSampleTime = circuit.samples[index]?.timeSeconds.toFixed(7) ?? "";
    }
    for (let i = 0; i < particles.current.length; i++) {
      const particle = particles.current[i];
      if (!particle) continue;
      particle.visible = active;
      const phase = travel + i / count;
      if (particle.visible) particle.position.copy(path.getPoint(phase - Math.floor(phase)));
    }
  });

  return <group>
    <mesh>
      <tubeGeometry args={[path, 48, .016, 6, false]} />
      <meshStandardMaterial color="#b97f51" roughness={.43} metalness={.3} />
    </mesh>
    {Array.from({ length: count }, (_, index) => <mesh key={index} visible={false} ref={mesh => { particles.current[index] = mesh; }}>
      <sphereGeometry args={[.031, 10, 8]} />
      <meshBasicMaterial color="#ffe779" />
    </mesh>)}
  </group>;
}

export function CircuitFlow({ assembly, circuit, time }: { assembly: CircuitAssembly; circuit: UploadedCircuit; time: number }) {
  return <group name="validated-current-flow">
    {assembly.wires.map((wire, index) => <WireFlow key={wire.id} wire={wire} circuit={circuit} time={time} report={index === 0} />)}
  </group>;
}
