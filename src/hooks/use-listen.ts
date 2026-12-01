import { useCallback, useEffect, useRef, useState } from "react";
import { getStatus } from "@/lib/api";

type Phase = "idle" | "listening" | "transcribing";

interface RecognitionLike {
  lang: string;
  interimResults: boolean;
  maxAlternatives: number;
  onresult: ((e: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null;
  onerror: (() => void) | null;
  onend: (() => void) | null;
  start(): void;
  stop(): void;
  abort(): void;
}

const SILENCE_MS = 1400; // stop this long after the student stops talking
const NO_SPEECH_MS = 7000; // give up if nobody says anything
const MAX_MS = 20000;

function recognitionCtor(): (new () => RecognitionLike) | null {
  const w = window as unknown as { SpeechRecognition?: new () => RecognitionLike; webkitSpeechRecognition?: new () => RecognitionLike };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null;
}

/**
 * Let the student talk in their own language. With an ElevenLabs key the clip is recorded in the browser and sent to
 * Scribe on the server (works on any phone, many Indian languages). Without one, the browser's own speech recognition
 * is used where it exists. The recording stops by itself when the student stops talking.
 */
export function useListen(language: string) {
  const [phase, setPhase] = useState<Phase>("idle");
  const [serverStt, setServerStt] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const cleanup = useRef<(() => void) | null>(null);
  const langRef = useRef(language);
  langRef.current = language;

  useEffect(() => {
    getStatus().then((s) => setServerStt(!!s.stt));
    return () => cleanup.current?.();
  }, []);

  const canRecord = typeof window !== "undefined" && !!navigator.mediaDevices?.getUserMedia && typeof MediaRecorder !== "undefined";
  const supported = typeof window !== "undefined" && ((serverStt && canRecord) || !!recognitionCtor());

  const stop = useCallback(() => {
    cleanup.current?.();
    cleanup.current = null;
    setPhase("idle");
  }, []);

  const start = useCallback(
    async (onText: (text: string) => void) => {
      cleanup.current?.();
      setError(null);
      if (serverStt && canRecord) {
        try {
          const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
          const recorder = new MediaRecorder(stream);
          const chunks: BlobPart[] = [];
          const audioCtx = new AudioContext();
          const analyser = audioCtx.createAnalyser();
          analyser.fftSize = 1024;
          audioCtx.createMediaStreamSource(stream).connect(analyser);
          const buf = new Uint8Array(analyser.fftSize);
          let heard = false;
          let lastVoice = performance.now();
          const began = lastVoice;
          let cancelled = false;
          const tick = setInterval(() => {
            analyser.getByteTimeDomainData(buf);
            let sum = 0;
            for (const v of buf) sum += ((v - 128) / 128) ** 2;
            const now = performance.now();
            if (Math.sqrt(sum / buf.length) > 0.03) {
              heard = true;
              lastVoice = now;
            }
            if ((heard && now - lastVoice > SILENCE_MS) || (!heard && now - began > NO_SPEECH_MS) || now - began > MAX_MS) recorder.stop();
          }, 120);
          const release = () => {
            clearInterval(tick);
            stream.getTracks().forEach((t) => t.stop());
            void audioCtx.close();
          };
          recorder.ondataavailable = (e) => e.data.size && chunks.push(e.data);
          recorder.onstop = async () => {
            release();
            if (cancelled || !heard) return setPhase("idle");
            setPhase("transcribing");
            try {
              const blob = new Blob(chunks, { type: recorder.mimeType || "audio/webm" });
              const r = await fetch(`/api/v1/voice/transcribe?language=${encodeURIComponent(langRef.current)}`, { method: "POST", headers: { "content-type": blob.type }, body: blob });
              const text = r.ok ? (((await r.json()) as { text?: string }).text ?? "").trim() : "";
              setPhase("idle");
              if (text) onText(text);
              else setError("I couldn't hear that. Try again a bit closer to the microphone.");
            } catch {
              setPhase("idle");
              setError("I couldn't hear that. Check your connection and try again.");
            }
          };
          cleanup.current = () => {
            cancelled = true;
            if (recorder.state !== "inactive") recorder.stop();
            else release();
          };
          recorder.start();
          setPhase("listening");
          return;
        } catch {
          setError("The microphone is blocked. Allow it in the browser to talk with Bubbles.");
          setPhase("idle");
          return;
        }
      }
      const Ctor = recognitionCtor();
      if (!Ctor) {
        setError("Speaking isn't available in this browser. You can type instead.");
        return;
      }
      const rec = new Ctor();
      rec.lang = langRef.current;
      rec.interimResults = false;
      rec.maxAlternatives = 1;
      let got = false;
      rec.onresult = (e) => {
        const text = e.results[0]?.[0]?.transcript?.trim();
        if (text) {
          got = true;
          onText(text);
        }
      };
      rec.onerror = () => setError("I couldn't hear that. Try again.");
      rec.onend = () => {
        cleanup.current = null;
        setPhase("idle");
        if (!got) return;
      };
      cleanup.current = () => rec.abort();
      rec.start();
      setPhase("listening");
    },
    [serverStt, canRecord],
  );

  return { supported, phase, listening: phase === "listening", transcribing: phase === "transcribing", start, stop, error, serverStt };
}

export type Listener = ReturnType<typeof useListen>;
