import { createContext, useContext, useRef, type MutableRefObject } from "react";
import { useFrame } from "@react-three/fiber";

export const SimulationClock = createContext<MutableRefObject<number> | undefined>(undefined);

/** Lab models share the experiment playhead. Standalone previews keep their own clock. */
export function useSimulationFrame(draw: (seconds: number, delta: number) => void) {
  const clock = useContext(SimulationClock);
  const previous = useRef<number | undefined>(undefined);
  useFrame((state, delta) => {
    const seconds = clock?.current ?? state.clock.elapsedTime;
    const step = previous.current === undefined ? 0 : Math.max(0, seconds - previous.current);
    previous.current = seconds;
    draw(seconds, clock ? step : delta);
  });
}
