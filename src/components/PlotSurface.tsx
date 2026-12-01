import { memo, useEffect, useRef, useState } from 'react';
import type { Data, Layout, PlotlyHTMLElement, PlotMouseEvent } from 'plotly.js';
const engine = () => import('plotly.js-basic-dist-min').then(module => module.default);
const cursorPatch=(x:number)=>({'shapes[0].x0':x,'shapes[0].x1':x} as unknown as Partial<Layout>);
export default memo(function PlotSurface({ data, layout, cursor, onSeek, label }: { data: Data[]; layout: Partial<Layout>; cursor:number; onSeek?: (x:number)=>void; label:string }) {
  const ref=useRef<HTMLDivElement>(null), api=useRef<Awaited<ReturnType<typeof engine>> | null>(null), seek=useRef(onSeek), current=useRef(cursor), timer=useRef<ReturnType<typeof setTimeout> | null>(null);
  seek.current=onSeek; current.current=cursor;
  const [error,setError]=useState('');
  useEffect(()=>{
    let cancelled=false;
    const element=ref.current!;
    void engine().then(async plot=>{
      if(cancelled)return;
      api.current=plot;
      await plot.react(element,data,{...layout,autosize:true},{responsive:true,displaylogo:false,scrollZoom:false,displayModeBar:true,modeBarButtons:[['toImage','zoom2d','pan2d','zoomIn2d','zoomOut2d','autoScale2d','resetScale2d']],toImageButtonOptions:{format:'png',filename:'paper2lab-scientific-graph',scale:2}});
      if(cancelled)return;
      const graph=element as unknown as PlotlyHTMLElement;
      graph.removeAllListeners('plotly_click');
      graph.on('plotly_click',(event:PlotMouseEvent)=>{const value=Number(event.points[0]?.x);if(Number.isFinite(value))seek.current?.(value);});
      await plot.relayout(element,cursorPatch(current.current));
      element.dataset.ready='true';element.dataset.cursor=String(current.current);
    }).catch(()=>{if(!cancelled)setError('The graph could not load. Calculated readings and CSV export remain available.');});
    return()=>{cancelled=true;};
  },[data,layout]);
  useEffect(()=>{
    const element=ref.current!;
    const observer=new ResizeObserver(()=>{if(api.current && (element as unknown as PlotlyHTMLElement).data){try{void Promise.resolve(api.current.Plots.resize(element)).catch(()=>{});}catch{/* A graph being removed may no longer have a measurable size. */}}});observer.observe(element);
    return()=>{observer.disconnect();if(timer.current){clearTimeout(timer.current);timer.current=null;}api.current?.purge(element);};
  },[]);
  useEffect(()=>{
    if(timer.current)return;
    timer.current=setTimeout(()=>{
      timer.current=null;const element=ref.current;
      if(element && api.current && (element as unknown as PlotlyHTMLElement).data){void api.current.relayout(element,cursorPatch(current.current));element.dataset.cursor=String(current.current);}
    },100);
  },[cursor]);
  return <div className="plot-surface" role="group" aria-label={`${label} scientific graph`}><div ref={ref} className="plotly-canvas" data-testid="scientific-chart" />{error && <p role="status" className="error-message">{error}</p>}</div>;
});
