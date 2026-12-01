import type {DiagramBundle} from '../diagramStore';
export default function ScientificSource({bundle}:{bundle:DiagramBundle}){
 const a=bundle.asset;if(!a)return null;
 const missing=bundle.analysis.components.filter(c=>!bundle.component_bindings[c.id]?.node);
 return <section className="section-shell scientific-source panel" data-testid="scientific-source"><h3>{a.source}</h3><p>{a.review_status}</p><p>{a.license.attribution}</p><p><a href={a.source_url} target="_blank" rel="noreferrer">Open scientific source</a>{' · '}{a.license.url?<a href={a.license.url} target="_blank" rel="noreferrer">{a.license.identifier}</a>:a.license.identifier}{' · '}Asset version: {a.version}</p>
 {missing.length>0&&<p>Diagram labels not present or not independently identifiable in this source asset: {missing.map(c=>c.label).join(', ')}.</p>}
 {bundle.discovery?.scope==='partial_reference'&&<p data-testid="anatomical-reference-scope">This is a reference organ, not a complete reconstruction of the uploaded diagram. {Math.round((bundle.discovery.coverage??0)*100)}% of recognized labels have an individually identifiable mesh. The source parts listed in the viewer remain selectable; unavailable diagram structures are not fabricated.</p>}
 <ul>{a.assumptions.map(x=><li key={x}>{x}</li>)}</ul>
 <small>Geometry check: {a.geometry_validation}. {a.offline_available?'Eligible for an offline experiment pack.':'External reference; offline redistribution is unavailable.'}</small></section>;
}
