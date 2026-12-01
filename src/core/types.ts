import {readJson} from '../api';
export const coreIds=['dc_motor','animal_cell','plant_cell','electrical_circuit'] as const;
export type CoreId=typeof coreIds[number];
export const isCoreId=(id:unknown):id is CoreId=>coreIds.includes(id as CoreId);
export interface MotorParameters {voltage:number;magneticField:number;load:number;}
export interface CircuitParameters {voltage:number;resistance:number;resistance2:number;closed:boolean;mode:'series'|'parallel';}
export interface CellParameters {exploded:boolean;hidden:string[];}
export type CoreParameters=MotorParameters|CircuitParameters|CellParameters;
export interface MotorState {t:number;omega:number;angle:number;current:number;torque:number;rpm:number;}
export interface CoreNode {id:string;kind:'group'|'ellipsoid'|'sphere'|'cylinder'|'cone'|'tube'|'curve'|'box'|'torus'|'arc_shell'|'extruded_profile';parent_id?:string;label?:string;explanation?:string;position?:number[];size?:number[];scale?:number[];rotation?:number[];a?:number[];b?:number[];points?:number[][];radius?:number;vdw_radius?:number;color?:string;metalness?:number;roughness?:number;opacity?:number;cutaway?:boolean;tissue?:boolean;inner?:number;outer?:number;depth?:number;start?:number;end?:number;thickness?:number;profile?:number[][];curve_mode?:'linear'|'smooth';}
export interface CoreComponent {id:string;label:string;role:string;description:string;}
export interface CorePlan {id:CoreId;title:string;subject:string;description:string;components:CoreComponent[];nodes:CoreNode[];camera:number[];solver_id:CoreId|null;model_version:string;geometry_version:string;defaults:CoreParameters;equations:string[];assumptions:string[];validation_status:string;asset_url:string;}
export const CORE_MODEL_VERSION='core-science-1';
let plans:Promise<CorePlan[]>|undefined;
export function loadCoreCatalog(){return plans??=fetch('/core/catalog.json').then(async response=>{if(!response.ok)throw new Error('Core experiment catalog could not be loaded.');return readJson<CorePlan[]>(response);}).catch(error=>{plans=undefined;throw error;});}
export const coreCards=[
 {id:'dc_motor' as const,title:'Make electricity move',subtitle:'DC motor',subject:'Physics',description:'Follow torque, back-EMF and angular speed. Adjust voltage, field and load.'},
 {id:'animal_cell' as const,title:'A world inside a cell',subtitle:'Animal cell',subject:'Biology',description:'Inspect organelles, reveal membrane folds and build an exploded view.'},
 {id:'plant_cell' as const,title:'Built to capture light',subtitle:'Plant cell',subject:'Biology',description:'Explore chloroplasts, the central vacuole and cell wall; compare with an animal cell.'},
 {id:'electrical_circuit' as const,title:'Find the path for current',subtitle:'Electrical circuit',subject:'Physics',description:'Close the switch and compare calculated currents through series and parallel paths.'},
];
