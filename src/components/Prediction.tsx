import { useState } from 'react';
import { Check, Lightbulb } from 'lucide-react';
import type { Experiment } from '../science/registry';
export default function Prediction({ experiment }: { experiment: Experiment }) {
  const [choice, setChoice] = useState<number | null>(null), [revealed, setRevealed] = useState(false);
  return <section className="prediction-card"><div className="prediction-title"><Lightbulb size={18} /><span>PREDICT BEFORE YOU TRY</span></div><h3>{experiment.question}</h3><div className="prediction-options">{experiment.answers.map((answer, i) => <button key={answer} disabled={revealed} className={`${choice === i ? 'chosen' : ''} ${revealed && i === experiment.correct ? 'correct' : ''}`} onClick={() => setChoice(i)}><span className="radio-dot">{revealed && i === experiment.correct && <Check size={11} />}</span>{answer}</button>)}</div>{revealed ? <p className="prediction-answer" role="status"><strong>{choice === experiment.correct ? 'You’ve got it. ' : 'A useful surprise. '}</strong>{experiment.explanation}</p> : <button className="text-button" disabled={choice === null} onClick={() => setRevealed(true)}>Check my prediction</button>}</section>;
}
