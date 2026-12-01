import { useApparatus } from '../labState';
import { Droplets, FlaskConical, Minus, Plus, Zap } from 'lucide-react';
import { experimentById } from '../science/registry';
import type { ExperimentId, Parameters, PendulumParams, IndicatorParams, NeuronParams } from '../science/types';

export function Slider({ label, value, min, max, step, unit, onChange, digits = 2 }: { label: string; value: number; min: number; max: number; step: number; unit: string; onChange: (n: number) => void; digits?: number }) {
  return <label className="slider-control"><span><span>{label}</span><output>{value.toFixed(digits)} <small>{unit}</small></output></span><input aria-label={label} type="range" min={min} max={max} step={step} value={value} onChange={e => onChange(Number(e.target.value))} style={{ '--range-progress': `${(value - min) / (max - min) * 100}%` } as React.CSSProperties} /><span className="range-ends"><span>{min} {unit}</span><span>{max} {unit}</span></span></label>;
}

export default function Controls({ id, params, change, onStimulate }: { id: ExperimentId; params: Parameters; change: (p: Parameters) => void; onStimulate: () => void }) {
  const experiment = experimentById(id);
  const {dose,concentration,reagent,configure,indicatorPresent}=useApparatus();
  const setDose=(dose:number)=>configure({dose});
  const setConcentration=(concentration:number)=>configure({concentration});
  const setReagent=(reagent:'acid'|'base')=>configure({reagent});
  if (id === 'pendulum') {
    const p = params as PendulumParams;
    const field = (key: keyof PendulumParams, value: number) => change({ ...p, [key]: value });
    return <><div className="preset-row">{experiment.presets.map(preset => <button key={preset.name} className={preset.name === 'Earth' && p.gravity === 9.81 ? 'selected' : ''} onClick={() => change({ ...p, ...preset.values } as PendulumParams)}>{preset.name}</button>)}</div>
      <Slider label="String length" value={p.length} min={0.3} max={3} step={0.05} unit="m" onChange={v => field('length', v)} />
      <Slider label="Bob mass" value={p.mass} min={0.1} max={5} step={0.1} unit="kg" digits={1} onChange={v => field('mass', v)} />
      <Slider label="Gravity" value={p.gravity} min={1} max={25} step={0.01} unit="m/s²" onChange={v => field('gravity', v)} />
      <Slider label="Initial angle" value={p.angle} min={-85} max={85} step={1} unit="°" digits={0} onChange={v => field('angle', v)} />
      <Slider label="Initial angular velocity" value={p.initialVelocity} min={-2} max={2} step={.05} unit="rad/s" onChange={v => field('initialVelocity',v)} />
      <Slider label="Damping" value={p.damping} min={0} max={0.5} step={0.005} unit="s⁻¹" digits={3} onChange={v => field('damping', v)} />
      <div className="control-note"><span className="mini-icon">↔</span>Try changing mass. The energy changes, but the rhythm stays.</div>
    </>;
  }
  if (id === 'indicator') {
    const p = params as IndicatorParams;
    const volume = p.initialVolume + p.additions.reduce((s, a) => s + a.volume, 0);
    const full = volume + dose > 250 || p.additions.length >= 200;
    const nearVolume=p.initialVolume-1;
    const prepare=()=>{let remaining=nearVolume;const additions:IndicatorParams['additions']=[];while(remaining>1e-9){const volume=Math.min(50,remaining);additions.push({reagent:'base',concentration:p.initialConcentration,volume});remaining-=volume;}change({...p,additions});};
    return <><div className="solution-note"><FlaskConical size={20} /><div><strong>{p.initialVolume} mL HCl</strong><span>{indicatorPresent?'Initial acid · phenolphthalein present':'Initial acid · no indicator'}</span></div></div>
      <label className="field-label">Initial acid concentration<select aria-label="Initial acid concentration" value={p.initialConcentration} onChange={e => change({ ...p, initialConcentration: Number(e.target.value), additions: [] })}><option value={0.01}>0.01 mol/L</option><option value={0.001}>0.001 mol/L</option><option value={0.0001}>0.0001 mol/L</option></select><small>Changing the initial solution starts a fresh titration.</small></label>
      <div className="section-rule" />
      <label className="field-label">Reagent</label><div className="segmented"><button className={reagent === 'base' ? 'active' : ''} onClick={() => setReagent('base')}><Plus size={14} /> NaOH · base</button><button className={reagent === 'acid' ? 'active' : ''} onClick={() => setReagent('acid')}><Minus size={14} /> HCl · acid</button></div>
      <label className="field-label">Reagent concentration<select aria-label="Reagent concentration" value={concentration} onChange={e => setConcentration(Number(e.target.value))}><option value={0.01}>0.01 mol/L</option><option value={0.001}>0.001 mol/L</option><option value={0.0001}>0.0001 mol/L</option></select></label>
      <label className="field-label">Dose volume</label><div className="dose-grid">{[0.05, 0.1, 1, 5].map(n => <button key={n} className={dose === n ? 'active' : ''} onClick={() => setDose(n)}>{n} mL</button>)}</div>
      <button className="button primary dose-button" disabled={full} onClick={() => change({ ...p, additions: [...p.additions, { reagent, concentration, volume: dose }] })}><Droplets size={17} /> Add {dose} mL {reagent === 'base' ? 'NaOH' : 'HCl'}</button>
      <button className="text-button shortcut" disabled={p.additions.length > 0} onClick={prepare}>Prepare near endpoint · add {nearVolume} mL base</button>
      <p className="control-caption">{full ? 'Capacity or 200-addition limit reached. Reset to continue.' : 'Every dose is measured. Total capacity: 250 mL.'}</p>
    </>;
  }
  const p = params as NeuronParams;
  return <><div className="preset-row">{experiment.presets.map(preset => <button key={preset.name} onClick={() => change({ ...p, ...preset.values } as NeuronParams)}>{preset.name}</button>)}</div>
    <Slider label="Stimulus strength" value={p.stimulus} min={0} max={3} step={0.05} unit="model u." onChange={v => change({ ...p, stimulus: v })} />
    <Slider label="Stimulus duration" value={p.stimulusDuration} min={.25} max={5} step={.25} unit="time u." onChange={v=>change({...p,stimulusDuration:v,interval:Math.max(p.interval,Math.ceil(v))})}/>
    <Slider label="Stimulus location" value={p.stimulusPosition+1} min={1} max={22} step={1} digits={0} unit="segment" onChange={v=>change({...p,stimulusPosition:v-1})}/>
    <div className="switch-row"><div><strong>Myelin coupling proxy</strong><span>Compare effective signal spread</span></div><button className={`switch ${p.myelinated ? 'on' : ''}`} role="switch" aria-label="Myelin coupling proxy" aria-checked={p.myelinated} onClick={() => change({ ...p, myelinated: !p.myelinated })}><span /></button></div>
    <div className="switch-row"><div><strong>Send a second pulse</strong><span>Investigate the recovery window</span></div><button className={`switch ${p.paired ? 'on' : ''}`} role="switch" aria-label="Send a second pulse" aria-checked={p.paired} onClick={() => change({ ...p, paired: !p.paired })}><span /></button></div>
    {p.paired && <Slider label="Pulse spacing" value={p.interval} min={Math.max(2,Math.ceil(p.stimulusDuration))} max={45} step={1} digits={0} unit="time u." onChange={v => change({ ...p, interval: v })} />}
    <button className="button primary dose-button" onClick={onStimulate}><Zap size={17} /> Apply stimulation</button>
    <div className="control-note">A reduced, dimensionless excitable cable. Myelin changes coupling, not a calibrated biological speed.</div>
  </>;
}
