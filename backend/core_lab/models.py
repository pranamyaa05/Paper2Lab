"""SI-unit teaching models; geometry never determines a numerical result."""
import math
import numpy as np
from pydantic import BaseModel, ConfigDict, Field
from typing import Literal


class Strict(BaseModel):
    model_config=ConfigDict(extra='forbid',allow_inf_nan=False)


class MotorParameters(Strict):
    voltage:float=Field(default=6,ge=0,le=12)
    magneticField:float=Field(default=.5,ge=0,le=1)
    load:float=Field(default=.01,ge=0,le=.08)


class CircuitParameters(Strict):
    voltage:float=Field(default=9,ge=0,le=24)
    resistance:float=Field(default=100,ge=10,le=1000)
    resistance2:float=Field(default=100,ge=10,le=1000)
    closed:bool=True
    mode:Literal['series','parallel']='series'


class CellParameters(Strict):
    exploded:bool=False
    hidden:list[str]=Field(default_factory=list,max_length=20)


SCHEMAS={'dc_motor':MotorParameters,'electrical_circuit':CircuitParameters,'animal_cell':CellParameters,'plant_cell':CellParameters}
CORE_MODEL_VERSION='core-science-1'


def motor(p:MotorParameters):
    # Quasi-static armature circuit (L di/dt omitted). k_t = k_e = 0.12 B.
    # J*w' = k*(V-k*w)/R - b*w - load, with a non-reversing static load.
    # Exact solution for a step from rest, including static stall and integrated angle.
    R,J,b,k=2.,.01,.002,.12*p.magneticField
    drag=b+k*k/R;drive=max(0.,k*p.voltage/R-p.load)
    steady=drive/drag;tau=J/drag
    series=[]
    for t in np.linspace(0,20,1001):
        omega=steady*(-math.expm1(-float(t)/tau))
        angle=steady*(float(t)+tau*math.expm1(-float(t)/tau))
        current=(p.voltage-k*omega)/R
        series.append(dict(t=float(t),omega=omega,angle=angle,current=current,torque=k*current,rpm=omega*60/(2*math.pi)))
    return dict(experiment='dc_motor',model_version=CORE_MODEL_VERSION,parameters=p.model_dump(),engine='Exact step response · quasi-static DC motor',series=series,
        summary=dict(steadySpeed=steady,steadyRpm=steady*60/(2*math.pi),timeConstant=tau,steadyCurrent=(p.voltage-k*steady)/R,stalled=drive==0,resistance=R,inertia=J,friction=b,motorConstant=k))


def circuit(p:CircuitParameters):
    equivalent=p.resistance+p.resistance2 if p.mode=='series' else 1/(1/p.resistance+1/p.resistance2)
    current=p.voltage/equivalent if p.closed else 0.
    i1=current if p.mode=='series' else p.voltage/p.resistance if p.closed else 0.
    i2=current if p.mode=='series' else p.voltage/p.resistance2 if p.closed else 0.
    return dict(experiment='electrical_circuit',model_version=CORE_MODEL_VERSION,parameters=p.model_dump(),engine='Ohm and Kirchhoff laws · ideal DC',
        summary=dict(equivalentResistance=equivalent,current=current,branch1=i1,branch2=i2,voltage1=i1*p.resistance,voltage2=i2*p.resistance2,power=p.voltage*current),series=[])


def run(id,parameters):
    p=SCHEMAS[id].model_validate(parameters)
    if id=='dc_motor':return motor(p)
    if id=='electrical_circuit':return circuit(p)
    if len(p.hidden)!=len(set(p.hidden)):raise ValueError('Hidden component IDs must be unique')
    from .catalog import plan
    allowed={c['id'] for c in plan(id)['components']}
    if set(p.hidden)-allowed:raise ValueError('Unknown cell component')
    return None


def verification(result):
    if result is None:return None
    s,p=result['summary'],result['parameters']
    checks=[dict(name='Finite numerical output',passed=all(math.isfinite(float(v)) for v in s.values()),detail='All reported scalar results are finite.')]
    if result['experiment']=='dc_motor':
        k,R,b,load=s['motorConstant'],s['resistance'],s['friction'],p['load']
        residual=k*s['steadyCurrent']-b*s['steadySpeed']-load
        checks.append(dict(name='Static load or steady torque balance',passed=residual<=1e-10 if s['stalled'] else abs(residual)<1e-10,detail='Static load prevents reverse acceleration at rest.'))
    else:
        checks.append(dict(name='Ohm law and source power',passed=abs(s['power']-s['current']**2*s['equivalentResistance'])<1e-9,detail='Source power equals ideal resistor dissipation; open switch gives zero current.'))
    return dict(checks=checks,computed_summary=s,engine=result['engine'])
