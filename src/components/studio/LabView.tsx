import { FlaskConical, Info, Languages, LocateFixed, MessageCircleQuestion, Microscope, Pause, Play, Sparkles, Target, Volume2, VolumeX, Wand2, X } from "lucide-react";
import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Button } from "@/components/ui/Button";
import { BubblingFlask } from "@/components/ui/lab";
import { BuddyCorner, type BuddyMood } from "@/components/ui/StudyBuddy";
import { useListen } from "@/hooks/use-listen";
import { LANGUAGES, prepareTranslations, type Voice } from "@/hooks/use-voice";
import { actionsFor, describeLab, TEMPLATE_LIST, TEMPLATES, type TemplateDef } from "@/labs/templates";
import { LabSpecSchema, type LabSpec } from "@/labs/types";
import type { Analysis } from "@/lib/analyze";
import { askDiagram } from "@/lib/ask";
import { postJson } from "@/lib/api";
import { useT } from "@/lib/i18n";
import { markDone, useProgress } from "@/lib/progress";
import { cn } from "@/lib/utils";
import type { CameraCommand } from "@/components/lab/LabCanvas";
import type { TutorAction } from "@/lib/ask";
import { AskPanel, ControlsPanel, MissionsPanel, PartsPanel, type ChatMessage, type MissionView } from "./LabPanels";
import { CircuitGraphs, CircuitMeasurements, CircuitParametersPanel, ExperimentTransport, circuitExplanation, circuitNarration } from "./CircuitMeasurements";
import { useCircuitExperiment } from "./useCircuitExperiment";
import { useTemplateExperiment } from "./useTemplateExperiment";
import { TemplateGraph } from "./TemplateGraph";
import { uploadedPartName } from "@/lib/sim/uploadedCircuit";

const LabCanvas = lazy(() => import("@/components/lab/LabCanvas"));

type Tab = "controls" | "parts" | "ask";

const STRIPE = { physics: "var(--sky-deep)", biology: "var(--ochre-deep)", chemistry: "var(--blush-deep)", other: "var(--sky-deep)" } as const;

/** The diagram the student gave us, with the highlighted part outlined. Folds away so it never hides the model. */
function SourceCard({ imageUrl, spec, highlight }: { imageUrl: string; spec: LabSpec; highlight: string | null }) {
  const tr = useT();
  const [open, setOpen] = useState(true);
  const part = spec.parts.find((p) => p.id === highlight);
  if (!open)
    return (
      <button onClick={() => setOpen(true)} className="glass-panel rounded-full px-3 py-1.5 text-[11px] font-extrabold uppercase tracking-wider text-ink">
        {tr("Show your diagram")}
      </button>
    );
  return (
    <div className="glass-panel w-28 rounded-2xl p-1.5 md:w-40">
      <div className="relative overflow-hidden rounded-xl bg-white">
        <img src={imageUrl} alt={tr("Your diagram")} className="block h-auto w-full" />
        {part?.bbox && (
          <span
            className="absolute rounded-md border-2 border-blush-deep bg-blush/25 transition-all duration-300"
            style={{ left: `${part.bbox[0] * 100}%`, top: `${part.bbox[1] * 100}%`, width: `${part.bbox[2] * 100}%`, height: `${part.bbox[3] * 100}%` }}
          />
        )}
      </div>
      <div className="flex items-center justify-between px-1 pt-1">
        <p className="text-[10px] font-extrabold uppercase tracking-wider text-muted-foreground">{tr("Your diagram")}</p>
        <button onClick={() => setOpen(false)} className="rounded-full px-1.5 text-xs font-bold text-muted-foreground hover:text-ink" aria-label={tr("Hide your diagram")}>
          ×
        </button>
      </div>
    </div>
  );
}

export function LabView({
  analysis,
  imageUrl,
  voice,
  onNew,
  onPickTemplate,
  onOpenSample,
}: {
  analysis: Analysis;
  imageUrl: string;
  voice: Voice;
  onNew: () => void;
  onPickTemplate: (id: TemplateDef["id"]) => void;
  onOpenSample: (id: TemplateDef["id"]) => void;
}) {
  const [baseSpec, setSpec] = useState<LabSpec>(analysis.spec);
  const unverifiedCircuit = analysis.validation?.scientificReview === "unverified_circuit";
  const circuit = useCircuitExperiment(analysis.spec, unverifiedCircuit);
  const builtIn = analysis.spec.template !== "generic";
  const formulaModel = analysis.validation?.simulation === "formulas";
  const hasPlayback = builtIn || formulaModel;
  const unsupportedSimulation = !hasPlayback && !circuit.current && analysis.mode === "ai";
  const experiment = useTemplateExperiment(analysis.spec);
  const { values, ticks } = experiment;
  const pendingTemplateFrame = useRef<{ id: number; finish: (ok: boolean) => void } | null>(null);
  const onTemplateFrame = useCallback((revision: number) => {
    if (pendingTemplateFrame.current?.id === revision) pendingTemplateFrame.current.finish(true);
  }, []);
  const pendingAssemblyFrame = useRef<{ revision: string; finish: (ok: boolean) => void } | null>(null);
  const onAssemblyFrame = useCallback((revision: string) => {
    if (pendingAssemblyFrame.current?.revision === revision) pendingAssemblyFrame.current.finish(true);
  }, []);
  useEffect(() => () => pendingAssemblyFrame.current?.finish(false), [analysis]);
  const spec = useMemo(() => {
    if (!circuit.current) {
      if (unsupportedSimulation) return { ...baseSpec, params: [], readouts: [], equations: [],
        parts: baseSpec.parts.map(part => ({ ...part, motion: undefined })) };
      if (experiment.replacement?.part === "beaker" && experiment.replacement.variant === "flask") {
        return { ...baseSpec, parts: baseSpec.parts.map(part => part.id === "beaker" ? {
          ...part, name: "Conical flask", short: "Holds the same volume of solution",
          narration: "The conical flask holds the same sample. The indicator responds to pH.",
        } : part) };
      }
      return baseSpec;
    }
    return {
      ...baseSpec,
      title: circuit.replacements.size ? `${circuit.current.topology.split(" · ")[0]} circuit` : baseSpec.title,
      params: circuit.controls,
      readouts: [],
      equations: circuitExplanation(circuit.current).equations,
      concept: circuit.current.topology,
      parts: baseSpec.parts.map(part => {
        const replacement = circuit.replacements.get(part.id);
        if (!replacement) return part;
        const narration = circuitNarration(replacement.type);
        return { ...part, name: uploadedPartName(circuit.current!, replacement),
          short: narration, narration, motion: undefined };
      }),
    };
  }, [baseSpec, circuit.current, circuit.controls, circuit.replacements, experiment.replacement, unsupportedSimulation]);
  const [highlight, setHighlight] = useState<string | null>(null);
  const [phase, setPhase] = useState<"materialize" | "lab">("materialize");
  const [tab, setTab] = useState<Tab>("controls");
  const [voiceOn, setVoiceOn] = useState(true);
  const [tour, setTour] = useState(-1);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [busy, setBusy] = useState(false);
  const asking = useRef(false);
  const currentAnalysis = useRef(analysis);
  currentAnalysis.current = analysis;
  const runKey = useMemo(() => `${analysis.spec.title}-${Date.now()}`, [analysis]);
  const { speak, stop } = voice;
  const tr = useT();
  const listener = useListen(voice.language);
  const [conversation, setConversation] = useState(false);
  const conversationRef = useRef(conversation);
  conversationRef.current = conversation;
  // Talk to Bubbles: stop whatever it is saying, listen, and send what the student said as their question.
  const talkRef = useRef<() => void>(() => {});
  talkRef.current = () => {
    stop();
    void listener.start((text) => void askRef.current(text));
  };
  useEffect(() => () => listener.stop(), []); // eslint-disable-line react-hooks/exhaustive-deps

  // Bubbles, the study buddy, says everything: it shows in the speech bubble and is spoken when the voice is on.
  const [line, setLine] = useState<{ id: number; text: string; tip?: string | undefined; localized: boolean } | null>(null);
  const [bubbleOpen, setBubbleOpen] = useState(true);
  const lineId = useRef(0);
  const voiceOnRef = useRef(voiceOn);
  voiceOnRef.current = voiceOn;
  const say = (text: string, opts?: { tip?: string; onEnd?: () => void; localized?: boolean }) => {
    const id = ++lineId.current;
    const localized = !!opts?.localized;
    setLine({ id, text, tip: opts?.tip, localized });
    setBubbleOpen(true);
    if (voiceOnRef.current) void speak(text, opts?.onEnd, { translated: localized });
    // Show the line in the chosen language as soon as the translation is ready.
    if (!localized && !voice.language.startsWith("en")) {
      void voice.localize(text).then((t) => setLine((l) => (l && l.id === id ? { ...l, text: t, localized: true } : l)));
    }
  };
  const sayRef = useRef(say);
  sayRef.current = say;
  // On phones the speech bubble would cover the model, so it tucks itself away once it has been read.
  useEffect(() => {
    if (!line || typeof window === "undefined" || !window.matchMedia("(max-width: 639px)").matches) return;
    const t = setTimeout(() => setBubbleOpen(false), Math.max(7000, line.text.length * 70));
    return () => clearTimeout(t);
  }, [line?.id]); // eslint-disable-line react-hooks/exhaustive-deps
  const [camera, setCamera] = useState<CameraCommand | null>(null);
  const nonce = useRef(0);
  const cam = useCallback((c: { kind: "focus"; part: string } | { kind: "rotate" } | { kind: "reset" }) => setCamera({ ...c, nonce: ++nonce.current } as CameraCommand), []);

  useEffect(() => {
    setSpec(analysis.spec);
    setHighlight(null);
    setTour(-1);
    setMessages([]);
    stop();
  }, [analysis, stop]);

  const formulaTime = formulaModel ? experiment.playback.time : 0;
  const readout = useMemo(() => describeLab(spec, { ...values, ...ticks, t: formulaTime }), [spec, values, ticks, formulaTime]);

  // Efficiency: translate the intro and every part's narration in one batch as soon as a language is picked.
  useEffect(() => {
    void prepareTranslations([spec.intro, ...spec.parts.map((p) => p.narration)], voice.language);
  }, [spec.intro, spec.parts, voice.language]);
  // Have the first lines ready as audio, so the intro and the start of the guided tour play with no wait.
  const prefetch = voice.prefetch;
  useEffect(() => {
    if (voiceOn) prefetch([spec.intro, ...spec.parts.slice(0, 2).map((p) => p.narration || p.name)]);
  }, [spec.intro, spec.parts, voice.language, voiceOn, voice.natural]); // eslint-disable-line react-hooks/exhaustive-deps
  const partNames = useMemo(() => Object.fromEntries(spec.parts.map((p) => [p.id, tr(p.name)])), [spec.parts, tr.version]); // eslint-disable-line react-hooks/exhaustive-deps
  const isPopup = spec.template === "generic" && !spec.scene?.length && !spec.model;

  // Introduce the lab once it has materialized.
  const introduced = useRef<string | null>(null);
  useEffect(() => {
    if (phase !== "lab" || introduced.current === runKey) return;
    introduced.current = runKey;
    sayRef.current(spec.intro, { tip: "Drag to turn the model · tap any part · try the missions" });
  }, [phase, runKey, spec.intro]);
  useEffect(() => {
    if (!voiceOn) stop();
  }, [voiceOn, stop]);

  const selectPart = useCallback(
    (id: string) => {
      setTour(-1);
      setHighlight((h) => (h === id ? null : id));
      setTab((t) => (t === "ask" ? t : "parts"));
      const part = spec.parts.find((p) => p.id === id);
      if (part && highlight !== id) sayRef.current(part.narration || part.name);
    },
    [spec.parts, highlight],
  );

  // Guided tour: each part lights up while it is explained, then the next one.
  useEffect(() => {
    if (tour < 0) return;
    const part = spec.parts[tour];
    if (!part) {
      setTour(-1);
      setHighlight(null);
      cam({ kind: "reset" });
      return;
    }
    setHighlight(part.id);
    cam({ kind: "focus", part: part.id });
    let cancelled = false;
    const next = () => !cancelled && setTour((t) => (t >= 0 ? t + 1 : t));
    let timer: ReturnType<typeof setTimeout> | undefined;
    sayRef.current(part.narration || part.name, { onEnd: next });
    // while this part is spoken, get the next two ready
    if (voiceOn) prefetch(spec.parts.slice(tour + 1, tour + 3).map((p) => p.narration || p.name));
    if (!voiceOn) timer = setTimeout(next, 4500);
    return () => {
      cancelled = true;
      if (timer) clearTimeout(timer);
    };
  }, [tour, spec.parts, voiceOn, cam]);

  /** Run the tutor's actions in the 3D view, in order. A rotate waits until a camera move has landed. */
  const runActions = (actions: TutorAction[]) => {
    let focused = false;
    let applied = true;
    for (const a of actions) {
      if (a.type === "highlight") setHighlight(a.part);
      else if (a.type === "focus") {
        cam({ kind: "focus", part: a.part });
        focused = true;
      } else if (a.type === "set") applied = !unsupportedSimulation && experiment.setParameter(a.param, a.value) && applied;
      else if (a.type === "trigger") applied = experiment.trigger(a.action) && applied;
      else if (a.type === "rotate") setTimeout(() => cam({ kind: "rotate" }), focused ? 1400 : 0);
    }
    return applied;
  };

  const ask = async (q: string) => {
    if (asking.current) return;
    asking.current = true;
    const activeAnalysis = analysis;
    const history = messages.map((m) => ({ role: m.role, text: m.text }));
    setMessages((m) => [...m, { role: "you", text: q }]);
    setBusy(true);
    setTour(-1);
    try {
      const a = await askDiagram(spec, { ...values, ...ticks, t: formulaTime }, q, voice.language, history, circuit.current ?? undefined, circuit.sample);
      if (activeAnalysis !== currentAnalysis.current) return;
      let answer = a.answer;
      const replacement = a.actions.find(action => action.type === "replace_component");
      const assemblyReplacement = a.actions.find(action => action.type === "replace_assembly_part");
      const templateReplacement = a.actions.find(action => action.type === "replace_lab_part");
      const settings = a.actions.filter(action => action.type === "set");
      const select = (id: string) => {
        setHighlight(id);
        cam({ kind: "focus", part: id });
      };
      if (replacement) {
        answer = await circuit.replace(replacement, select).catch(error => (error as Error).message);
      } else if (assemblyReplacement) {
        try {
          if (phase !== "lab" || !baseSpec.componentAssemblyId) throw new Error("Wait for the assembly to finish loading.");
          const result = await postJson<{ spec: unknown; replacement: string }>("/api/v1/component/replace", {
            revision: baseSpec.componentAssemblyId, target: assemblyReplacement.target, replacement: assemblyReplacement.replacement,
          }, AbortSignal.timeout(160_000));
          if (activeAnalysis !== currentAnalysis.current) return;
          const next = LabSpecSchema.parse(result.spec);
          if (!next.model || !next.componentAssemblyId || next.parts.length !== baseSpec.parts.length ||
              !baseSpec.parts.every(part => next.parts.some(item => item.id === part.id))) {
            throw new Error("The updated model is missing assembly components.");
          }
          const [{ useLoader }, { GLTFLoader }, { Mesh }] = await Promise.all([
            import("@react-three/fiber"), import("three/addons/loaders/GLTFLoader.js"), import("three"),
          ]);
          const { scene } = await new GLTFLoader().loadAsync(next.model);
          const ids = new Set<string>();
          scene.traverse(object => {
            if (object instanceof Mesh) {
              ids.add(object.userData.partId ?? object.name);
              object.geometry.dispose();
              for (const material of Array.isArray(object.material) ? object.material : [object.material]) material.dispose();
            }
          });
          if (ids.size !== next.parts.length || !next.parts.every(part => ids.has(part.id))) {
            throw new Error("The revised 3D file could not be matched to all assembly components.");
          }
          if (activeAnalysis !== currentAnalysis.current) return;
          useLoader.preload(GLTFLoader, next.model);
          const visible = new Promise<boolean>(resolve => {
            const finish = (ok: boolean) => {
              clearTimeout(timer);
              pendingAssemblyFrame.current = null;
              resolve(ok);
            };
            const timer = setTimeout(() => finish(false), 5000);
            pendingAssemblyFrame.current = { revision: next.componentAssemblyId!, finish };
          });
          setSpec({ ...next, source: baseSpec.source });
          if (!await visible) {
            if (activeAnalysis === currentAnalysis.current) setSpec(baseSpec);
            throw new Error("The revised assembly could not be displayed. The previous assembly was restored.");
          }
          select(assemblyReplacement.target);
          answer = `I fitted the ${result.replacement.toLowerCase()} and checked its connections in the schematic.`;
        } catch (error) { answer = (error as Error).message; }
      } else if (templateReplacement) {
        try {
          if (phase !== "lab") throw new Error("Wait for the experiment to finish loading.");
          const edit = experiment.replace(templateReplacement);
          const visible = await new Promise<boolean>(resolve => {
            const complete = (ok: boolean) => {
              clearTimeout(timer);
              pendingTemplateFrame.current = null;
              resolve(ok);
            };
            const timer = setTimeout(() => complete(false), 4000);
            pendingTemplateFrame.current = { id: edit.id, finish: complete };
          });
          if (!visible) {
            if (activeAnalysis === currentAnalysis.current) edit.revert();
            throw new Error("The replacement could not be rendered.");
          }
          select(templateReplacement.part);
          answer = templateReplacement.part === "beaker"
            ? `I fitted a ${templateReplacement.variant === "flask" ? "conical flask" : "beaker"} and kept the same volume of solution.`
            : `I fitted the ${templateReplacement.massKg} kg weight and recalculated the pulley forces.`;
        } catch (error) { answer = (error as Error).message; }
      } else if (circuit.current && settings.length) {
        answer = await circuit.setFromChat(settings, select).catch(error => (error as Error).message);
      } else {
        if (!runActions(a.actions)) answer = "That action is unavailable for this experiment.";
      }
      if (activeAnalysis !== currentAnalysis.current) return;
      setMessages((m) => [...m, { role: "tutor", text: answer, ...(replacement?.asset_variant || assemblyReplacement ? {} : { via: a.via }) }]);
      // In conversation mode Bubbles listens again as soon as it has finished speaking.
      say(answer, { localized: a.via === "ai", onEnd: conversationRef.current && voiceOnRef.current ? () => talkRef.current() : undefined });
    } finally {
      asking.current = false;
      setBusy(false);
    }
  };
  const askRef = useRef(ask);
  askRef.current = ask;

  // Missions: checked live against the sliders (and action counters, e.g. reversing the motor),
  // and remembered across visits so progress shows up on the lab cards too.
  const progress = useProgress();
  const earned = useMemo(() => new Set(spec.template === "generic" ? [] : (progress[spec.template] ?? [])), [progress, spec.template]);
  const live = useMemo(() => {
    if (spec.template === "generic") return [];
    const v = { ...values, ...ticks };
    return TEMPLATES[spec.template].missions.map((m) => ({ id: m.id, goal: m.goal, hint: m.hint, now: m.done(v) }));
  }, [spec.template, values, ticks]);
  const missions: MissionView[] = useMemo(() => live.map((m) => ({ id: m.id, goal: m.goal, hint: m.hint, done: m.now || earned.has(m.id) })), [live, earned]);

  const [justDone, setJustDone] = useState<string | null>(null);
  const [toast, setToast] = useState<{ id: string; goal: string } | null>(null);
  const [announcement, setAnnouncement] = useState("");
  const doneBefore = useRef<Set<string> | null>(null);
  useEffect(() => {
    doneBefore.current = null;
  }, [spec.template, runKey]);
  useEffect(() => {
    const now = new Set(live.filter((m) => m.now).map((m) => m.id));
    const prev = doneBefore.current;
    doneBefore.current = now;
    if (!prev) return; // first render: things already true at the start don't count as achievements
    const fresh = live.find((m) => m.now && !prev.has(m.id));
    if (fresh && spec.template !== "generic") {
      markDone(spec.template, fresh.id);
      setJustDone(fresh.id);
      setToast({ id: fresh.id, goal: fresh.goal });
      setAnnouncement(`Mission complete: ${fresh.goal}`);
      sayRef.current(`Mission complete! ${fresh.goal}.`);
      try {
        navigator.vibrate?.(30);
      } catch {
        // not supported on this device
      }
    }
  }, [live]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!toast) return;
    const t = setTimeout(() => setToast(null), 3800);
    return () => clearTimeout(t);
  }, [toast]);

  // What to suggest after the last mission: unfinished labs first, same subject before others.
  const nextLabs = useMemo(() => {
    const score = (t: (typeof TEMPLATE_LIST)[number]) => ((progress[t.id]?.length ?? 0) >= t.missions.length ? 2 : t.subject === spec.subject ? 0 : 1);
    return TEMPLATE_LIST.filter((t) => t.id !== spec.template)
      .sort((x, y) => score(x) - score(y))
      .slice(0, 2)
      .map((t) => ({ id: t.id, title: t.title }));
  }, [progress, spec.template, spec.subject]);

  const mood: BuddyMood = busy ? "thinking" : toast ? "cheer" : "idle";
  const circuitReady = circuit.rendered !== undefined;
  const circuitScience = circuit.current ? circuitExplanation(circuit.current) : null;
  const circuitMissions: MissionView[] = [
    { id: "run-circuit", goal: "Inspect the measured current", hint: "Press Run, then use Pause or click the current graph to read the current.", done: circuit.hasRun },
    { id: "change-resistance", goal: "Change resistance and compare the current", hint: "Increase Resistance. Run again to compare the current trace.", done: circuit.changedResistance },
    ...(spec.assembly?.version !== "circuit-network-1" ? [
      { id: "swap-reactive-part", goal: "Replace the inductor with a capacitor", hint: 'In Ask, enter "Replace the inductor with a capacitor." Compare the phase in Experiment.', done: [...circuit.replacements.values()].some(part => part.type === "capacitor") && !!circuit.rendered },
    ] : []),
  ];

  return (
    <div className="space-y-4">
      <p className="sr-only" aria-live="polite">
        {announcement}
      </p>
      {unsupportedSimulation && <p role="status" className="glass-panel rounded-2xl p-3 text-sm font-semibold text-ink">{
        unverifiedCircuit ? analysis.note : "This model supports part inspection. Numerical simulation is unavailable for this diagram."
      }</p>}
      {/* Title bar */}
      <div className="flex flex-col gap-4 md:flex-row md:items-end md:justify-between">
        <div className="min-w-0">
          <span className="lab-label" style={{ ["--stripe" as string]: STRIPE[spec.subject] }}>
            {tr(spec.subject)}
          </span>
          <h2 className="mt-2 font-display text-3xl font-extrabold text-ink md:text-4xl">{tr(spec.title)}</h2>
          <p className="text-base font-semibold text-ink/60">{tr(spec.concept)}</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button variant={voiceOn ? "glassBlush" : "glass"} className="min-h-11" onClick={() => setVoiceOn((v) => !v)} aria-pressed={voiceOn}>
            {voiceOn ? <Volume2 /> : <VolumeX />} {voiceOn ? tr("Voice on") : tr("Voice off")}
          </Button>
          <label className="glass-panel flex min-h-11 items-center gap-1.5 rounded-full pl-3.5 pr-2 text-sm font-bold text-ink">
            <Languages className="size-4 text-sky-deep" />
            <span className="sr-only">{tr("Language")}</span>
            <select value={voice.language} onChange={(e) => voice.setLanguage(e.target.value)} className="cursor-pointer rounded-full bg-transparent py-2 pr-1 outline-none">
              {LANGUAGES.map((l) => (
                <option key={l.code} value={l.code} disabled={!l.code.startsWith("en") && !voice.canTranslate}>
                  {l.native}
                  {!l.code.startsWith("en") && !voice.canTranslate ? ` (${tr("needs AI")})` : ""}
                </option>
              ))}
            </select>
          </label>
          <Button variant="glassOchre" className="min-h-11" onClick={() => (tour >= 0 ? (setTour(-1), stop(), setHighlight(null)) : (setTab("parts"), setTour(0)))} disabled={phase !== "lab"}>
            {tour >= 0 ? <Pause /> : <Play />} {tour >= 0 ? tr("Stop tour") : tr("Guided tour")}
          </Button>
          <Button variant="ghost" size="round" className="min-h-11 min-w-11" onClick={onNew} aria-label={tr("Close this lab")} title={tr("Close this lab")}>
            <X />
          </Button>
        </div>
      </div>

      {/*
        Desktop: the whole lab fits the window and only the side panel scrolls, so the model never leaves sight.
        Phone: the 3D view stays pinned under the header while the controls scroll beneath it.
      */}
      <div className={cn("grid gap-4 lg:min-h-[30rem] lg:grid-cols-[minmax(0,1fr)_24rem]",
        circuit.current || hasPlayback ? "lg:items-start" : "lg:h-[calc(100dvh-15.5rem)]")}>
        <div className={circuit.current || hasPlayback ? "min-w-0 space-y-3" : "contents"}>
        {circuit.current && <ExperimentTransport playback={circuit.playback} ready={circuitReady} millisecondReplay />}
        {hasPlayback && <ExperimentTransport playback={experiment.playback} ready={phase === "lab"} />}
        {/* 3D stage */}
        <div
          className={cn("glass-panel z-10 h-[44dvh] min-h-[16rem] overflow-hidden rounded-[2rem] bg-background bg-gradient-to-b from-white/40 to-sky/20",
            circuit.current || hasPlayback ? "relative lg:h-[clamp(27rem,55dvh,39rem)]" : "sticky top-[4.5rem] lg:relative lg:top-0 lg:z-0 lg:h-full")}
          data-testid="lab-model"
          data-rendered-replacements={circuit.rendered}
          data-current-view={spec.assembly && circuit.flow ? "visible" : "opaque"}
          data-circuit-time={circuit.current ? circuit.playback.time.toFixed(7) : undefined}
        >
          <Suspense
            fallback={
              <div className="grid h-full place-items-center bg-gradient-to-r from-white/20 via-white/70 to-white/20 animate-shimmer">
                <div className="flex flex-col items-center gap-2">
                  <BubblingFlask />
                  <p className="text-sm font-bold text-ink/60">{tr("Getting your lab ready…")}</p>
                </div>
              </div>
            }
          >
            <LabCanvas
              spec={spec}
              values={values}
              ticks={ticks}
              highlight={highlight}
              onSelect={selectPart}
              popup={{ seg: analysis.segmentation, aspect: analysis.segmentation.aspect, imageUrl }}
              partNames={partNames}
              runKey={runKey}
              camera={camera}
              onPhase={setPhase}
              circuit={circuit.composition}
              simulationClock={hasPlayback ? experiment.clock : undefined}
              simulationRevision={builtIn ? experiment.revision : undefined}
              templateReplacement={experiment.replacement}
              onTemplateReplacementFrame={onTemplateFrame}
              onAssemblyFrame={onAssemblyFrame}
              replacementRevision={builtIn ? experiment.replacementRevision : undefined}
            />
          </Suspense>
          <div className="pointer-events-none absolute left-4 top-4 flex flex-col items-start gap-2">
            <span className={cn("glass-panel rounded-full px-3 py-1 text-xs font-bold text-ink transition-opacity", phase === "materialize" && !isPopup ? "opacity-100" : "opacity-0")}>
              <Wand2 className="mr-1 inline size-3.5 text-blush-deep" /> {tr("Materializing your diagram…")}
            </span>
          </div>
          <div className="absolute right-3 top-3">
            <SourceCard imageUrl={imageUrl} spec={spec} highlight={highlight} />
          </div>
          {toast && (
            <div key={toast.id} role="status" className="animate-card-pop pointer-events-none absolute left-1/2 top-4 z-20 flex max-w-[88%] -translate-x-1/2 items-center gap-2 rounded-full bg-gradient-to-r from-sky-deep to-blush-deep px-4 py-2 text-sm font-extrabold text-white shadow-lg">
              <Target className="size-4 shrink-0" /> <span className="truncate">{tr("Mission complete:")} {tr(toast.goal)}</span>
            </div>
          )}
          <BuddyCorner
            line={line && { text: line.text, tip: line.tip ? tr(line.tip) : undefined }}
            mood={mood}
            speaking={voice.speaking && voiceOn}
            open={bubbleOpen}
            onOpen={() => setBubbleOpen(true)}
            onClose={() => setBubbleOpen(false)}
            onRepeat={() => line && voiceOn && void speak(line.text, undefined, { translated: line.localized })}
          />
          <Button variant="glass" size="round" className="absolute bottom-3 right-3 z-10 size-11 min-h-11" onClick={() => cam({ kind: "reset" })} aria-label={tr("Reset the view")} title={tr("Reset the view")}>
            <LocateFixed />
          </Button>
        </div>
        {circuit.current && <CircuitGraphs circuit={circuit.current} playback={circuit.playback} />}
        {builtIn && <TemplateGraph spec={spec} values={values} simulationTime={spec.template === "electrolysis" ? experiment.playback.time : 0} />}
        </div>

        {/* Side panel */}
        <div className={cn("glass-panel thin-scroll flex flex-col rounded-[2rem] p-4 md:p-5 lg:overflow-y-auto lg:overscroll-contain",
          circuit.current || hasPlayback ? "lg:sticky lg:top-20 lg:max-h-[calc(100dvh-6rem)]" : "lg:h-full")}>
          {analysis.validation?.geometryScale === "schematic" && (
            <details className="mb-2 rounded-2xl bg-white/55 px-3 py-2 text-xs text-ink/70">
              <summary className="cursor-pointer font-bold">
                Schematic dimensions{analysis.validation.assumptions?.length ? " and assumptions" : ""}
              </summary>
              <p className="mt-2">The 3D display uses schematic proportions.</p>
              {!!analysis.validation.assumptions?.length && <ul className="mt-2 list-disc space-y-1 pl-4">
                {analysis.validation.assumptions.map(assumption => <li key={assumption}>{assumption}</li>)}
              </ul>}
              {formulaModel && <p className="mt-2">{analysis.note}</p>}
            </details>
          )}
          <details className="group rounded-2xl bg-white/45 px-3 py-2 text-xs font-semibold text-ink/60">
            <summary className="flex cursor-pointer list-none items-center gap-1.5 font-bold text-ink/70">
              <Info className="size-3.5" /> {tr("How this lab was made")}
            </summary>
            <p className="mt-1.5">{tr(analysis.note)}</p>
            {analysis.interpretation?.circuit?.evidence && <p className="mt-1.5">Diagram interpretation: {analysis.interpretation.circuit.evidence}</p>}
            {analysis.interpretation?.observedRelationships?.map((item, i) => <p key={i}>{item}</p>)}
            {analysis.validation?.warnings?.map((item, i) => <p key={i}>{item}</p>)}
            {analysis.validation?.repairs?.map((item, i) => <p key={i}>Repair: {item}</p>)}
          </details>

          {isPopup && (
            <div className="mt-3 rounded-2xl bg-ochre/40 p-3">
              <p className="flex items-center gap-1.5 font-display text-sm font-extrabold text-ink">
                <Sparkles className="size-4" /> {tr("What does this diagram show?")}
              </p>
              <p className="mt-1 text-xs font-semibold text-ink/65">{tr("Pick one to turn your diagram into a working simulation.")}</p>
              <div className="mt-2 flex flex-wrap gap-1.5">
                {TEMPLATE_LIST.map((t) => (
                  <button key={t.id} onClick={() => onPickTemplate(t.id)} className={cn("glass-convex min-h-9 rounded-full px-3 py-1 text-xs font-bold", t.tint)}>
                    {tr(t.title)}
                  </button>
                ))}
              </div>
            </div>
          )}

          <div role="tablist" aria-label={tr("Lab panels")} className="mt-3 grid grid-cols-3 gap-1 rounded-full bg-white/50 p-1">
            {(
              [
                { id: "controls", label: "Experiment", icon: FlaskConical },
                { id: "parts", label: `Parts (${spec.parts.length})`, icon: Microscope },
                { id: "ask", label: "Ask", icon: MessageCircleQuestion },
              ] as const
            ).map((t) => (
              <button
                key={t.id}
                role="tab"
                aria-selected={tab === t.id}
                onClick={() => setTab(t.id)}
                className={cn("flex min-h-10 items-center justify-center gap-1.5 rounded-full font-display text-sm font-bold transition-all", tab === t.id ? "tube-fill liq-sky" : "text-ink/55 hover:text-ink")}
              >
                <t.icon className="size-4" /> {tr(t.label)}
              </button>
            ))}
          </div>

          <div className="mt-4 flex-1">
            {circuit.current && (tab === "controls" || tab === "ask") && <div className="space-y-3">
              <CircuitMeasurements circuit={circuit.current} sample={circuit.sample} highlight={highlight} onProbe={setHighlight} />
              {tab === "controls" && <>
                <CircuitParametersPanel controls={circuit.controls} busy={busy} ready={circuitReady} onChange={circuit.setParameter} />
                <p className="text-xs text-muted-foreground">Each setting starts a new transient from the initial conditions. Missing diagram values use teaching defaults.</p>
                <div className="flex flex-wrap gap-2">
                  <Button size="sm" disabled={busy || !circuit.canUndo} onClick={circuit.undo}>Undo replacement</Button>
                  <Button size="sm" disabled={busy} onClick={circuit.resetParameters}>Reset parameters</Button>
                  <Button size="sm" disabled={busy} onClick={circuit.restore}>Restore original circuit</Button>
                </div>
              </>}
              {tab === "controls" && spec.assembly && <label className="mt-2 block text-xs font-semibold text-ink">
                <input type="checkbox" checked={circuit.flow} onChange={event => circuit.setFlow(event.target.checked)} /> Show current inside the wires
                {circuit.flow && <span className="mt-1 block font-normal">Moving markers show the solver’s current direction and relative strength in slow motion.</span>}
              </label>}
              {circuit.notice && <p role="status" className="mt-2 text-xs font-semibold text-ink">{circuit.notice}</p>}
              {tab === "controls" && circuitScience && <section className="space-y-2 rounded-xl bg-white/65 p-3" aria-label="Circuit explanation">
                <h3 className="font-display font-bold text-ink">Why the waveform changes</h3>
                <p className="text-sm text-ink/75">{circuitScience.summary}</p>
                {circuitScience.equations.map(equation => <p key={equation} className="rounded-lg bg-white/75 px-2 py-1 font-mono text-xs" data-testid="circuit-equation">{equation}</p>)}
              </section>}
              {tab === "controls" && <MissionsPanel missions={circuitMissions} justDone={null} next={nextLabs} onOpenLab={id => onOpenSample(id as TemplateDef["id"])} onUpload={onNew} />}
            </div>}
            {tab === "controls" && !circuit.current && (
              <div className="mb-5">
                {experiment.canUndo && <Button size="sm" onClick={experiment.undoReplacement}>Undo replacement</Button>}
                <MissionsPanel missions={missions} justDone={justDone} next={nextLabs} onOpenLab={(id) => onOpenSample(id as TemplateDef["id"])} onUpload={onNew} />
              </div>
            )}
            {tab === "controls" && !circuit.current && (
              <ControlsPanel
                spec={spec}
                values={values}
                readout={readout}
                actions={actionsFor(spec)}
                onChange={experiment.setParameter}
                onAction={experiment.trigger}
              />
            )}
            {tab === "parts" && (
              <PartsPanel
                spec={spec}
                highlight={highlight}
                onSelect={selectPart}
                onRename={spec.source === "demo" && spec.template === "generic" ? (id, name) => setSpec((s) => ({ ...s, parts: s.parts.map((p) => (p.id === id ? { ...p, name } : p)) })) : undefined}
              />
            )}
            {tab === "ask" && <AskPanel
                spec={spec}
                messages={messages}
                busy={busy}
                onAsk={(q) => void ask(q)}
                mic={{
                  supported: listener.supported,
                  listening: listener.listening,
                  transcribing: listener.transcribing,
                  error: listener.error,
                  language: LANGUAGES.find((l) => l.code === voice.language)?.label ?? "English",
                  conversation,
                  onMic: () => (listener.listening ? listener.stop() : talkRef.current()),
                  onConversation: () => {
                    setConversation((c) => !c);
                    if (!conversation && voiceOn) talkRef.current();
                    else listener.stop();
                  },
                }}
              />}
          </div>
        </div>
      </div>
    </div>
  );
}
