import {readJson} from '../api';
import { useEffect, useRef, useState } from 'react';
import { AudioLines, BookOpen, LoaderCircle, Volume2, VolumeX } from 'lucide-react';
import type { ExperimentId, Simulation, Point } from '../science/types';
import type { Health } from '../hooks';

function localExplanation(id: ExperimentId, result: Simulation, point: Point, indicatorPresent = true): string {
  const s = result.summary;
  if (id === 'pendulum') return `At ${point.t.toFixed(2)} s, the bob is at ${point.value.toFixed(1)}° with ${point.energy!.toFixed(3)} J of mechanical energy. The small-angle reference period is ${Number(s.smallAnglePeriod).toFixed(2)} s. ${s.measuredPeriod ? `The measured period is ${Number(s.measuredPeriod).toFixed(2)} s.` : 'This run has too few crossings to measure a period.'} Length and gravity set the rhythm; mass changes energy but cancels from the motion equation. Try saving a run, doubling the mass, and comparing the traces.`;
  if (id === 'indicator') return `The solution is ${Number(point.volume).toFixed(2)} mL at calculated pH ${point.value.toFixed(2)}. ${indicatorPresent?`Phenolphthalein is ${point.value < 8.2 ? 'colorless' : point.value < 10 ? 'pale pink' : 'pink'}.`:'Phenolphthalein is absent, so the solution has no indicator color. Add the trace indicator to reveal its pH-dependent color; this approximation leaves calculated pH and volume unchanged.'} Equal amounts of HCl and NaOH give pH 7 at 25 °C, below the pink transition. Try adding tiny doses of base near equivalence, then add acid to reverse the transition. Color intensity is illustrative.`;
  return `At model time ${point.t.toFixed(1)}, the selected probe has normalized potential ${point.value.toFixed(2)}. The full run has ${s.spikes} upward threshold crossing${s.spikes === 1 ? '' : 's'} at the stimulated end. ${s.propagated ? 'The signal reaches the axon terminal.' : 'No signal reaches the axon terminal.'} Slow recovery can suppress a second pulse. Try comparing pulse spacing 8 and 40. These are dimensionless model units; the myelin option only changes effective coupling.`;
}

export default function Tutor({ id, result, point, health, probe, indicatorPresent = true }: { id: ExperimentId; result: Simulation; point: Point; health: Health | null; probe?:number; indicatorPresent?:boolean }) {
  const [text, setText] = useState(''), [note, setNote] = useState(''), [busy, setBusy] = useState(false), [speaking, setSpeaking] = useState(false);
  const [question, setQuestion] = useState('');
  const audio = useRef<HTMLAudioElement | null>(null);
  const controller = useRef<AbortController | null>(null);
  const stop = () => { audio.current?.pause(); if ('speechSynthesis' in window) window.speechSynthesis.cancel(); setSpeaking(false); };
  useEffect(() => () => { controller.current?.abort(); audio.current?.pause(); if ('speechSynthesis' in window) window.speechSynthesis.cancel(); }, []);
  useEffect(() => { stop(); setText(''); setNote(''); controller.current?.abort(); setBusy(false); }, [JSON.stringify(result.parameters),indicatorPresent]);
  async function explain() {
    stop();
    const fallback = localExplanation(id, result, point, indicatorPresent);
    setBusy(true); setNote('');
    controller.current?.abort();
    const request = new AbortController(); controller.current = request;
    try {
      if (!health) { setText(fallback); setNote('Curated local guide · open questions require Bedrock'); return; }
      if (id === 'indicator' && !indicatorPresent) { setText(fallback); setNote('Curated local indicator comparison · calculated pH is unchanged'); return; }
      const response = await fetch('/api/voice/explain', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ experiment: id, parameters: result.parameters, time: point.t, probe, question: question.trim() || 'Explain the result and guide my next experiment' }), signal: AbortSignal.any([request.signal,AbortSignal.timeout(15000)]) });
      if (!response.ok) throw new Error();
      const data = await readJson(response);
      if (request.signal.aborted) return;
      setText(data.text); setNote((data.guide === 'bedrock' ? 'Bedrock explanation · ' : 'Curated science guide · ') + (data.note || 'Narrated by ElevenLabs · observations from the scientific engine'));
      if (data.audio) {
        audio.current = new Audio(`data:audio/mpeg;base64,${data.audio}`);
        audio.current.onended = () => setSpeaking(false);
        audio.current.onerror = () => { setSpeaking(false); setNote('Audio playback unavailable. Read the explanation or use browser speech.'); };
        await audio.current.play(); setSpeaking(true);
      }
    } catch { if (!request.signal.aborted) { setText(fallback); setNote('Voice service unavailable · using the local science guide'); } }
    finally { if (!request.signal.aborted) setBusy(false); }
  }
  function readAloud() {
    if (speaking) { stop(); return; }
    if (!('speechSynthesis' in window)) { setNote('Browser speech is unavailable on this device.'); return; }
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.rate = 0.95;
    utterance.onend = () => setSpeaking(false); utterance.onerror = () => setSpeaking(false);
    window.speechSynthesis.speak(utterance); setSpeaking(true);
  }
  return <div className="tutor"><div className="tutor-avatar"><AudioLines size={28} /></div><h3>Meet your lab partner.</h3><p>A little guidance. A better question.<br />An explanation grounded in your results.</p><form onSubmit={e => { e.preventDefault(); void explain(); }}><label className="tutor-question-label" htmlFor="tutor-question">Ask about your experiment</label><textarea id="tutor-question" maxLength={500} value={question} onChange={e => setQuestion(e.target.value)} placeholder="What should I change next?" rows={2} /><button className="button primary wide" type="submit" disabled={busy}>{busy ? <LoaderCircle size={16} className="spin" /> : <BookOpen size={16} />}{busy ? 'Preparing explanation…' : question.trim() ? 'Ask my lab partner' : 'Explain this observation'}</button></form><span className="tutor-provider">{health?.integrations.bedrock === 'configured' ? 'Bedrock configured for questions' : 'Curated local guide · Bedrock not configured'}<br />{health?.integrations.elevenlabs === 'configured' ? 'ElevenLabs configured · audio on request' : 'Browser speech · ElevenLabs not configured'}</span>{text && <div className="tutor-response" role="status"><p>{text}</p><button className="text-button" onClick={readAloud}>{speaking ? <VolumeX size={15} /> : <Volume2 size={15} />}{speaking ? 'Stop audio' : 'Read with browser speech'}</button><small>{note}</small></div>}</div>;
}
