import type {CircuitParameters,MotorParameters,MotorState,CoreId,CoreParameters} from './types';
export const motorConstants={resistance:2,inertia:.01,friction:.002};
export function motorSummary(p:MotorParameters){
 const k=.12*p.magneticField,{resistance:R,inertia:J,friction:b}=motorConstants;
 const drag=b+k*k/R,drive=Math.max(0,k*p.voltage/R-p.load),steadySpeed=drive/drag;
 return {steadySpeed,steadyRpm:steadySpeed*60/(2*Math.PI),timeConstant:J/drag,steadyCurrent:(p.voltage-k*steadySpeed)/R,stalled:drive===0,resistance:R,inertia:J,friction:b,motorConstant:k};
}
export function motorState(t:number,p:MotorParameters):MotorState {
 const s=motorSummary(p),omega=s.steadySpeed*(-Math.expm1(-t/s.timeConstant)),angle=s.steadySpeed*(t+s.timeConstant*Math.expm1(-t/s.timeConstant));
 const current=(p.voltage-s.motorConstant*omega)/s.resistance;
 return {t,omega,angle,current,torque:s.motorConstant*current,rpm:omega*60/(2*Math.PI)};
}
export function stepMotor(previous:MotorState,p:MotorParameters,dt:number):MotorState {
 const s=motorSummary(p),k=s.motorConstant,freeSteady=(k*p.voltage/s.resistance-p.load)/(s.friction+k*k/s.resistance);
 // Exact piecewise integration from the CURRENT state; slider changes never reset angle or speed.
 const stop=freeSteady<0&&previous.omega>0?s.timeConstant*Math.log((previous.omega-freeSteady)/-freeSteady):Infinity;
 const active=Math.min(dt,stop),decay=Math.exp(-active/s.timeConstant);
 const omega=Math.max(0,freeSteady+(previous.omega-freeSteady)*decay);
 const angle=previous.angle+Math.max(0,freeSteady*active+(previous.omega-freeSteady)*s.timeConstant*(-Math.expm1(-active/s.timeConstant)));
 const current=(p.voltage-k*omega)/s.resistance;
 return {t:previous.t+dt,omega,angle,current,torque:k*current,rpm:omega*60/(2*Math.PI)};
}
export function circuit(p:CircuitParameters){
 const equivalentResistance=p.mode==='series'?p.resistance+p.resistance2:1/(1/p.resistance+1/p.resistance2);
 const current=p.closed?p.voltage/equivalentResistance:0;
 const branch1=p.mode==='series'?current:p.closed?p.voltage/p.resistance:0,branch2=p.mode==='series'?current:p.closed?p.voltage/p.resistance2:0;
 return {equivalentResistance,current,branch1,branch2,voltage1:branch1*p.resistance,voltage2:branch2*p.resistance2,power:p.voltage*current};
}
export function coreSummary(id:CoreId,p:CoreParameters){return id==='dc_motor'?motorSummary(p as MotorParameters):id==='electrical_circuit'?circuit(p as CircuitParameters):null;}
