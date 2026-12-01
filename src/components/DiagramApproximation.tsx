import {useEffect} from 'react';
import type {DiagramBundle,GeneratedViewState} from '../diagramStore';
export default function DiagramApproximation({bundle,onRendered,initial,onChange}:{bundle:DiagramBundle;onRendered:()=>void;initial:GeneratedViewState;onChange:(v:GeneratedViewState)=>void}){
 useEffect(()=>{if(!bundle.diagram_preview)onRendered();},[bundle.diagram_preview,onRendered]);
 return <section className="section-shell" data-testid="diagram-reference"><h2>Original 2D reference</h2><p>No depth, extrusion or 3D anatomical reconstruction is claimed. {bundle.render.image_extrusion?.limitation}</p>{bundle.diagram_preview?<img alt="Original uploaded biology diagram" src={bundle.diagram_preview} onLoad={onRendered} style={{maxWidth:'100%',maxHeight:500}}/>:<p>The original image is unavailable on this device.</p>}<div className="anatomy-options">{bundle.analysis.components.map(c=><button type="button" key={c.id} onClick={()=>onChange({...initial,selected_component_id:c.id})}>{c.label}</button>)}</div><p>Recognized labels are descriptive notes; no pixel location or independent mesh selection is claimed.</p></section>;
}
