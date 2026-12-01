import { useEffect, useState, type CSSProperties } from "react";
import { cn } from "@/lib/utils";

/**
 * The "Paper2Lab" wordmark as a child's wobbly handwriting: every letter is written in its own pastel crayon colour (picked from the
 * classroom: leaf green, sky, wood, blush, ochre), a little tilted and bouncing off the line, with soft crayon-rough edges. Pure SVG and CSS, light enough for cheap phones; visitors who prefer reduced motion see it finished.
 */
const FONT_FAMILY = '"Gochi Hand", "Segoe Print", "Bradley Hand", "Comic Sans MS", cursive';
const FONT: CSSProperties = { fontFamily: FONT_FAMILY, fontSize: 152 };

// One entry per letter: crayon colour, tilt in degrees, and how far it sits above (-) or below (+) the line.
const LETTERS = [
  { ch: "P", fill: "oklch(0.82 0.09 150)", edge: "oklch(0.68 0.1 150)", tilt: -5, off: 0 },
  { ch: "a", fill: "oklch(0.87 0.11 85)", edge: "oklch(0.74 0.12 80)", tilt: 4, off: -7 },
  { ch: "p", fill: "oklch(0.83 0.08 232)", edge: "oklch(0.7 0.09 232)", tilt: -3, off: 5 },
  { ch: "e", fill: "oklch(0.83 0.09 8)", edge: "oklch(0.7 0.11 8)", tilt: 6, off: -5 },
  { ch: "r", fill: "oklch(0.82 0.07 62)", edge: "oklch(0.68 0.08 62)", tilt: -4, off: 6 },
  { ch: "2", fill: "oklch(0.82 0.09 150)", edge: "oklch(0.68 0.1 150)", tilt: 5, off: -8 },
  { ch: "L", fill: "oklch(0.83 0.08 232)", edge: "oklch(0.7 0.09 232)", tilt: -6, off: 3 },
  { ch: "a", fill: "oklch(0.83 0.09 8)", edge: "oklch(0.7 0.11 8)", tilt: 3, off: -6 },
  { ch: "b", fill: "oklch(0.87 0.11 85)", edge: "oklch(0.74 0.12 80)", tilt: -4, off: 4 },
] as const;

export function AnimatedTitle() {
  const [go, setGo] = useState(false);

  // Start once the handwriting font is ready, so it never gets written in a fallback font first.
  useEffect(() => {
    let alive = true;
    const start = () => alive && setGo(true);
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      start();
      return;
    }
    Promise.race([document.fonts.load('152px "Gochi Hand"'), new Promise((r) => setTimeout(r, 2500))]).then(start, start);
    return () => {
      alive = false;
    };
  }, []);

  let prev = 0;
  return (
    <svg viewBox="0 18 760 192" className={cn("title3d mx-auto block h-auto w-full max-w-[46rem] overflow-visible", go && "go")} aria-hidden focusable="false">
      <defs>
        {/* a shaky hand (slow wobble) plus crayon grain (fine speckle) */}
        <filter id="crayon" x="-5%" y="-10%" width="110%" height="125%">
          <feTurbulence type="fractalNoise" baseFrequency="0.018" numOctaves="2" seed="4" result="wobble" />
          <feDisplacementMap in="SourceGraphic" in2="wobble" scale="7" result="shaky" />
          <feTurbulence type="fractalNoise" baseFrequency="0.95" numOctaves="3" seed="9" result="grain" />
          <feColorMatrix in="grain" type="matrix" values="0 0 0 0 0  0 0 0 0 0  0 0 0 0 0  0 0 0 -2.4 2.2" result="speck" />
          <feComposite in="shaky" in2="speck" operator="in" />
        </filter>
      </defs>

      <g filter="url(#crayon)">
        <text x="380" y="140" textAnchor="middle" style={FONT}>
          {LETTERS.map((l, k) => {
            const dy = l.off - prev;
            prev = l.off;
            return (
              <tspan key={k} className="pen" rotate={l.tilt} dy={dy} style={{ ["--k" as string]: k, fill: l.fill, stroke: l.edge } as CSSProperties}>
                {l.ch}
              </tspan>
            );
          })}
        </text>
      </g>
    </svg>
  );
}
