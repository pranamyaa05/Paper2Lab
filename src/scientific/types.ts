export interface AssetLicense {identifier:string;url:string;attribution:string;redistribution:boolean;derivatives:boolean;}
export interface ScientificAsset {
 educational_groups?:EducationalGroup[];
 visualization_kind?:'verified_anatomy'|'simplified_procedural'|null;
 biology?:{organ:string;species:string;region:string};
 id:string;topic:string;subject:'physics'|'chemistry'|'biology';title:string;source:string;source_url:string;license:AssetLicense;asset_url:string|null;format:'glb'|'molecular_json'|'procedural'|'external_reference';
 components:{id:string;mesh_id:string;label:string;explanation:string}[];geometry_validation:string;review_status:string;compatible_solvers:string[];offline_available:boolean;version:string;sha256:string|null;assumptions:string[];
 process_steps:{component:string;next:string;text:string}[];
 molecular_data?:{cid:number;formula:string;molar_mass:number|null;coordinate_dimension:number;coordinate_units:string;atoms:{id:string;aid:number;atomic_number:number;symbol:string;position:number[]}[];bonds:{id:string;from_:string;to:string;order:number}[]}|null;
}
export interface EducationalGroup {id:string;label:string;members:string[];modes:('beginner'|'advanced')[];explanation:string;mapping_basis:string;reference_url:string;}
export interface ExperimentSpec {version:'experiment-spec-1';asset_id:string;scientific_topic:string;subject:string;component_to_mesh:Record<string,string>;solver_id:string|null;solver_version:string|null;initial_state:Record<string,unknown>;parameters:Record<string,unknown>;valid_ranges:Record<string,unknown>;units:Record<string,string>;interactions:string[];explanations:string[];assumptions:string[];attribution:AssetLicense;source_url:string;asset_version:string;offline_available:boolean;}
