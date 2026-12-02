import { BookmarkCheck, BookmarkPlus, Download, FlaskConical, Info, Languages, LocateFixed, MessageCircleQuestion, Microscope, Pause, Play, Sparkles, Target, Volume2, VolumeX, Wand2, X } from "lucide-react";
import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Button } from "@/components/ui/Button";
import { BubblingFlask } from "@/components/ui/lab";
import { BuddyCorner, type BuddyMood } from "@/components/ui/StudyBuddy";
import { useListen } from "@/hooks/use-listen";
import { LANGUAGES, prepareTranslations, type Voice } from "@/hooks/use-voice";
import { actionsFor, defaultValues, describeLab, TEMPLATE_LIST, TEMPLATES, type TemplateDef } from "@/labs/templates";
import type { LabSpec, ParamValues } from "@/labs/types";
import type { Analysis } from "@/lib/analyze";
import { generateOrganicLab, publishSharedLab, type OrganicGeneratorMethod } from "@/lib/api";
import { askDiagram } from "@/lib/ask";
import { useT } from "@/lib/i18n";
import { markDone, useProgress } from "@/lib/progress";
import { buildOfflinePack, saveExperimentAttempt, triggerOfflineDownload } from "@/lib/savedLabs";
import { cn } from "@/lib/utils";
import { trackActivity } from "@/lib/observability";
import type { CameraCommand, LabTicks } from "@/components/lab/LabCanvas";
import type { TutorAction } from "@/lib/ask";
import { AskPanel, ControlsPanel, MissionsPanel, PartsPanel, type ChatMessage, type MissionView } from "./LabPanels";
import { CircuitGraphs, CircuitMeasurements, CircuitParametersPanel, ExperimentTransport, circuitExplanation } from "./CircuitMeasurements";
import { useCircuitExperiment } from "./useCircuitExperiment";
import { TemplateGraph } from "./TemplateGraph";

const LabCanvas = lazy(() => import("@/components/lab/LabCanvas"));

type Tab = "controls" | "parameters" | "parts" | "ask";

const STRIPE = { physics: "var(--sky-deep)", biology: "var(--ochre-deep)", chemistry: "var(--blush-deep)", other: "var(--sky-deep)" } as const;

function initialTicks(spec: LabSpec): LabTicks {
  // Fire the neuron and drip the indicator once as soon as the lab appears.
  return Object.fromEntries(actionsFor(spec).map((a) => [a.id, a.id === "stimulate" || a.id === "drop" ? 1 : 0]));
}

/** The diagram the student gave us, with the highlighted part outlined. Folds away so it never hides the model. */
function SourceCard({ imageUrl, spec, highlight }: { imageUrl: string; spec: LabSpec; highlight: string | null }) {
  const tr = useT();
  const [open, setOpen] = useState(true);
  const part = spec.parts.find((p) => p.id === highlight);
  if (!imageUrl) return null;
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
  initialValues,
  imageUrl,
  voice,
  onNew,
  onPickTemplate,
  onOpenSample,
}: {
  analysis: Analysis;
  initialValues?: ParamValues;
  imageUrl: string;
  voice: Voice;
  onNew: () => void;
  onPickTemplate: (id: TemplateDef["id"]) => void;
  onOpenSample: (id: TemplateDef["id"]) => void;
}) {
  const [spec, setSpec] = useState<LabSpec>(analysis.spec);
  const [specNote, setSpecNote] = useState<string>(analysis.note);
  const validation = analysis.validation ?? spec.simulationValidation;
  const circuit = useCircuitExperiment(spec, validation?.scientificReview === "unverified_circuit" ||
    validation?.assemblyStatus === "partial");
  const [organicMode, setOrganicMode] = useState<"default" | OrganicGeneratorMethod>("default");
  const [organicBusy, setOrganicBusy] = useState<OrganicGeneratorMethod | null>(null);
  const [organicError, setOrganicError] = useState<string | null>(null);
  const organicCache = useRef<Partial<Record<"default" | OrganicGeneratorMethod, { spec: LabSpec; note: string }>>>({
    default: { spec: analysis.spec, note: analysis.note },
  });
  const [values, setValues] = useState<ParamValues>(() => ({ ...defaultValues(analysis.spec), ...(initialValues ?? {}) }));
  const [savedNotice, setSavedNotice] = useState(false);
  const [packingOffline, setPackingOffline] = useState(false);
  const [ticks, setTicks] = useState<LabTicks>(() => initialTicks(analysis.spec));
  const [highlight, setHighlight] = useState<string | null>(null);
  const [phase, setPhase] = useState<"materialize" | "lab">("materialize");
  const [tab, setTab] = useState<Tab>("controls");
  const [voiceOn, setVoiceOn] = useState(true);
  const [tour, setTour] = useState(-1);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [busy, setBusy] = useState(false);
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
    setSpecNote(analysis.note);
    setOrganicMode("default");
    setOrganicBusy(null);
    setOrganicError(null);
    organicCache.current = { default: { spec: analysis.spec, note: analysis.note } };
    setValues({ ...defaultValues(analysis.spec), ...(initialValues ?? {}) });
    setTicks(initialTicks(analysis.spec));
    setHighlight(null);
    setTour(-1);
    setMessages([]);
    stop();
  }, [analysis, initialValues, stop]);

  const readout = useMemo(() => describeLab(spec, values), [spec, values]);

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
  const isPopup = spec.template === "generic" && !spec.scene?.length && !spec.model && !spec.modelUrl;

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
      trackActivity("part_select");
      setTour(-1);
      setHighlight((h) => (h === id ? null : id));
      setTab((t) => (t === "ask" ? t : "parts"));
      const part = spec.parts.find((p) => p.id === id);
      if (part && highlight !== id) sayRef.current(part.narration || part.name);
    },
    [spec.parts, highlight],
  );
  const selectModelPart = (id: string) => {
    const part = spec.parts.find(part => part.id === id);
    if (!busy && circuit.toggleSwitch(id)) {
      setHighlight(id);
      setTour(-1);
      setTab("parameters");
      return;
    }
    selectPart(id);
    if (part?.geometry || part?.motion || circuit.controls.some(control => control.partId === id)) setTab("parameters");
  };
  const inspected = spec.parts.find(part => part.id === highlight);
  const inspectedCircuitControls = circuit.controls.filter(control => control.partId === highlight);
  const inspectedParameters = inspected?.motion ? spec.params.filter(param =>
    [inspected.motion?.amplitude, inspected.motion?.speed].some(formula => String(formula).split(/[^\w]+/).includes(param.id))) : [];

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
    for (const a of actions) {
      if (a.type === "highlight") setHighlight(a.part);
      else if (a.type === "focus") {
        cam({ kind: "focus", part: a.part });
        focused = true;
      } else if (a.type === "set") setValues((v) => ({ ...v, [a.param]: a.value }));
      else if (a.type === "trigger") setTicks((t) => ({ ...t, [a.action]: (t[a.action] ?? 0) + 1 }));
      else if (a.type === "rotate") setTimeout(() => cam({ kind: "rotate" }), focused ? 1400 : 0);
    }
  };

  const ask = async (q: string) => {
    trackActivity("tutor_question");
    const history = messages.map((m) => ({ role: m.role, text: m.text }));
    setMessages((m) => [...m, { role: "you", text: q }]);
    setBusy(true);
    setTour(-1);
    const selectPartFocus = (id: string) => {
      setHighlight(id);
      cam({ kind: "focus", part: id });
    };
    try {
      const a = await askDiagram(spec, { ...values, ...ticks }, q, voice.language, history, circuit.current ?? undefined, circuit.sample);
      const replacement = a.actions.find((action) => action.type === "replace_component");
      const settings = a.actions.filter((action): action is Extract<TutorAction, { type: "set" }> => action.type === "set");
      let answer = a.answer;
      if (replacement) {
        answer = await circuit.replace(replacement, selectPartFocus).catch((error) => (error as Error).message);
      } else if (circuit.current && settings.length) {
        answer = await circuit.setFromChat(settings, selectPartFocus).catch((error) => (error as Error).message);
      } else {
        runActions(a.actions);
      }
      setMessages((m) => [...m, { role: "tutor", text: answer, via: a.via }]);
      // In conversation mode Bubbles listens again as soon as it has finished speaking.
      say(answer, { localized: a.via === "ai", onEnd: conversationRef.current && voiceOnRef.current ? () => talkRef.current() : undefined });
    } finally {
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

  const switchOrganicGenerator = async (mode: "default" | OrganicGeneratorMethod) => {
    setOrganicError(null);
    if (mode === organicMode) return;
    const cached = organicCache.current[mode];
    if (cached) {
      setOrganicMode(mode);
      setSpec(cached.spec);
      setSpecNote(cached.note);
      setHighlight(null);
      return;
    }
    if (mode === "default" || !imageUrl) return;
    setOrganicBusy(mode);
    try {
      const next = await generateOrganicLab({ imageUrl, method: mode, spec: organicCache.current.default?.spec ?? spec });
      organicCache.current[mode] = next;
      setOrganicMode(mode);
      setSpec(next.spec);
      setSpecNote(next.note);
      setValues((prev) => ({ ...defaultValues(next.spec), ...prev }));
      setHighlight(null);
    } catch (e) {
      const msg = (e as Error)?.message ?? String(e);
      setOrganicError(msg.length > 140 ? `${msg.slice(0, 140)}…` : msg);
    } finally {
      setOrganicBusy(null);
    }
  };

  return (
    <div className="space-y-4">
      <p className="sr-only" aria-live="polite">
        {announcement}
      </p>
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
          <Button
            variant="glassSky"
            className="min-h-11"
            onClick={() => {
              void publishSharedLab({ spec, values, imageUrl, note: specNote }).then((remote) =>
                saveExperimentAttempt({
                  spec,
                  values,
                  imageUrl,
                  storageBackend: remote?.storageBackend,
                  s3Uri: remote?.s3Uri,
                }),
              ).then(() => {
                setSavedNotice(true);
                setTimeout(() => setSavedNotice(false), 2400);
              });
            }}
          >
            {savedNotice ? <BookmarkCheck /> : <BookmarkPlus />} {savedNotice ? "Saved" : "Save"}
          </Button>
          <Button
            variant="glass"
            className="min-h-11"
            disabled={packingOffline}
            onClick={() => {
              setPackingOffline(true);
              void buildOfflinePack(spec, values, imageUrl)
                .then((pack) => triggerOfflineDownload(pack))
                .finally(() => setPackingOffline(false));
            }}
            title="Download self-contained offline experiment (.paper2lab.json)"
          >
            <Download /> Offline
          </Button>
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
      <div className="grid gap-4 lg:h-[calc(100dvh-15.5rem)] lg:min-h-[30rem] lg:grid-cols-[minmax(0,1fr)_24rem]">
        {/* 3D stage */}
        <div
          className="glass-panel sticky top-[4.5rem] z-10 h-[44dvh] min-h-[16rem] overflow-hidden rounded-[2rem] bg-background bg-gradient-to-b from-white/40 to-sky/20 lg:relative lg:top-0 lg:z-0 lg:h-full"
          data-testid="lab-model"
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
              onSelect={selectModelPart}
              popup={analysis.segmentation.regions.length > 0 && imageUrl ? { seg: analysis.segmentation, aspect: analysis.segmentation.aspect, imageUrl } : undefined}
              partNames={partNames}
              runKey={runKey}
              camera={camera}
              onPhase={setPhase}
              circuit={circuit.composition}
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

        {/* Side panel */}
        <div className="glass-panel thin-scroll flex flex-col rounded-[2rem] p-4 md:p-5 lg:h-full lg:overflow-y-auto lg:overscroll-contain">
          <details open={validation?.assemblyStatus === "partial" || undefined}
            className="group rounded-2xl bg-white/45 px-3 py-2 text-xs font-semibold text-ink/60">
            <summary className="flex cursor-pointer list-none items-center gap-1.5 font-bold text-ink/70">
              <Info className="size-3.5" /> {tr("How this lab was made")}
            </summary>
            <p className="mt-1.5">{tr(specNote)}</p>
            {validation?.assumptions?.map(item => <p key={item} className="mt-1.5">{item}</p>)}
            {validation?.warnings?.map(item => <p key={item} className="mt-1.5">{item}</p>)}
            {spec.attribution && (
              <p className="mt-1.5 rounded-lg bg-white/60 px-2 py-1 text-[11px] text-ink/80">
                <span className="font-bold">Source & License:</span> {spec.attribution}
                {spec.licenseName ? ` (${spec.licenseName})` : ""}
              </p>
            )}
          </details>

          {spec.subject === "biology" && Boolean(imageUrl) && (
            <div className="mt-3 rounded-2xl bg-ochre/35 p-2.5">
              <div className="flex items-center justify-between gap-2 px-0.5">
                <p className="text-[11px] font-extrabold uppercase tracking-wider text-ink/75">{tr("3D Biology Generator")}</p>
                {organicBusy && <span className="text-[11px] font-bold text-blush-deep">{tr("Building 3D…")}</span>}
              </div>
              <div className="mt-1.5 grid grid-cols-3 gap-1 rounded-full bg-white/65 p-1">
                {(
                  [
                    { id: "default", label: "Default / NIH" },
                    { id: "trellis", label: "TRELLIS 2.0 (HF)" },
                    { id: "blender_organic", label: "Blender Organic" },
                  ] as const
                ).map((opt) => (
                  <button
                    key={opt.id}
                    type="button"
                    disabled={organicBusy !== null}
                    onClick={() => void switchOrganicGenerator(opt.id)}
                    className={cn(
                      "min-h-8 rounded-full px-2 py-1 text-[11px] font-bold transition-all disabled:opacity-60",
                      organicMode === opt.id ? "tube-fill liq-ochre text-ink shadow-sm" : "text-ink/65 hover:text-ink",
                    )}
                  >
                    {organicBusy === opt.id ? tr("Generating…") : tr(opt.label)}
                  </button>
                ))}
              </div>
              {organicError && <p className="mt-1.5 px-1 text-[11px] font-semibold text-blush-deep">{organicError}</p>}
            </div>
          )}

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

          <div role="tablist" aria-label={tr("Lab panels")} className="mt-3 grid grid-cols-2 gap-1 rounded-2xl bg-white/50 p-1 min-[480px]:grid-cols-4">
            {(
              [
                { id: "controls", label: "Experiment", icon: FlaskConical },
                { id: "parameters", label: "Controls", icon: FlaskConical },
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
            {tab === "parameters" && inspected && <section className="mb-3 rounded-xl bg-white/65 p-3">
              <h3 className="font-display font-bold">{inspected.name}</h3>
              <p className="text-sm text-ink/75">{inspected.short || inspected.narration}</p>
              {inspected.geometry && <p className="mt-1 text-xs text-ink/70">
                Estimated size {inspected.geometry.size.map(value => Number(value.toPrecision(3))).join(" × ")} schematic units
              </p>}
            </section>}
            {(tab === "controls" || tab === "parameters") && circuit.current && (
              <div className="space-y-4">
                <CircuitMeasurements circuit={circuit.current} sample={circuit.sample} highlight={highlight} onProbe={setHighlight} />
                <ExperimentTransport playback={circuit.playback} ready={circuit.rendered !== undefined || !circuit.replacements.size} millisecondReplay={circuit.playback.duration < 0.5} />
                <CircuitParametersPanel
                  controls={tab === "parameters" && inspectedCircuitControls.length ? inspectedCircuitControls : circuit.controls}
                  components={circuit.current.graph.components}
                  busy={busy}
                  ready={true}
                  onChange={circuit.setParameter}
                  onSwap={circuit.swapComponent}
                />
                {tab === "parameters" && inspectedCircuitControls.length > 0 &&
                  <Button size="sm" onClick={() => setHighlight(null)}>Show all controls</Button>}
                <div className="flex flex-wrap gap-2">
                  <Button size="sm" variant="glass" disabled={busy || !circuit.canUndo} onClick={circuit.undo}>Undo swap</Button>
                  <Button size="sm" variant="glass" disabled={busy} onClick={circuit.resetParameters}>Reset values</Button>
                  <Button size="sm" variant="glass" disabled={busy} onClick={circuit.restore}>Restore circuit</Button>
                </div>
                <label className="flex items-center gap-2 rounded-xl bg-white/60 px-3 py-2 text-xs font-bold text-ink">
                  <input type="checkbox" checked={circuit.flow} onChange={(e) => circuit.setFlow(e.target.checked)} />
                  Show current flow inside wires
                </label>
                {circuit.notice && <p role="status" className="text-xs font-semibold text-ink">{circuit.notice}</p>}
                <div className="space-y-1.5 rounded-2xl bg-white/55 p-3">
                  <p className="text-xs font-bold text-ink/75">{circuitExplanation(circuit.current).summary}</p>
                  {circuitExplanation(circuit.current).equations.map((eq) => (
                    <p key={eq} className="rounded-lg bg-white/80 px-2 py-1 font-mono text-xs text-ink">{eq}</p>
                  ))}
                </div>
                <CircuitGraphs circuit={circuit.current} playback={circuit.playback} />
              </div>
            )}
            {tab === "controls" && !circuit.current && (
              <div className="mb-5">
                <MissionsPanel missions={missions} justDone={justDone} next={nextLabs} onOpenLab={(id) => onOpenSample(id as TemplateDef["id"])} onUpload={onNew} />
              </div>
            )}
            {(tab === "controls" || tab === "parameters") && !circuit.current && (<>
              <ControlsPanel
                spec={tab === "parameters" && inspectedParameters.length ? { ...spec, params: inspectedParameters } : spec}
                values={values}
                readout={readout}
                actions={actionsFor(spec)}
                onChange={(id, v) => { trackActivity("parameter_change"); setValues((prev) => ({ ...prev, [id]: v })); }}
                onAction={(id) => { trackActivity("simulation_action"); setTicks((t) => ({ ...t, [id]: (t[id] ?? 0) + 1 })); }}
              />
              {validation?.simulation === "formulas" &&
                <section className="mt-4 space-y-3">
                  <Button size="sm" onClick={() => setValues(defaultValues(spec))}>Reset parameters</Button>
                  <TemplateGraph spec={spec} values={values} simulationTime={0} />
                </section>}
              {tab === "parameters" && !spec.params.length && !actionsFor(spec).length &&
                <p className="mt-2 text-sm text-ink/70">This diagram supports part inspection. No numerical controls are available.</p>}
            </>)}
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
