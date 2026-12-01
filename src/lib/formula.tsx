import type { ReactNode } from "react";

const SYMBOLS: Record<string, string> = {
  "\\times": "×",
  "\\cdot": "·",
  "\\div": "÷",
  "\\pm": "±",
  "\\mp": "∓",
  "\\approx": "≈",
  "\\neq": "≠",
  "\\ne": "≠",
  "\\leq": "≤",
  "\\le": "≤",
  "\\geq": "≥",
  "\\ge": "≥",
  "\\propto": "∝",
  "\\infty": "∞",
  "\\rightarrow": "→",
  "\\to": "→",
  "\\leftarrow": "←",
  "\\leftrightarrow": "↔",
  "\\rightleftharpoons": "⇌",
  "\\degree": "°",
  "\\circ": "°",
  "\\alpha": "α",
  "\\beta": "β",
  "\\gamma": "γ",
  "\\delta": "δ",
  "\\Delta": "Δ",
  "\\epsilon": "ε",
  "\\theta": "θ",
  "\\Theta": "Θ",
  "\\lambda": "λ",
  "\\mu": "μ",
  "\\nu": "ν",
  "\\pi": "π",
  "\\rho": "ρ",
  "\\sigma": "σ",
  "\\Sigma": "Σ",
  "\\tau": "τ",
  "\\phi": "φ",
  "\\Phi": "Φ",
  "\\omega": "ω",
  "\\Omega": "Ω",
  "\\eta": "η",
  "\\sin": "sin",
  "\\cos": "cos",
  "\\tan": "tan",
  "\\log": "log",
  "\\ln": "ln",
};

const SUB_MAP: Record<string, string> = {
  "0": "₀", "1": "₁", "2": "₂", "3": "₃", "4": "₄",
  "5": "₅", "6": "₆", "7": "₇", "8": "₈", "9": "₉",
  "+": "₊", "-": "₋", "=": "₌", "(": "₍", ")": "₎",
  a: "ₐ", e: "ₑ", h: "ₕ", i: "ᵢ", j: "ⱼ", k: "ₖ",
  l: "ₗ", m: "ₘ", n: "ₙ", o: "ₒ", p: "ₚ", r: "ᵣ",
  s: "ₛ", t: "ₜ", u: "ᵤ", v: "ᵥ", x: "ₓ",
};

const SUP_MAP: Record<string, string> = {
  "0": "⁰", "1": "¹", "2": "²", "3": "³", "4": "⁴",
  "5": "⁵", "6": "⁶", "7": "⁷", "8": "⁸", "9": "⁹",
  "+": "⁺", "-": "⁻", "=": "⁼", "(": "⁽", ")": "⁾",
  n: "ⁿ", i: "ⁱ",
};

function stripLatexWrappers(raw: string): string {
  let s = raw.trim();
  if ((s.startsWith("$$") && s.endsWith("$$")) || (s.startsWith("\\[") && s.endsWith("\\]"))) {
    s = s.slice(2, -2).trim();
  } else if ((s.startsWith("$") && s.endsWith("$")) || (s.startsWith("\\(") && s.endsWith("\\)"))) {
    s = s.slice(1, -1).trim();
  }
  s = s.replace(/\\(?:text|mathrm|mathbf|mathit|operatorname)\{([^}]*)\}/g, "$1");
  s = s.replace(/\\sqrt\{([^}]*)\}/g, "√($1)");
  // Replace \frac{a}{b} iteratively for simple or lightly nested expressions
  for (let i = 0; i < 3; i++) {
    s = s.replace(/\\d?frac\{([^{}]+)\}\{([^{}]+)\}/g, (_, num: string, den: string) => {
      const n = /\s|[+\-*/]/.test(num.trim()) ? `(${num.trim()})` : num.trim();
      const d = /\s|[+\-*/]/.test(den.trim()) ? `(${den.trim()})` : den.trim();
      return `${n} / ${d}`;
    });
  }
  for (const [cmd, glyph] of Object.entries(SYMBOLS)) {
    const escaped = cmd.replace(/\\/g, "\\\\");
    s = s.replace(new RegExp(`${escaped}(?![A-Za-z])`, "g"), glyph);
  }
  s = s.replace(/\^\{\s*°\s*\}|\^°/g, "°");
  s = s.replace(/\\left|\\right/g, "");
  return s.replace(/\s+/g, " ").trim();
}

function toScriptUnicode(text: string, table: Record<string, string>): string | null {
  const mapped = [...text].map((ch) => table[ch]);
  return mapped.every(Boolean) ? mapped.join("") : null;
}

/**
 * Normalizes a LaTeX or Unicode scientific formula into clean plain Unicode text
 * suitable for readouts, aria labels, exports, and fallbacks.
 */
export function formatScienceFormula(raw: string): string {
  let s = stripLatexWrappers(raw);
  s = s.replace(/_\{([^{}]+)\}|_([A-Za-z0-9])/g, (_, braced?: string, single?: string) => {
    const token = (braced ?? single ?? "").trim();
    if (!token) return "";
    return toScriptUnicode(token, SUB_MAP) ?? `_${token}`;
  });
  s = s.replace(/\^\{([^{}]+)\}|\^([A-Za-z0-9])/g, (_, braced?: string, single?: string) => {
    const token = (braced ?? single ?? "").trim();
    if (!token) return "";
    return toScriptUnicode(token, SUP_MAP) ?? `^${token}`;
  });
  return s;
}

/**
 * Renders formulas with real HTML subscripts/superscripts (`F_e -> Fₑ` or `L_{effort} -> L` + `<sub>effort</sub>`).
 */
export function MathFormula({ text, className }: { text: string; className?: string }) {
  const cleaned = stripLatexWrappers(text);
  const parts: ReactNode[] = [];
  const tokenRe = /(_\{[^{}]+\}|_[A-Za-z0-9]|\^\{[^{}]+\}|\^[A-Za-z0-9])/g;
  let lastIndex = 0;
  let match: RegExpExecArray | null;
  let key = 0;

  while ((match = tokenRe.exec(cleaned)) !== null) {
    if (match.index > lastIndex) {
      parts.push(cleaned.slice(lastIndex, match.index));
    }
    const token = match[0];
    const isSub = token.startsWith("_");
    const inner = token.slice(1).replace(/^\{|\}$/g, "").trim();
    if (isSub) {
      parts.push(
        <sub key={key++} className="ml-[0.04em] text-[0.76em] font-semibold leading-none opacity-85">
          {inner}
        </sub>,
      );
    } else {
      parts.push(
        <sup key={key++} className="ml-[0.04em] text-[0.76em] font-semibold leading-none opacity-85">
          {inner}
        </sup>,
      );
    }
    lastIndex = match.index + token.length;
  }
  if (lastIndex < cleaned.length) {
    parts.push(cleaned.slice(lastIndex));
  }

  return <span className={className}>{parts.length > 0 ? parts : cleaned}</span>;
}
