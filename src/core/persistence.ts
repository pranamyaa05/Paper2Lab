import type {DiagramBundle} from '../diagramStore';
import type {CorePlan,CoreParameters} from './types';
export function coreBundle(plan:CorePlan,parameters:CoreParameters,assetUrl:string|null):DiagramBundle {
 const id=crypto.randomUUID();
 return {version:'1.0',id,job_id:id,source_type:'library',title:plan.title,topic:plan.id,diagram_ref:'',diagram_hash:'',
  analysis:{subject:plan.subject,confidence:1,uncertainty:'Chosen from the authored laboratory library; no image-recognition claim.',components:plan.components.map(c=>({id:c.id,type:c.role,role:c.role,label:c.label})),relationships:[]},
  analysis_source:'Selected from the model library (no AI call)',analysis_cache_hit:false,model_cache_hit:true,needs_review:false,generation_method:'library',
  model:{model_id:plan.id+'_v1',version:plan.geometry_version,solver_id:plan.solver_id,family:'core',components:Object.fromEntries(plan.components.map(c=>[c.role,c.id]))},
  render:{kind:'core_lab',experiment:plan.id,asset_url:assetUrl,annotation:plan.validation_status},simulation:plan.solver_id?{model_version:plan.model_version,parameters,units:{},verification:{scope:'Approved deterministic browser model; backend reference tests are separate.'}}:null,
  parameters,component_bindings:Object.fromEntries(plan.components.map(c=>[c.id,{role:c.role,node:c.id}])),cache_key:plan.geometry_version+':'+(assetUrl??plan.id),limitations:plan.assumptions};
}
