import { useLite } from "@/lib/perf";
import { ArrowDown, Camera, Clipboard, ImageUp, MessageCircleQuestion, MoveRight, Rotate3d, ScanLine } from "lucide-react";
import { lazy, Suspense, useEffect, useRef, useState } from "react";
import { AnimatedTitle } from "@/components/sections/AnimatedTitle";
import { ClassroomScene } from "@/components/sections/ClassroomScene";
import { SampleThumb } from "@/components/studio/SampleThumb";
import { Button } from "@/components/ui/Button";
import { useVoice } from "@/hooks/use-voice";
import type { TemplateDef } from "@/labs/templates";
import { fileToDataUrl } from "@/lib/image";
import { useT } from "@/lib/i18n";
import { cn } from "@/lib/utils";

const HeroScene = lazy(() => import("./HeroScene"));

/** Mount children only once they scroll near the screen, so the 3D scene never slows the first paint on a cheap phone. */
function OnView({ children, className }: { children: React.ReactNode; className?: string }) {
  const ref = useRef<HTMLDivElement>(null);
  const [seen, setSeen] = useState(false);
  useEffect(() => {
    const el = ref.current;
    if (!el || seen) return;
    const io = new IntersectionObserver(([e]) => e?.isIntersecting && setSeen(true), { rootMargin: "300px" });
    io.observe(el);
    return () => io.disconnect();
  }, [seen]);
  return (
    <div ref={ref} className={className}>
      {seen ? children : null}
    </div>
  );
}

const STEPS = [
  { icon: ScanLine, title: "Snap or upload", body: "Any diagram from any chapter." },
  { icon: Rotate3d, title: "Watch it come alive", body: "It rises off the page as a 3D model." },
  { icon: MessageCircleQuestion, title: "Experiment & ask", body: "Change things, see why, ask anything." },
];

export interface PickedImage {
  dataUrl: string;
  name: string;
}

/** The front door: one obvious way in (upload / photo / paste / drop) and one-tap sample labs. */
export function Hero({ onImage, onSample }: { onImage: (img: PickedImage) => void; onSample: (id: TemplateDef["id"]) => void }) {
  const tr = useT();
  const lite = useLite();
  const [run, setRun] = useState(false);
  const voice = useVoice();
  const fileInput = useRef<HTMLInputElement>(null);
  const cameraInput = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const take = async (file: File | undefined | null) => {
    if (!file) return;
    setError(null);
    try {
      onImage({ dataUrl: await fileToDataUrl(file), name: file.name || "photo.jpg" });
    } catch (e) {
      setError((e as Error).message);
    }
  };

  // Paste a screenshot anywhere on the page.
  useEffect(() => {
    const onPaste = (e: ClipboardEvent) => {
      const item = [...(e.clipboardData?.items ?? [])].find((i) => i.type.startsWith("image/"));
      if (item) void take(item.getAsFile());
    };
    window.addEventListener("paste", onPaste);
    return () => window.removeEventListener("paste", onPaste);
  });

  return (
    <section
      id="top"
      className="relative overflow-x-clip px-0 pb-14 pt-24 md:pt-28"
      onDragOver={(e) => {
        e.preventDefault();
        setDragging(true);
      }}
      onDragLeave={(e) => e.currentTarget === e.target && setDragging(false)}
      onDrop={(e) => {
        e.preventDefault();
        setDragging(false);
        void take(e.dataTransfer.files[0]);
      }}
    >
      {dragging && (
        <div className="pointer-events-none fixed inset-3 z-50 grid place-items-center rounded-[2.5rem] border-4 border-dashed border-sky-deep bg-sky/40 backdrop-blur-sm">
          <p className="font-display text-3xl font-extrabold text-ink">{tr("Drop your diagram here")}</p>
        </div>
      )}

      {/* The whole hero is the classroom: wall behind the title, floor at the bottom, fading into the page. */}
      <div className="hero-room relative -mt-24 pt-[4.5rem] md:-mt-28 md:pt-20">
        <div className="mx-auto max-w-5xl px-4 text-center md:px-8">
          <h1 aria-label={`Paper2Lab — ${tr("Turn any textbook diagram into a 3D lab you can play with")}`}>
            <AnimatedTitle />
          </h1>
        </div>
        <div className="mt-2">
          <ClassroomScene
            language={voice.language}
            onLanguage={voice.setLanguage}
            onSample={onSample}
            speaking={voice.speaking}
            onBuddy={() => voice.speak("Hello! Pick a poster to try a lab, or upload your own diagram, and I will help you understand it.")}
          />
        </div>
      </div>

      {/* The original hero, kept as it was: headline, upload, sample labs and the 2D → 3D card. */}
      <div id="upload" className="scroll-mt-24 px-4 pt-14 md:px-8">
        <div className="mx-auto grid max-w-7xl grid-cols-1 items-center gap-10 lg:grid-cols-[1.05fr_1fr] lg:gap-14">
          <div className="min-w-0">
            <span className="glass-panel inline-flex items-center gap-2 rounded-full px-3.5 py-1.5 text-xs font-extrabold uppercase tracking-[0.18em] text-sky-deep">
              <span className="size-2 rounded-full bg-blush-deep" /> {tr("Your science textbook, in 3D")}
            </span>
            <h2 className="mt-5 font-display text-[clamp(2.6rem,6vw,4.6rem)] font-extrabold leading-[1.02] text-ink">
              {voice.language.startsWith("en") ? (
                <>
                  Turn any textbook diagram into a <span className="text-crayon-title">3D lab</span> you can play with
                </>
              ) : (
                tr("Turn any textbook diagram into a 3D lab you can play with")
              )}
            </h2>
            <p className="mt-5 max-w-xl text-lg leading-relaxed text-ink/75 md:text-xl">
              {tr("Snap a diagram from any chapter. Paper2Lab builds a moving model you can turn, test and ask questions about, in your own language.")}
            </p>

            {/* On phones the camera comes first: that's how students there will use it. */}
            <div className="mt-8 flex flex-col gap-3 sm:flex-row sm:flex-wrap">
              <Button variant="tubeBlush" size="lg" className="order-2 min-h-14 w-full px-8 text-lg sm:order-1 sm:w-auto" onClick={() => fileInput.current?.click()}>
                <ImageUp className="!size-5" /> {tr("Upload a diagram")}
              </Button>
              <Button variant="tubeSky" size="lg" className="order-1 min-h-14 w-full px-7 text-lg sm:order-2 sm:w-auto" onClick={() => cameraInput.current?.click()}>
                <Camera className="!size-5" /> {tr("Take a photo")}
              </Button>
            </div>
            <p className="mt-3 hidden items-center gap-1.5 text-sm font-semibold text-ink/60 sm:flex">
              <Clipboard className="size-4" /> {tr("You can also drop an image here or paste a screenshot.")}
            </p>
            {error && <p className="mt-3 inline-block rounded-xl bg-blush/70 px-3 py-2 text-sm font-bold text-ink">{error}</p>}
            <input ref={fileInput} type="file" accept="image/*" className="hidden" onChange={(e) => void take(e.target.files?.[0])} />
            <input ref={cameraInput} type="file" accept="image/*" capture="environment" className="hidden" onChange={(e) => void take(e.target.files?.[0])} />
          </div>

          {/* Before → after */}
          <div className="relative">
            <div className="glass-panel relative aspect-[5/4] overflow-hidden rounded-[2.5rem] bg-gradient-to-b from-white/50 to-sky/30">
              {lite && !run ? (
                <button type="button" onClick={() => setRun(true)} className="absolute inset-0 flex flex-col items-center justify-center gap-2 text-ink">
                  <span className="grid size-16 place-items-center rounded-full bg-white/90 text-2xl shadow-lg">▶</span>
                  <span className="text-sm font-extrabold">{tr("Tap to run the 3D lab")}</span>
                </button>
              ) : (
                <OnView className="absolute inset-0">
                  <Suspense fallback={null}>
                    <HeroScene />
                  </Suspense>
                </OnView>
              )}
              <span className="absolute right-5 top-5 rounded-full bg-white/80 px-3 py-1 text-xs font-extrabold uppercase tracking-wider text-sky-deep">● {tr("Live 3D lab")}</span>
            </div>
            <div className="animate-float-soft absolute -bottom-6 -left-2 w-32 rotate-[-6deg] sm:w-40 md:-left-8 md:w-52">
              <div className="glass-panel rounded-2xl p-2">
                <SampleThumb id="pulley-incline" className="block h-auto w-full rounded-xl bg-white" />
                <p className="px-1 pt-1.5 text-[11px] font-extrabold uppercase tracking-wider text-ink/60">{tr("Textbook page")}</p>
              </div>
              <MoveRight className="absolute -right-9 top-1/2 size-7 -translate-y-1/2 text-blush-deep" aria-hidden />
            </div>
          </div>
        </div>
      </div>

      <ol className="mx-auto mt-14 grid max-w-7xl gap-3 px-4 md:grid-cols-3 md:px-8">
        {STEPS.map((s, i) => (
          <li key={s.title} className="glass-panel flex items-center gap-4 rounded-3xl p-4">
            <span className={cn("glass-convex grid size-12 shrink-0 place-items-center rounded-2xl", ["tint-sky", "tint-ochre", "tint-blush"][i])}>
              <s.icon className="size-6" />
            </span>
            <div>
              <p className="font-display text-lg font-extrabold text-ink">
                <span className="mr-1.5 text-ink/35">{i + 1}</span>
                {tr(s.title)}
              </p>
              <p className="text-sm text-ink/65">{tr(s.body)}</p>
            </div>
          </li>
        ))}
      </ol>
      <div className="mt-8 flex justify-center">
        <a href="#story" className="flex items-center gap-1.5 rounded-full px-4 py-2 text-sm font-bold text-ink/60 hover:bg-white/60 hover:text-ink">
          {tr("See how it works")} <ArrowDown className="size-4" />
        </a>
      </div>
    </section>
  );
}
