import { lazy, memo, Suspense, useMemo, useState } from 'react';
import { ChartNoAxesCombined } from 'lucide-react';
import type { Data, Layout } from 'plotly.js';
import type { ExperimentId, Simulation } from '../science/types';
const PlotSurface = lazy(() => import('./PlotSurface'));
type Mode = 'angle' | 'velocity' | 'energy';
export default memo(function Charts({ id, result, comparison, time, probe = 0, onSeek, sideBySide = false }: { id: ExperimentId; result: Simulation; comparison?: Simulation; time: number; probe?: number; onSeek?: (x: number) => void; sideBySide?: boolean }) {
  const [mode, setMode] = useState<Mode>('angle'), [reference, setReference] = useState(true);
  const energy = id === 'pendulum' && mode === 'energy';
  const title = id === 'pendulum' ? energy ? 'Where does the energy go?' : mode === 'velocity' ? 'How fast is it turning?' : 'Follow the oscillation' : id === 'indicator' ? 'The titration trace' : 'Anatomy of an impulse';
  const yLabel = id === 'pendulum' ? energy ? 'Energy · J' : mode === 'velocity' ? 'Angular velocity · rad/s' : 'Angle · °' : id === 'indicator' ? 'pH' : 'Normalized membrane state';
  const xLabel = id === 'pendulum' ? 'Time · s' : id === 'indicator' ? 'Total added volume · mL' : 'Time · model units';
  const color = id === 'pendulum' ? '#ae7b35' : id === 'indicator' ? '#bf5386' : '#7478b8';
  const makeData = (run: Simulation, saved = false): Data[] => {
    const rows = run.series, x = rows.map(r => r.t);
    const line = (y: number[], name: string, shade: string, dashed = false): Data => ({ type:'scatter', mode:id === 'indicator' ? 'lines+markers':'lines', x, y, name, line:{color:shade,width:2,dash:dashed?'dash':'solid'}, marker:{size:5}, hovertemplate:'%{x:.3f}<br>%{y:.4f}<extra>%{fullData.name}</extra>' });
    if (saved) return [line(rows.map(r => energy ? r.energy! : id === 'neuron' ? r.state![probe] : mode === 'velocity' && id === 'pendulum' ? r.secondary : r.value), 'Saved run', '#cf7655', true)];
    if (energy) return [line(rows.map(r=>r.kinetic!),'Kinetic energy','#b88944'),line(rows.map(r=>r.potential!),'Potential energy','#748cc3'),line(rows.map(r=>r.energy!),'Total mechanical energy','#4c8a6d',true)];
    if (id === 'neuron') return [line(rows.map(r=>r.value),'Stimulated segment',color),line(rows.map(r=>r.state![probe]),`Probe · segment ${probe+1}`,'#2e8c72'),line(rows.map(r=>r.comparison!),'Axon terminal','#72a7ad',true),line(rows.map(r=>r.recoveryState?.[probe] ?? r.secondary),'Probe recovery v','#ba905d',true)];
    const traces = [line(rows.map(r=>mode==='velocity' && id==='pendulum'?r.secondary:r.value),mode==='velocity'?'Angular velocity':'Calculated result',color)];
    if (id === 'pendulum' && mode === 'angle' && reference) traces.push(line(rows.map(r=>r.comparison!),'Small-angle reference','#96a595',true));
    return traces;
  };
  const data = useMemo(() => [...makeData(result), ...(!sideBySide && comparison ? makeData(comparison,true):[])], [id,result,comparison,mode,reference,probe,sideBySide]);
  const savedData = useMemo(() => comparison ? makeData(comparison,true) : [], [comparison,mode,probe]);
  const layout = useMemo<Partial<Layout>>(() => ({
    margin:{l:49,r:17,t:15,b:47}, paper_bgcolor:'rgba(0,0,0,0)',plot_bgcolor:'rgba(0,0,0,0)',
    font:{family:'DM Sans, system-ui, sans-serif',size:12,color:'#72806e'},showlegend:false,
    hovermode:'x unified',dragmode:'zoom',uirevision:`${id}-${mode}-${probe}`,
    xaxis:{title:{text:xLabel,font:{size:12}},gridcolor:'#edf0e8',zeroline:false,automargin:true},
    yaxis:{title:{text:yLabel,font:{size:12}},gridcolor:'#e5eadf',zerolinecolor:'#d5ddcf',automargin:true,...(id==='indicator'?{range:[0,14],fixedrange:false}:{})},
    shapes:[{type:'line',xref:'x',yref:'paper',x0:0,x1:0,y0:0,y1:1,line:{color:'#45674d',width:1,dash:'dot'}},...(id==='indicator'?[{type:'rect' as const,xref:'paper' as const,yref:'y' as const,x0:0,x1:1,y0:8.2,y1:10,fillcolor:'#e691b3',opacity:.12,line:{width:0},layer:'below' as const}]:[])],
  }),[id,mode,probe,xLabel,yLabel]);
  return <section className="panel graph-panel"><div className="panel-heading"><div><span className="eyebrow"><ChartNoAxesCombined size={14} /> SCIENTIFIC READOUT</span><h3>{title}</h3></div>{id === 'pendulum' && <div className="segmented compact">{(['angle','velocity','energy'] as Mode[]).map(m=><button key={m} className={mode===m?'active':''} onClick={()=>setMode(m)}>{m==='angle'?'Angle':m==='velocity'?'Velocity':'Energy'}</button>)}</div>}</div>
    <div className={sideBySide && comparison?'plot-comparison':'plot-single'}><Suspense fallback={<div className="plot-loading">Loading scientific graph…</div>}><PlotSurface data={data} layout={layout} cursor={time} onSeek={onSeek} label="Current experiment" />{sideBySide && comparison && <PlotSurface data={savedData} layout={layout} cursor={time} onSeek={onSeek} label="Saved experiment" />}</Suspense></div>
    <div className="chart-legend"><span><i style={{background:color}} />{energy?'Kinetic':id==='neuron'?'Stimulated segment':'Calculated result'}</span>{energy && <><span><i style={{background:'#748cc3'}} />Potential</span><span><i style={{background:'#4c8a6d'}} />Total</span></>}{id==='pendulum' && mode==='angle' && <label><input type="checkbox" checked={reference} onChange={e=>setReference(e.target.checked)} />Small-angle reference</label>}{id==='neuron' && <><span><i style={{background:'#2e8c72'}} />Probe {probe+1}</span><span><i style={{background:'#72a7ad'}} />Terminal</span><span><i style={{background:'#ba905d'}} />Recovery v</span></>}{id==='indicator' && <span><i style={{background:'#edcedd'}} />Transition · pH 8.2–10</span>}{comparison && <span><i style={{background:'#cf7655'}} />Saved run</span>}</div>
    {id==='indicator' && result.series.length===1 && <p className="graph-hint">Dispense a measured dose to build your trace.</p>}
    <p className="graph-footnote">Drag to zoom, use the toolbar to pan or reset, and click a measurement to inspect that moment. {id==='indicator'?'Lines connect discrete additions; mixing is instantaneous in the model.':'The cursor follows the same trajectory as the 3D scene.'}</p>
  </section>;
});
