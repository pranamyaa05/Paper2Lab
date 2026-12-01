import { useEffect, useRef, useState } from "react";
import { actionsFor, defaultValues } from "@/labs/templates";
import type { LabSpec, TemplatePartReplacement } from "@/labs/types";

function firstActions(spec: LabSpec) {
  return Object.fromEntries(actionsFor(spec).map(action => [action.id, Number(action.id === "stimulate" || action.id === "drop")]));
}

export function useTemplateExperiment(spec: LabSpec) {
  const [values, setValues] = useState(() => defaultValues(spec));
  const [ticks, setTicks] = useState(() => firstActions(spec));
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(1);
  const [time, setTime] = useState(0);
  const [revision, setRevision] = useState(0);
  const [replacement, setReplacement] = useState<TemplatePartReplacement>();
  const [replacementRevision, setReplacementRevision] = useState(0);
  const changeId = useRef(0);
  const [previous, setPrevious] = useState<{ replacement: TemplatePartReplacement | undefined; mass: number | undefined }>();
  const clock = useRef(0);

  function rewind() {
    clock.current = 0;
    setTime(0);
    setRevision(value => value + 1);
  }
  function reset() {
    setPlaying(false);
    rewind();
    setTicks(firstActions(spec));
    setValues(defaultValues(spec));
    setReplacement(undefined);
    setPrevious(undefined);
  }
  useEffect(() => {
    reset();
    setSpeed(1);
  }, [spec]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!playing) return;
    let frame: number, previous = performance.now(), displayed = previous;
    const advance = (now: number) => {
      clock.current += Math.max(0, Math.min((now - previous) / 1000, .05)) * speed;
      previous = now;
      if (now - displayed >= 75) {
        setTime(clock.current);
        displayed = now;
      }
      frame = requestAnimationFrame(advance);
    };
    frame = requestAnimationFrame(advance);
    return () => cancelAnimationFrame(frame);
  }, [playing, speed]);

  function setParameter(id: string, value: number) {
    const parameter = spec.params.find(item => item.id === id);
    if (!parameter || !Number.isFinite(value) || value < parameter.min || value > parameter.max) return false;
    setValues(next => ({ ...next, [id]: value }));
    return true;
  }
  function trigger(id: string) {
    if (!actionsFor(spec).some(action => action.id === id)) return false;
    setTicks(next => ({ ...next, [id]: (next[id] ?? 0) + 1 }));
    setPlaying(true);
    if (id === "reset" || id === "restart") rewind();
    return true;
  }
  function replace(action: TemplatePartReplacement) {
    if (action.part === "beaker" && spec.template !== "phenolphthalein" ||
        action.part === "blockm" && (spec.template !== "pulley-incline" || !setParameter("m", action.massKg))) {
      throw new Error("That replacement is incompatible with this experiment or its allowed parameter range.");
    }
    if (action.part === "beaker" && action.variant === (replacement?.part === "beaker" ? replacement.variant : "beaker")) {
      throw new Error("That vessel is already fitted.");
    }
    setPrevious({ replacement, mass: values.m });
    setReplacement(action);
    const id = ++changeId.current;
    setReplacementRevision(id);
    return { id, revert: () => {
      setValues(values);
      setReplacement(replacement);
      setPrevious(previous);
      setReplacementRevision(++changeId.current);
    } };
  }
  function undoReplacement() {
    if (!previous) return;
    if (previous.mass !== undefined) setParameter("m", previous.mass);
    setReplacement(previous.replacement);
    setPrevious(undefined);
    setReplacementRevision(++changeId.current);
  }
  return { values, ticks, clock, revision, setParameter, trigger, replace, replacement, replacementRevision, undoReplacement, canUndo: previous !== undefined,
    playback: { time, playing, speed, setSpeed, run: () => setPlaying(true),
      pause: () => { setTime(clock.current); setPlaying(false); }, reset } };
}
