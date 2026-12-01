import {describe,it,expect} from 'vitest';
import {motorState,motorSummary,stepMotor,circuit} from './models';
import {componentExplanation} from './voice';

describe('DC motor in SI units',()=>{
 const parameters={voltage:6,magneticField:.5,load:.01};
 it('satisfies torque/back-EMF balance at steady speed',()=>{const s=motorSummary(parameters);expect(s.motorConstant*s.steadyCurrent-.002*s.steadySpeed).toBeCloseTo(parameters.load,12);});
 it('time stepping agrees with the exact step-from-rest trajectory',()=>{let state=motorState(0,parameters);for(let i=0;i<200;i++)state=stepMotor(state,parameters,.01);const expected=motorState(2,parameters);expect(state.omega).toBeCloseTo(expected.omega,10);expect(state.angle).toBeCloseTo(expected.angle,10);});
 it('parameter changes preserve speed and angle and then change acceleration',()=>{const state=motorState(3,parameters),next={...parameters,voltage:12};expect(stepMotor(state,next,0).angle).toBe(state.angle);expect(stepMotor(state,next,0).omega).toBeCloseTo(state.omega,12);expect(stepMotor(state,next,.1).omega).toBeGreaterThan(state.omega);});
 it('a resisting load cannot reverse the rotor',()=>{let state=motorState(.2,parameters);const loaded={voltage:0,magneticField:.5,load:.08};for(let i=0;i<500;i++)state=stepMotor(state,loaded,.01);expect(state.omega).toBe(0);expect(state.angle).toBeGreaterThan(0);const stopped=stepMotor(state,loaded,1);expect(stopped.angle).toBe(state.angle);});
 it('zero field supplies no torque or motion from rest',()=>{const s=motorState(10,{...parameters,magneticField:0,load:0});expect(s.omega).toBe(0);expect(s.torque).toBe(0);expect(s.current).toBe(3);});
});
describe('circuit topology',()=>{
 const p={voltage:9,resistance:100,resistance2:200,closed:true,mode:'series' as const};
 it('series current is common and voltage drops add',()=>{const s=circuit(p);expect(s.current).toBeCloseTo(.03,12);expect(s.branch1).toBe(s.branch2);expect(s.voltage1+s.voltage2).toBe(9);});
 it('parallel branch currents add and dissipate source power',()=>{const s=circuit({...p,mode:'parallel'});expect(s.current).toBeCloseTo(.135,12);expect(s.branch1+s.branch2).toBeCloseTo(s.current,12);expect(s.power).toBeCloseTo(s.branch1**2*100+s.branch2**2*200,12);});
 it('opening either topology removes all current and power',()=>{for(const mode of ['series','parallel'] as const){const s=circuit({...p,mode,closed:false});expect(s.current+s.branch1+s.branch2+s.power).toBe(0);}});
});
it('voice-ready explanation carries stable semantic actions without invoking a voice provider',()=>{const explanation=componentExplanation('Stores genetic material','nucleus');expect(explanation.selectedComponentId).toBe('nucleus');expect(explanation.languageCode).toBe('en');expect(explanation.actions).toEqual([{type:'highlight',componentId:'nucleus'},{type:'focus',componentId:'nucleus'}]);});
