import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { PartTerminals } from "@/components/lab/CircuitParts";
import type { LabSpec } from "@/labs/types";
import { validateReplacement, type ReplaceComponentAction } from "@/lib/circuitTutor";
import { createCircuitComponent, type CircuitComponentType } from "@/lib/sim/circuitGraph";
import { circuitControls, editCircuitParameter } from "@/lib/sim/circuitControls";
import { bindUploadedSeriesCircuit, circuitPartName, circuitSampleIndex, replaceUploadedComponent, solveUploadedCircuit, type UploadedCircuit } from "@/lib/sim/uploadedCircuit";
import { postJson } from "@/lib/api";

interface Edit {
  current: UploadedCircuit;
  history: UploadedCircuit[];
  revision: number;
}
interface PendingFrame {
  revision: number;
  resolve: (visible: boolean) => void;
  timer: ReturnType<typeof setTimeout>;
}

export function useCircuitExperiment(spec: LabSpec, unverifiedCircuit = false) {
  const original = useMemo(() => unverifiedCircuit ? null : bindUploadedSeriesCircuit(spec), [spec, unverifiedCircuit]);
  const originalRef = useRef(original);
  originalRef.current = original;
  const originalParts = useMemo(() => spec.parts.map(part =>
    /current(?: flow)? (?:indicator|arrow)/i.test(part.name) ? { ...part, motion: undefined } : part), [spec.parts]);
  const revision = useRef(0);
  const [edit, setEdit] = useState<Edit | null>(null);
  const [anchors, setAnchors] = useState<ReadonlyMap<string, PartTerminals>>(new Map());
  const [rendered, setRendered] = useState<string | undefined>();
  const [notice, setNotice] = useState("");
  const [flow, setFlow] = useState(true);
  const [playing, setPlaying] = useState(true);
  const playingRef = useRef(false);
  playingRef.current = playing;
  const [time, setTime] = useState(0);
  const [speed, setSpeed] = useState(1);
  const [hasRun, setHasRun] = useState(false);
  const timeRef = useRef(0);
  const updateTime = useCallback((next: number) => {
    timeRef.current = next;
    setTime(next);
  }, []);
  const pending = useRef<PendingFrame | null>(null);
  const active = useRef(true);
  const confirmFrame = useCallback((visible: boolean) => {
    const frame = pending.current;
    if (!frame) return;
    pending.current = null;
    clearTimeout(frame.timer);
    frame.resolve(visible);
  }, []);
  useEffect(() => {
    active.current = true;
    revision.current = 0;
    setEdit(null);
    setAnchors(new Map());
    setRendered(undefined);
    setNotice("");
    setFlow(true);
    setPlaying(true);
    setSpeed(1);
    setHasRun(false);
    updateTime(0);
    return () => { active.current = false; confirmFrame(false); };
  }, [original, confirmFrame, updateTime]);
  const current = edit?.current ?? original;
  const duration = current?.samples.at(-1)?.timeSeconds ?? 0;
  const sample = current?.samples[Math.max(0, circuitSampleIndex(current, time))];
  useEffect(() => { if (sample) setHasRun(true); }, [!!sample]); // eslint-disable-line react-hooks/exhaustive-deps
  const controls = useMemo(() => current ? circuitControls(current) : [], [current]);
  const originalControls = useMemo(() => original ? circuitControls(original) : [], [original]);
  // Follow the earlier lab's published playback cursor, with four wall-clock
  // seconds per solved window at 1× so mains-frequency AC can be observed.
  useEffect(() => {
    if (!playing || !duration) return;
    let frame: number;
    let previous = performance.now(), published = previous, elapsed = timeRef.current;
    function tick(now: number) {
      elapsed = Math.min(duration, elapsed + Math.min(.1, Math.max(0, (now - previous) / 1000)) * duration * speed / 4);
      previous = now;
      if (now - published >= 32 || elapsed === duration) {
        published = now;
        updateTime(elapsed);
      }
      if (elapsed === duration) setPlaying(false);
      else frame = requestAnimationFrame(tick);
    }
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [current, duration, playing, speed, updateTime]);
  const replacements = useMemo(() => new Map(current?.graph.components.flatMap(component =>
    current.componentAssets?.[component.id] || original?.graph.components.find(part => part.id === component.id)?.type !== component.type
      ? [[component.id, component] as const] : [])), [current, original]);
  const onRendered = useCallback((frameRevision: number, visible: string) => {
    if (!active.current || frameRevision !== revision.current) return;
    setRendered(visible);
    if (pending.current?.revision === frameRevision) confirmFrame(true);
  }, [confirmFrame]);

  function publish(next: UploadedCircuit, history: UploadedCircuit[]) {
    const number = ++revision.current;
    updateTime(0);
    setEdit({ current: next, history, revision: number });
    return number;
  }
  function waitForFrame(frame: number) {
    return new Promise<boolean>(resolve => {
      pending.current = { revision: frame, resolve, timer: setTimeout(() => confirmFrame(false), 5000) };
    });
  }

  async function replace(raw: ReplaceComponentAction, select: (id: string) => void) {
    const action = validateReplacement(raw, current ?? undefined);
    if (!original || !current || rendered === undefined || !anchors.has(action.target_id)) {
      throw new Error("I couldn't verify both wire connections on a separate mesh for that part. The circuit was kept as it was.");
    }
    const previous = current.graph.components.find(part => part.id === action.target_id)!;
    const initialRevision = revision.current;
    if (previous.type === action.new_component_type && !Object.keys(action.parameters).length &&
        !action.asset_variant && !current.componentAssets?.[previous.id]) {
      throw new Error(`That part is already a ${circuitPartName(previous).toLowerCase()}.`);
    }
    const next = replaceUploadedComponent(current, original, action.target_id, action.new_component_type, action.parameters);
    if (action.asset_variant) {
      try {
        const asset = await postJson<{ variant: "wirewound_rheostat"; model: string }>("/api/v1/component/model",
          { variant: action.asset_variant }, AbortSignal.timeout(160_000));
        if (asset.variant !== action.asset_variant || !/^data:model\/gltf-binary;base64,[A-Za-z0-9+/=]+$/.test(asset.model)) {
          throw new Error("The server returned an incompatible component model.");
        }
        const [{ GLTFLoader }, { Box3, Vector3 }] = await Promise.all([
          import("three/addons/loaders/GLTFLoader.js"), import("three"),
        ]);
        const { scene } = await new GLTFLoader().loadAsync(asset.model);
        const size = new Box3().setFromObject(scene).getSize(new Vector3());
        if (!Number.isFinite(size.length()) || size.x <= 0 || size.x < .8 * Math.max(size.y, size.z)) {
          throw new Error("The generated body cannot fit the in-line terminals.");
        }
        next.componentAssets = { ...next.componentAssets, [previous.id]: asset };
      } catch (error) {
        throw new Error(`Rheostat model unavailable. ${(error as Error).message} The circuit was kept as it was.`);
      }
      if (!active.current || originalRef.current !== original) throw new Error("This experiment was closed before the component could be fitted.");
    }
    if (revision.current !== initialRevision) throw new Error("Circuit settings changed while fitting the new part. Please retry the replacement.");
    const history = edit?.history ?? [];
    const previousTime = timeRef.current;
    const wasPlaying = playingRef.current;
    setPlaying(false);
    const frame = publish(next, [...history.slice(-19), current]);
    select(action.target_id);
    setNotice("");
    const visible = await waitForFrame(frame);
    if (!visible) {
      if (active.current && revision.current === frame) {
        publish(current, history);
        updateTime(previousTime);
        setPlaying(wasPlaying);
      }
      throw new Error("The replacement could not be drawn. The previous circuit was restored.");
    }
    const name = action.asset_variant ? "wirewound rheostat" : circuitPartName(next.graph.components.find(part => part.id === previous.id)!).toLowerCase();
    const initial = next.initialState.capacitorVoltagesVolts[previous.id] ?? next.initialState.inductorCurrentsAmps[previous.id];
    const unit = action.new_component_type === "capacitor" ? "V" : "A";
    setNotice(`Simulation reset to time zero.${initial === undefined ? "" : ` The new ${name} starts at ${Number(initial.toPrecision(4))} ${unit}.`}`);
    return `I replaced the ${circuitPartName(previous).toLowerCase()} with ${/^[aeiou]/.test(name) ? "an" : "a"} ${name}.`;
  }

  function undo() {
    const history = edit?.history ?? [];
    const previous = history.at(-1);
    if (!previous) return;
    publish(previous, history.slice(0, -1));
    setNotice("Last replacement undone.");
  }

  function restore() {
    if (!original) return;
    publish(original, []);
    setPlaying(false);
    setNotice("Original circuit restored.");
  }

  function resetParameters() {
    if (!original || !current) return;
    try {
      const components = current.graph.components.map(part => original.graph.components.find(candidate =>
        candidate.id === part.id && candidate.type === part.type) ?? createCircuitComponent(part.id, part.type));
      publish({ ...solveUploadedCircuit({ ...current.graph, components }, current.sourceId, current.probeId, current.unspecifiedInitial),
        ...(current.componentAssets && { componentAssets: current.componentAssets }) }, edit?.history ?? []);
      setNotice("Circuit parameters reset.");
    } catch (error) { setNotice((error as Error).message); }
  }

  function setParameter(id: string, value: number) {
    if (!current || !original) return;
    try {
      publish(editCircuitParameter(current, id, value).circuit, edit?.history ?? []);
      setNotice("");
    } catch (error) { setNotice((error as Error).message); }
  }

  function toggleSwitch(id: string) {
    const part = current?.graph.components.find(part => part.id === id);
    if (part?.type !== "switch") return false;
    setParameter(`${id}:closed`, Number(!part.parameters.closed));
    return true;
  }

  async function setFromChat(settings: { param: string; value: number }[], select: (id: string) => void) {
    if (!current || rendered === undefined) throw new Error("Wait for the circuit to finish loading.");
    if (!settings.length || settings.length > 6) throw new Error("Choose up to six circuit settings.");
    let next = current;
    const descriptions: string[] = [];
    let target = "";
    for (const setting of settings) {
      const result = editCircuitParameter(next, setting.param, setting.value);
      next = result.circuit;
      target = result.control.partId;
      descriptions.push(`${result.control.label.toLowerCase()} to ${setting.value} ${result.control.unit}`);
    }
    const history = edit?.history ?? [];
    const frame = publish(next, history);
    select(target);
    if (!await waitForFrame(frame)) {
      if (active.current) publish(current, history);
      throw new Error("The circuit update could not be displayed. The previous settings were restored.");
    }
    return `I set ${descriptions.join(" and ")}. The circuit has been recalculated.`;
  }

  function swapComponent(partId: string, newType: CircuitComponentType) {
    if (!current || !original) return;
    try {
      const next = replaceUploadedComponent(current, original, partId, newType, {});
      publish(next, [...(edit?.history ?? []).slice(-19), current]);
      setNotice(`Swapped ${partId} to ${newType}.`);
    } catch (error) {
      setNotice((error as Error).message);
    }
  }

  return {
    current, controls, sample, replacements, rendered, notice, replace, swapComponent, undo, restore, resetParameters, setParameter, toggleSwitch, setFromChat, flow, setFlow,
    hasRun, changedResistance: controls.some(control => control.field === "resistanceOhms" &&
      originalControls.some(initial => initial.id === control.id && initial.value !== control.value)),
    playback: { time, duration, speed, setSpeed, playing, pause: () => setPlaying(false),
      run: () => { if (timeRef.current >= duration) updateTime(0); setPlaying(true); },
      seek: (value: number) => { setPlaying(false); updateTime(Math.max(0, Math.min(value, duration))); },
      reset: () => { setPlaying(false); updateTime(0); } },
    canUndo: !!edit?.history.length,
    composition: current ? { originalParts, components: current.graph.components, replacements, revision: edit?.revision ?? 0,
      onBindings: setAnchors, onRendered, run: current, assembly: spec.assembly, flow, time } : undefined,
  };
}
