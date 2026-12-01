import { useCallback, useEffect, useRef, useState } from "react";
import { cacheGet, cachePut, sha } from "@/lib/persist";
import { getStatus } from "@/lib/api";
import { ensureTranslated, setUiLanguage, translateNow, useUiLanguage } from "@/lib/i18n";

export interface Language {
  code: string;
  label: string;
  native: string;
}

export const LANGUAGES: Language[] = [
  { code: "en-IN", label: "English", native: "English" },
  { code: "hi-IN", label: "Hindi", native: "हिन्दी" },
  { code: "kn-IN", label: "Kannada", native: "ಕನ್ನಡ" },
  { code: "ta-IN", label: "Tamil", native: "தமிழ்" },
  { code: "te-IN", label: "Telugu", native: "తెలుగు" },
  { code: "bn-IN", label: "Bengali", native: "বাংলা" },
  { code: "mr-IN", label: "Marathi", native: "मराठी" },
  { code: "gu-IN", label: "Gujarati", native: "ગુજરાતી" },
  { code: "ml-IN", label: "Malayalam", native: "മലയാളം" },
  { code: "pa-IN", label: "Punjabi", native: "ਪੰਜਾਬੀ" },
  { code: "or-IN", label: "Odia", native: "ଓଡ଼ିଆ" },
  { code: "as-IN", label: "Assamese", native: "অসমীয়া" },
  { code: "es-ES", label: "Spanish", native: "Español" },
  { code: "fr-FR", label: "French", native: "Français" },
];

/**
 * Translate a whole lab's narration in ONE request (the server only sends lines it hasn't translated
 * before), so speaking each part later costs nothing. Results live in the shared on-device store.
 */
export async function prepareTranslations(texts: string[], lang: string): Promise<void> {
  await ensureTranslated(texts, lang);
}

/** Translate one narration line, cached per language. Falls back to English if translation is unavailable. */
async function translate(text: string, lang: string): Promise<string> {
  if (lang.startsWith("en")) return text;
  await ensureTranslated([text], lang);
  return translateNow(text);
}

// ---- Natural speech, fast: the text is cut into sentences that are fetched in parallel and played in order, so the
// first words start as soon as the first sentence is ready. Finished clips are kept, and the lines a student is about
// to hear (the next parts of the tour) can be fetched ahead of time with prefetch().
const clipCache = new Map<string, Promise<Blob>[]>();
let prefetchRunning = 0;
const prefetchQueue: (() => Promise<void>)[] = [];

function sentencesOf(text: string): string[] {
  const raw = text.split(/(?<=[.!?।॥])\s+/).map((x) => x.trim()).filter(Boolean);
  const out: string[] = [];
  for (const piece of raw) {
    // very short pieces sound choppy on their own: join them to their neighbour
    if (out.length && (out[out.length - 1]!.length < 45 || piece.length < 25)) out[out.length - 1] += " " + piece;
    else out.push(piece);
  }
  return out.length ? out : [text];
}

// ElevenLabs allows only a few requests at once, so clips queue here. Speech the student is waiting for goes first.
const MAX_IN_FLIGHT = 3;
let inFlight = 0;
const urgent: (() => void)[] = [];
const background: (() => void)[] = [];
function acquire(priority: "high" | "low"): Promise<void> {
  return new Promise((resolve) => {
    const go = () => {
      inFlight += 1;
      resolve();
    };
    if (inFlight < MAX_IN_FLIGHT) go();
    else (priority === "high" ? urgent : background).push(go);
  });
}
function release() {
  inFlight -= 1;
  (urgent.shift() ?? background.shift())?.();
}

async function fetchClip(text: string, language: string, before: string, after: string, priority: "high" | "low"): Promise<Blob> {
  await acquire(priority);
  try {
    return await requestClip(text, language, before, after);
  } finally {
    release();
  }
}

async function requestClip(text: string, language: string, before: string, after: string): Promise<Blob> {
  const key = await sha(`${language}|${text}`);
  const saved = await cacheGet("p2l-audio", key);
  if (saved) return saved.blob();
  const r = await fetch("/api/v1/voice/speak", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ text, language, before: before.slice(-300), after: after.slice(0, 300) }) });
  if (!r.ok) throw new Error(`speech ${r.status}`);
  const blob = await r.blob();
  void cachePut("p2l-audio", key, blob, blob.type || "audio/mpeg");
  return blob;
}

function clipsFor(text: string, language: string, priority: "high" | "low" = "high"): Promise<Blob>[] {
  const key = `${language}|${text}`;
  const hit = clipCache.get(key);
  if (hit) return hit;
  const parts = sentencesOf(text);
  const clips = parts.map((p, i) => fetchClip(p, language, parts[i - 1] ?? "", parts[i + 1] ?? "", priority));
  clips.forEach((c) => c.catch(() => clipCache.delete(key)));
  clipCache.set(key, clips);
  if (clipCache.size > 60) clipCache.delete(clipCache.keys().next().value as string);
  return clips;
}

/** Fetch lines in the background, two at a time, so they play with no wait later. */
function prefetchClips(texts: string[], language: string) {
  for (const text of texts) {
    prefetchQueue.push(async () => {
      try {
        await Promise.all(clipsFor(text, language, "low"));
      } catch {
        // not available: the line will simply be fetched when it is needed
      }
    });
  }
  const pump = () => {
    while (prefetchRunning < 2 && prefetchQueue.length) {
      prefetchRunning += 1;
      void prefetchQueue.shift()!().finally(() => {
        prefetchRunning -= 1;
        pump();
      });
    }
  };
  pump();
}

/**
 * Spoken explanations in the chosen language.
 * Uses ElevenLabs through the local proxy when a key is set, otherwise the browser's built-in voice.
 */
export function useVoice() {
  const [supported, setSupported] = useState(false);
  const [speaking, setSpeaking] = useState(false);
  const language = useUiLanguage();
  const setLanguage = useCallback((code: string) => setUiLanguage(code), []);
  const [canTranslate, setCanTranslate] = useState(false);
  const [natural, setNatural] = useState(false);
  const tokenRef = useRef(0);
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const langRef = useRef(language);
  langRef.current = language;

  useEffect(() => {
    setSupported("speechSynthesis" in window);
    getStatus().then((s) => {
      setCanTranslate(s.gemini);
      setNatural(s.elevenlabs);
    });
    return () => {
      if ("speechSynthesis" in window) window.speechSynthesis.cancel();
      if (timerRef.current) clearTimeout(timerRef.current);
      audioRef.current?.pause();
    };
  }, []);

  const stop = useCallback(() => {
    tokenRef.current += 1;
    if (timerRef.current) clearTimeout(timerRef.current);
    if ("speechSynthesis" in window) window.speechSynthesis.cancel();
    audioRef.current?.pause();
    setSpeaking(false);
  }, []);

  const speak = useCallback(
    async (english: string, onEnd?: () => void, opts?: { translated?: boolean }) => {
      const token = ++tokenRef.current;
      if (timerRef.current) clearTimeout(timerRef.current);
      audioRef.current?.pause();
      if ("speechSynthesis" in window) window.speechSynthesis.cancel();
      const finish = () => {
        if (token !== tokenRef.current) return;
        setSpeaking(false);
        onEnd?.();
      };
      setSpeaking(true);
      const lang = langRef.current;
      const text = opts?.translated ? english : await translate(english, lang);
      if (token !== tokenRef.current) return;

      if (natural) {
        let played = false;
        // one automatic retry: a failed clip is dropped from the cache and fetched again
        for (let attempt = 0; attempt < 2 && token === tokenRef.current; attempt++) {
          try {
            const clips = clipsFor(text, lang);
            // wait only for the first sentence, then play each clip as soon as it is ready
            const first = await clips[0]!;
            for (let i = 0; i < clips.length; i++) {
              const blob = i === 0 ? first : await clips[i]!;
              if (token !== tokenRef.current) return;
              const url = URL.createObjectURL(blob);
              const audio = new Audio(url);
              audioRef.current = audio;
              played = true;
              await new Promise<void>((resolve, reject) => {
                audio.onended = () => resolve();
                audio.onerror = () => reject(new Error("playback"));
                audio.play().catch(reject);
              }).finally(() => URL.revokeObjectURL(url));
            }
            finish();
            return;
          } catch {
            // part of it was already heard: do not start over in another voice
            if (played) {
              finish();
              return;
            }
          }
        }
        // The natural voice is unavailable. Only use the browser voice if it actually has this language.
        const hasVoice = "speechSynthesis" in window && window.speechSynthesis.getVoices().some((v) => v.lang.startsWith(lang.slice(0, 2)));
        if (!hasVoice) {
          timerRef.current = setTimeout(finish, Math.max(2500, text.length * 55));
          return;
        }
      }
      if (token !== tokenRef.current) return;
      if (!("speechSynthesis" in window)) {
        timerRef.current = setTimeout(finish, Math.max(2500, text.length * 55));
        return;
      }
      const synth = window.speechSynthesis;
      const u = new SpeechSynthesisUtterance(text);
      const voices = synth.getVoices();
      const base = lang.slice(0, 2);
      const preferred =
        voices.find((v) => v.lang === lang && /natural|neural|google|premium|enhanced/i.test(v.name)) ??
        voices.find((v) => v.lang === lang) ??
        voices.find((v) => v.lang.startsWith(base) && /natural|neural|google|samantha|aria|jenny/i.test(v.name)) ??
        voices.find((v) => v.lang.startsWith(base));
      if (preferred) u.voice = preferred;
      u.lang = lang;
      u.rate = 0.98;
      u.pitch = 1.05;
      u.onend = finish;
      u.onerror = finish;
      synth.speak(u);
    },
    [natural],
  );

  /** Get lines ready (translated and spoken) ahead of time so they start at once. */
  const prefetch = useCallback(
    (english: string[]) => {
      if (!natural) return;
      const lang = langRef.current;
      void (async () => {
        const lines = english.filter(Boolean);
        if (!lang.startsWith("en")) await ensureTranslated(lines, lang);
        prefetchClips(lines.map((l) => (lang.startsWith("en") ? l : translateNow(l))), lang);
      })();
    },
    [natural],
  );

  /** The line in the chosen language (cached), so the speech bubble can show what is being spoken. */
  const localize = useCallback((text: string) => translate(text, langRef.current), []);

  return { supported, speaking, speak, stop, prefetch, localize, language, setLanguage, canTranslate, natural };
}

export type Voice = ReturnType<typeof useVoice>;
