import {readJson} from './api';
import { useEffect, useMemo, useRef, useState } from 'react';
import { simulate } from './science/models';
import type { ExperimentId, Parameters, Simulation } from './science/types';
import { frameDelta } from './science/playback';
import { inspectHealth, simulationError, type BackendConnection } from './backend';
export type { Health } from './backend';

export function useHealth() {
  const [connection, setConnection] = useState<BackendConnection>({ state: 'checking', message: 'Checking backend compatibility…' });
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let cancelled = false;
    const check = () => fetch('/api/health', { signal: AbortSignal.timeout(2500) })
      .then(async r => { if (!r.ok) throw new Error(); const data: unknown = await readJson(r); if (!cancelled) setConnection(inspectHealth(data)); })
      .catch(() => { if (!cancelled) setConnection({ state: 'unavailable', message: 'Backend unavailable. Start npm run lab and retry, or explicitly choose Offline mode to use the browser solver.' }); });
    void check();
    const timer = setInterval(check, 30000);
    return () => { cancelled = true; clearInterval(timer); };
  }, [attempt]);
  return { connection, retry: () => { setConnection({ state: 'checking', message: 'Checking backend compatibility…' }); setAttempt(n => n + 1); } };
}

export function useSimulation(id: ExperimentId, parameters: Parameters, connection: BackendConnection, offline: boolean, attempt: number) {
  const key = JSON.stringify(parameters);
  const local = useMemo(() => simulate(id, parameters), [id, key]);
  const [remote, setRemote] = useState<{ key: string; id: ExperimentId; result: Simulation } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const online = !offline && connection.state === 'compatible';
  useEffect(() => {
    setError('');
    if (!online) { setBusy(false); return; }
    const controller = new AbortController();
    setBusy(true);
    const timer = setTimeout(async () => {
      try {
        const response = await fetch(`/api/simulations/${id}/run`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ parameters }), signal: AbortSignal.any([controller.signal, AbortSignal.timeout(15000)]) });
        if (!response.ok) throw new Error(simulationError(response.status));
        const result = await readJson(response);
        if (result.experiment !== id || !Array.isArray(result.series) || !result.series.length || typeof result.engine !== 'string') throw new Error('Backend returned an invalid simulation response. No browser result has been substituted.');
        if (!controller.signal.aborted) setRemote({ key, id, result });
      } catch (e) { if (!controller.signal.aborted) setError(e instanceof Error ? e.message : 'Backend simulation unavailable. No browser result has been substituted.'); }
      finally { if (!controller.signal.aborted) setBusy(false); }
    }, 180);
    return () => { clearTimeout(timer); controller.abort(); };
  }, [id, key, online, attempt]);
  const matching = online && remote?.key === key && remote.id === id;
  const previous = online && remote?.id === id && !error ? remote.result : null;
  // Local calculations stay hidden until the user explicitly selects Offline mode.
  return { result: matching ? remote.result : previous ?? local, busy, error, updating: online && !matching && !!previous, blocked: !offline && (!online || (!matching && !previous) || !!error) };
}

export function usePlayback(duration: number, resetKey: string, speed = 1) {
  const [time, setTime] = useState(0), [playing, setPlaying] = useState(false);
  const timeRef = useRef(time); timeRef.current = time;
  useEffect(() => { setTime(0); setPlaying(false); }, [resetKey]);
  useEffect(() => {
    if (!playing) return;
    let frame: number, previous = performance.now(), published = previous, elapsed = timeRef.current;
    const tick = (now: number) => {
      // A RAF timestamp can precede performance.now() within the current frame.
      const delta = frameDelta(now, previous, speed);
      previous = now;
      elapsed = Math.min(duration, elapsed + delta);
      if (now - published >= 32 || elapsed >= duration) { setTime(elapsed); published = now; }
      if (elapsed >= duration) { setPlaying(false); return; }
      frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [playing, duration, speed]);
  const toggle = () => { if (time >= duration) setTime(0); setPlaying(p => !p); };
  return { time, playing, setPlaying, toggle, seek: (t: number) => { setTime(t); setPlaying(false); }, reset: () => { setTime(0); setPlaying(false); } };
}
