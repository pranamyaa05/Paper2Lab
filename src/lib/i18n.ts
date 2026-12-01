import { useSyncExternalStore } from "react";
import { getStatus, postJson } from "@/lib/api";

/**
 * One translation store for the whole interface. Screens call t("English text"); the English shows at once and is
 * swapped for the chosen language as soon as it is available. Numbers in a sentence are lifted out first, so
 * "Spins up to about 405 rpm" and "…about 320 rpm" share ONE cached translation and moving a slider costs nothing.
 * Translations are kept on the device, so a second visit (or a weak connection) shows the language instantly.
 */
const STORAGE = "p2l-i18n-v2:";
const NUMBER = /-?\d+(?:[.,]\d+)?/g;
const BATCH = 40;

const LANG_KEY = "p2l-lang";
function savedLanguage(): string {
  try {
    return localStorage.getItem(LANG_KEY) || "en-IN";
  } catch {
    return "en-IN";
  }
}
let language = savedLanguage();
let version = 0;
const listeners = new Set<() => void>();
const memory = new Map<string, Map<string, string>>(); // language -> template -> translation
const wanted = new Set<string>();
let timer: ReturnType<typeof setTimeout> | null = null;
let inflight = false;

const emit = () => {
  version += 1;
  listeners.forEach((l) => l());
};

function table(lang: string): Map<string, string> {
  let t = memory.get(lang);
  if (!t) {
    t = new Map();
    try {
      const raw = localStorage.getItem(STORAGE + lang);
      if (raw) for (const [k, v] of Object.entries(JSON.parse(raw) as Record<string, string>)) t.set(k, v);
    } catch {
      // storage unavailable: translations simply live in memory
    }
    memory.set(lang, t);
  }
  return t;
}

function persist(lang: string) {
  try {
    localStorage.setItem(STORAGE + lang, JSON.stringify(Object.fromEntries(table(lang))));
  } catch {
    // full or blocked: ignore
  }
}

/** "Spins to 405 rpm" -> ["Spins to {0} rpm", ["405"]] */
function lift(text: string): [string, string[]] {
  const nums: string[] = [];
  const template = text.replace(NUMBER, (m) => `{${nums.push(m) - 1}}`);
  return [template, nums];
}

const fill = (template: string, nums: string[]) => template.replace(/\{(\d+)\}/g, (m, i) => nums[Number(i)] ?? m);

function schedule() {
  if (timer || language.startsWith("en")) return;
  timer = setTimeout(() => {
    timer = null;
    void flush();
  }, 120);
}

/** Send every string we have not translated yet, in batches (the server caches each line too). */
async function flush(): Promise<void> {
  if (inflight || language.startsWith("en")) return;
  const lang = language;
  const t = table(lang);
  const todo = [...wanted].filter((s) => !t.has(s));
  if (!todo.length) return;
  inflight = true;
  try {
    if (!(await getStatus()).gemini) return;
    for (let i = 0; i < todo.length; i += BATCH) {
      const batch = todo.slice(i, i + BATCH);
      const r = await postJson<{ texts?: string[] }>("/api/v1/voice/translate", { texts: batch, language: lang, ui: true });
      batch.forEach((s, j) => {
        const tr = r.texts?.[j];
        // keep the translation only if it still has every number placeholder
        if (tr && tr !== s && (s.match(/\{\w+\}/g) ?? []).every((p) => tr.includes(p))) t.set(s, tr);
      });
      persist(lang);
      if (lang === language) emit();
    }
  } catch {
    // busy or offline: the English stays, and the next render asks again
  } finally {
    inflight = false;
    if (lang !== language || [...wanted].some((s) => !table(language).has(s))) setTimeout(() => schedule(), 4000);
  }
}

export function setUiLanguage(lang: string) {
  if (lang === language) return;
  language = lang;
  try {
    localStorage.setItem(LANG_KEY, lang);
  } catch {
    // not saved: the choice still applies for this visit
  }
  emit();
  schedule();
}

export const uiLanguage = () => language;

/** The chosen language, shared by the whole page (hero, lab and voice stay in step). */
export function useUiLanguage(): string {
  return useSyncExternalStore(
    (l) => (listeners.add(l), () => listeners.delete(l)),
    () => language,
  );
}

/** Translate one string now (English fallback) and register it so the next batch includes it. */
export function translateNow(text: string): string {
  if (!text || language.startsWith("en")) return text;
  const [template, nums] = lift(text);
  const hit = table(language).get(template);
  if (hit) return fill(hit, nums);
  if (/[A-Za-z]/.test(template)) {
    wanted.add(template);
    schedule();
  }
  return text;
}

/** Fill {name} slots after translating: t("Speak in {lang}", { lang }) */
function format(text: string, vars?: Record<string, string | number>) {
  return vars ? text.replace(/\{(\w+)\}/g, (m, k) => (k in vars ? String(vars[k]) : m)) : text;
}

export function useT() {
  const v = useSyncExternalStore(
    (l) => (listeners.add(l), () => listeners.delete(l)),
    () => version,
  );
  // `version` changes whenever new translations arrive, so memos can depend on it.
  return Object.assign((text: string, vars?: Record<string, string | number>) => format(translateNow(text), vars), { version: v });
}

/** Translate lines in the background so they are ready before they are shown or spoken. */
export function warmTranslations(texts: string[]) {
  if (language.startsWith("en")) return;
  for (const text of texts) translateNow(text);
}

/** Translate these lines now and wait for them (used before speaking). Resolves with whatever is available. */
export async function ensureTranslated(texts: string[], lang: string = language): Promise<void> {
  if (lang.startsWith("en")) return;
  const t = table(lang);
  const todo = [...new Set(texts.filter((x) => x && /[A-Za-z]/.test(x)).map((x) => lift(x)[0]))].filter((x) => !t.has(x));
  if (!todo.length || !(await getStatus()).gemini) return;
  for (let i = 0; i < todo.length; i += BATCH) {
    const batch = todo.slice(i, i + BATCH);
    try {
      const r = await postJson<{ texts?: string[] }>("/api/v1/voice/translate", { texts: batch, language: lang, ui: true });
      batch.forEach((s, j) => {
        const tr = r.texts?.[j];
        if (tr && tr !== s && (s.match(/\{\w+\}/g) ?? []).every((p) => tr.includes(p))) t.set(s, tr);
      });
    } catch {
      return;
    }
  }
  persist(lang);
  if (lang === language) emit();
}
