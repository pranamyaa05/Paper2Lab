import { useEffect, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { StudyBuddy } from "@/components/ui/StudyBuddy";
import type { TemplateDef } from "@/labs/templates";
import { useT } from "@/lib/i18n";
import { cn } from "@/lib/utils";

type LabId = TemplateDef["id"];

/** Greetings chalked on the board. Tapping one switches the whole page (and the voice) to that language. */
const GREETINGS = [
  { code: "kn-IN", text: "ನಮಸ್ಕಾರ", font: "Noto Sans Kannada", name: "Kannada" },
  { code: "hi-IN", text: "नमस्ते", font: "Noto Sans Devanagari", name: "Hindi" },
  { code: "ta-IN", text: "வணக்கம்", font: "Noto Sans Tamil", name: "Tamil" },
  { code: "te-IN", text: "స్వాగతం", font: "Noto Sans Telugu", name: "Telugu" },
  { code: "bn-IN", text: "স্বাগতম", font: "Noto Sans Bengali", name: "Bengali" },
  { code: "gu-IN", text: "સ્વાગત", font: "Noto Sans Gujarati", name: "Gujarati" },
  { code: "ml-IN", text: "സ്വാഗതം", font: "Noto Sans Malayalam", name: "Malayalam" },
  { code: "pa-IN", text: "ਸਤ ਸ੍ਰੀ ਅਕਾਲ", font: "Noto Sans Gurmukhi", name: "Punjabi" },
  { code: "en-IN", text: "Hello", font: "Nunito", name: "English" },
] as const;

const CHALK = "oklch(0.97 0.008 95)";

const C = {
  // the room: warm cream wall, pastel sage band, pale tan floor: the same crayon colours as the title
  wall: "oklch(0.985 0.014 88)",
  dado: "oklch(0.92 0.05 150)",
  dadoLine: "oklch(0.84 0.07 150)",
  floor: "oklch(0.9 0.06 80)",
  plank: "oklch(0.84 0.07 75)",
  board: "oklch(0.33 0.008 260)",
  frame: "oklch(0.76 0.07 62)",
  tray: "oklch(0.68 0.07 60)",
  wood: "oklch(0.78 0.08 62)",
  woodDark: "oklch(0.68 0.08 58)",
  paper: "oklch(0.995 0.006 225)",
  ink: "oklch(0.42 0.04 258)",
  sky: "oklch(0.88 0.06 232)",
  skyDeep: "oklch(0.74 0.09 232)",
  blush: "oklch(0.9 0.06 8)",
  blushDeep: "oklch(0.76 0.1 8)",
  ochre: "oklch(0.92 0.08 88)",
  ochreDeep: "oklch(0.8 0.12 82)",
  green: "oklch(0.78 0.1 150)",
  pin: "oklch(0.74 0.12 20)",
  glass: "oklch(0.94 0.035 225)",
  liquid: "oklch(0.82 0.08 232)",
};

/** A tappable, keyboard-friendly group inside the SVG. */
function Hit({ label, onActivate, onHint, children, className }: { label: string; onActivate: () => void; onHint: (text: string | null) => void; children: ReactNode; className?: string }) {
  const key = (e: KeyboardEvent) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      onActivate();
    }
  };
  return (
    <g
      role="button"
      tabIndex={0}
      aria-label={label}
      className={cn("scene-hit", className)}
      onClick={onActivate}
      onKeyDown={key}
      onMouseEnter={() => onHint(label)}
      onMouseLeave={() => onHint(null)}
      onFocus={() => onHint(label)}
      onBlur={() => onHint(null)}
    >
      {children}
    </g>
  );
}

/**
 * A government-school classroom you can play with: tap a language on the blackboard and the whole page changes
 * language, tap a poster or a piece of lab equipment to open that lab, tap Bubbles to hear it speak.
 */
export function ClassroomScene({
  language,
  onLanguage,
  onSample,
  onBuddy,
  speaking,
}: {
  language: string;
  onLanguage: (code: string) => void;
  onSample: (id: LabId) => void;
  onBuddy: () => void;
  speaking: boolean;
}) {
  const tr = useT();
  const [hint, setHint] = useState<string | null>(null);
  // A hint written in the old language would be stale after a switch.
  useEffect(() => setHint(null), [language]);
  // On a phone the full room is too small to tap: zoom into the blackboard and the table.
  const [compact, setCompact] = useState(false);
  useEffect(() => {
    const q = window.matchMedia("(max-width: 639px)");
    const sync = () => setCompact(q.matches);
    sync();
    q.addEventListener("change", sync);
    return () => q.removeEventListener("change", sync);
  }, []);
  const [fresh, setFresh] = useState(() => {
    try {
      return !localStorage.getItem("p2l-lang");
    } catch {
      return false;
    }
  });
  const firstLang = useRef(language);
  useEffect(() => {
    if (language !== firstLang.current) setFresh(false);
  }, [language]);
  const open = (id: LabId, name: string) => ({ label: tr("Open the {name} lab", { name: tr(name) }), onActivate: () => onSample(id), onHint: setHint });
  return (
    <div className="relative">
      <svg
        viewBox={compact ? "132 14 416 340" : "0 0 680 400"}
        preserveAspectRatio="xMidYMax meet"
        className={cn("block w-full overflow-visible", compact ? "h-auto" : "h-[clamp(320px,44vw,600px)]")} role="group" aria-label={tr("A classroom: tap a language on the blackboard, a poster, or the lab equipment")}>
        {/* room */}
        <rect x="-3000" y="0" width="6680" height="300" fill={C.wall} />
        <rect x="-3000" y="214" width="6680" height="86" fill={C.dado} />
        <rect x="-3000" y="212" width="6680" height="4" fill={C.dadoLine} />
        <rect x="-3000" y="300" width="6680" height="400" fill={C.floor} />
        <path d="M-3000 322H3680M-3000 348H3680M-3000 378H3680M-3000 410H3680" stroke={C.plank} strokeWidth="1" fill="none" />

        {/* extras that appear on wide screens: a window with sunlight, a wall clock, and a cupboard of books */}
        <g aria-hidden>
          <rect x="-170" y="40" width="120" height="150" rx="6" fill={C.frame} />
          <rect x="-162" y="48" width="104" height="134" rx="3" fill="oklch(0.93 0.05 232)" />
          <path d="M-110 48V182M-162 115H-58" stroke={C.frame} strokeWidth="5" />
          <circle cx="-136" cy="78" r="11" fill="oklch(0.95 0.12 95)" />
          <rect x="-176" y="188" width="132" height="8" rx="3" fill={C.tray} />
          <polygon points="-150,300 -60,300 -20,400 -190,400" fill="oklch(0.97 0.09 95)" opacity="0.35" />
          <circle cx="-18" cy="40" r="0" fill="none" />
          <circle cx="760" cy="62" r="24" fill={C.paper} stroke={C.frame} strokeWidth="5" />
          <path d="M760 62V46M760 62l11 6" stroke={C.ink} strokeWidth="2.5" strokeLinecap="round" fill="none" />
          <rect x="716" y="112" width="104" height="188" rx="4" fill={C.frame} />
          <rect x="722" y="118" width="92" height="84" rx="2" fill={C.wall} />
          <rect x="722" y="206" width="92" height="88" rx="2" fill={C.wall} />
          <path d="M726 202V150M734 202V158M742 202V146M750 202V160M758 202V152M766 202V148" stroke={C.skyDeep} strokeWidth="6" />
          <path d="M770 202V150M778 202V156M786 202V146M794 202V158" stroke={C.blushDeep} strokeWidth="6" />
          <path d="M726 292V240M734 292V248M742 292V236M750 292V250" stroke={C.ochreDeep} strokeWidth="6" />
          <path d="M758 292V244M766 292V252M774 292V238" stroke={C.green} strokeWidth="6" />
        </g>

        {/* blackboard */}
        <rect x="146" y="22" width="388" height="186" rx="8" fill={C.frame} />
        <defs>
          <filter id="chalk" x="-5%" y="-5%" width="110%" height="110%">
            <feTurbulence type="fractalNoise" baseFrequency="0.85" numOctaves="2" seed="7" result="grain" />
            <feDisplacementMap in="SourceGraphic" in2="grain" scale="1.8" result="rough" />
            <feColorMatrix in="grain" type="matrix" values="0 0 0 0 0  0 0 0 0 0  0 0 0 0 0  0 0 0 -2.2 1.9" result="speck" />
            <feComposite in="rough" in2="speck" operator="in" />
          </filter>
          <filter id="dust" x="-10%" y="-10%" width="120%" height="120%">
            <feTurbulence type="fractalNoise" baseFrequency="0.012 0.03" numOctaves="3" seed="3" result="cloud" />
            <feColorMatrix in="cloud" type="matrix" values="0 0 0 0 1  0 0 0 0 1  0 0 0 0 1  0 0 0 1.6 -0.55" />
          </filter>
        </defs>
        <rect x="156" y="32" width="368" height="166" rx="4" fill={C.board} />
        <rect x="156" y="32" width="368" height="166" rx="4" fill="white" opacity="0.1" filter="url(#dust)" />
        <rect x="142" y="208" width="396" height="9" rx="3" fill={C.tray} />
        <rect x="166" y="205" width="14" height="4" rx="1" fill={CHALK} />
        <rect x="186" y="205" width="10" height="4" rx="1" fill="oklch(0.9 0.1 88)" />
        <rect x="486" y="205" width="12" height="4" rx="1" fill="oklch(0.88 0.08 5)" />
        {GREETINGS.map((g, i) => {
          const cx = 232 + (i % 3) * 108;
          const cy = 84 + Math.floor(i / 3) * 40;
          const active = language === g.code;
          return (
            <g key={g.code} transform={`translate(${cx} ${cy})`}>
              <Hit label={tr("Switch to {name}", { name: g.name })} onActivate={() => onLanguage(g.code)} onHint={setHint} className="scene-chalk">
                <rect x="-50" y="-24" width="100" height="34" rx="14" fill="transparent" stroke={active ? CHALK : "transparent"} strokeWidth="2.5" />
                {fresh && !active && <rect x="-48" y="-22" width="96" height="30" rx="13" fill="none" stroke={CHALK} strokeWidth="1.6" strokeDasharray="5 5" className="chip-ring" style={{ animationDelay: `${i * 0.25}s` }} />}
                <text textAnchor="middle" className="t" filter="url(#chalk)" style={{ fill: CHALK, fontSize: g.code === "pa-IN" ? 15 : 18, fontFamily: `'${g.font}', Nunito, sans-serif`, fontWeight: active ? 800 : 600 }}>
                  {g.text}
                </text>
              </Hit>
            </g>
          );
        })}

        {/* teacher's table with equipment */}
        <g>
          <rect x="226" y="262" width="228" height="12" rx="3" fill={C.wood} />
          <rect x="232" y="274" width="216" height="14" fill={C.woodDark} />
          <rect x="238" y="288" width="9" height="30" fill={C.woodDark} />
          <rect x="433" y="288" width="9" height="30" fill={C.woodDark} />
          <rect x="226" y="300" width="228" height="2" fill="none" />

          <Hit {...open("animal-cell", "Cell")}>
            <rect x="244" y="256" width="30" height="6" rx="1.5" fill={C.ink} />
            <rect x="253" y="232" width="9" height="20" rx="1" fill="oklch(0.66 0.04 255)" />
            <rect x="254" y="226" width="7" height="7" rx="1" fill={C.ink} />
            <rect x="248" y="251" width="22" height="3" fill="oklch(0.66 0.04 255)" />
            <path d="M268 256q11-4 7-24" fill="none" stroke={C.ink} strokeWidth="3" strokeLinecap="round" />
          </Hit>

          <g className="scene-wobble" aria-hidden>
            <circle cx="304" cy="244" r="15" fill={C.sky} />
            <ellipse cx="298" cy="240" rx="5.5" ry="4" fill={C.green} />
            <ellipse cx="311" cy="249" rx="6" ry="4" fill={C.green} />
            <path d="M289 244a15 15 0 0 0 30 0" fill="none" stroke={C.woodDark} strokeWidth="1.5" />
            <rect x="297" y="258" width="14" height="4" rx="1" fill={C.woodDark} />
          </g>

          <rect x="336" y="254" width="34" height="8" fill={C.pin} />
          <rect x="339" y="246" width="29" height="8" fill={C.ochreDeep} />
          <rect x="334" y="238" width="35" height="8" fill={C.skyDeep} />

          <Hit {...open("electrolysis", "Electrolysis")}>
            <polygon points="384,262 405,262 403,238 386,238" fill={C.glass} stroke={C.skyDeep} strokeWidth="1.2" strokeLinejoin="round" />
            <polygon points="385,262 404,262 403,250 386,250" fill={C.liquid} />
          </Hit>
          <Hit {...open("phenolphthalein", "Indicator")}>
            <polygon points="413,262 433,262 425,244 425,232 421,232 421,244" fill="oklch(0.92 0.05 5)" stroke={C.blushDeep} strokeWidth="1.2" strokeLinejoin="round" />
            <polygon points="414,262 432,262 428,252 418,252" fill={C.blushDeep} opacity="0.75" />
          </Hit>
        </g>

        {/* plant */}
        <g>
          <path d="M120 316l8 -26h20l8 26z" fill={C.blushDeep} opacity="0.9" />
          <path d="M138 290C128 270 118 268 112 258C126 258 136 268 138 290ZM138 290C140 268 150 258 162 256C158 272 148 282 138 290ZM138 290C138 270 138 258 138 246C146 262 142 276 138 290Z" fill={C.green} />
        </g>

        {/* floor shadow under the table */}
        <ellipse cx="340" cy="322" rx="120" ry="7" fill="oklch(0.6 0.05 65)" opacity="0.2" />

        {/* Bubbles: tap to hear a welcome in the chosen language */}
        <Hit label={tr("Bubbles, your study buddy. Tap to hear a welcome.")} onActivate={onBuddy} onHint={(h) => setHint(h ? tr("Tap Bubbles to hear a welcome") : null)}>
          <svg x="468" y="262" width="84" height="84" viewBox="0 0 120 120">
            <StudyBuddy mood="idle" speaking={speaking} className="h-full w-full" />
          </svg>
        </Hit>
      </svg>

      <p aria-live="polite" className="pointer-events-none absolute inset-x-0 top-1 flex justify-center">
        <span className={cn("glass-panel rounded-full px-3.5 py-1 text-xs font-extrabold text-ink transition-opacity duration-200", hint ? "opacity-100" : "opacity-0")}>{hint ?? " "}</span>
      </p>
    </div>
  );
}
