import math
import numpy as np
from pydantic import BaseModel,ConfigDict,Field

VERSION='mechanics-1'
class Strict(BaseModel):model_config=ConfigDict(extra='forbid',allow_inf_nan=False)
class SpringParameters(Strict):
    mass:float=Field(default=1,ge=.1,le=5)
    stiffness:float=Field(default=12,ge=1,le=100)
    damping:float=Field(default=.25,ge=0,le=5)
    displacement:float=Field(default=.5,ge=-.8,le=.8)
    velocity:float=Field(default=0,ge=-2,le=2)
class PulleyParameters(Strict):
    mass1:float=Field(default=1,ge=.1,le=5)
    mass2:float=Field(default=1.5,ge=.1,le=5)
    gravity:float=Field(default=9.81,ge=.5,le=20)
    travel:float=Field(default=1,ge=.1,le=1.2)
SCHEMAS={'spring_mass':SpringParameters,'atwood_pulley':PulleyParameters}

def spring_point(p,t):
    a=p.damping/(2*p.mass);w2=p.stiffness/p.mass;delta=w2-a*a
    if delta>1e-10:
        w=math.sqrt(delta);A=p.displacement;B=(p.velocity+a*A)/w;f=A*math.cos(w*t)+B*math.sin(w*t);df=w*(-A*math.sin(w*t)+B*math.cos(w*t));x=math.exp(-a*t)*f;v=math.exp(-a*t)*(df-a*f)
    elif delta>=-1e-10:
        B=p.velocity+a*p.displacement;f=p.displacement+B*t;x=math.exp(-a*t)*f;v=math.exp(-a*t)*(B-a*f)
    else:
        d=math.sqrt(-delta);r1=-w2/(a+d);r2=-a-d;A=(p.velocity-r2*p.displacement)/(r1-r2);B=p.displacement-A;x=A*math.exp(r1*t)+B*math.exp(r2*t);v=r1*A*math.exp(r1*t)+r2*B*math.exp(r2*t)
    return dict(t=t,displacement=x,velocity=v,energy=.5*p.mass*v*v+.5*p.stiffness*x*x)

def run(id,values):
    p=SCHEMAS[id].model_validate(values)
    if id=='spring_mass':
        series=[spring_point(p,float(t)) for t in np.linspace(0,20,1001)]
        summary=dict(naturalFrequency=math.sqrt(p.stiffness/p.mass),initialEnergy=series[0]['energy'],finalEnergy=series[-1]['energy'])
        checks=[dict(name='Energy conservation or dissipation',passed=all(b['energy']<=a['energy']+1e-9 for a,b in zip(series,series[1:])),detail='m x\'\' + c x\' + k x = 0; all damping regimes use the exact solution.')]
    else:
        a=p.gravity*(p.mass2-p.mass1)/(p.mass1+p.mass2);T=2*p.mass1*p.mass2*p.gravity/(p.mass1+p.mass2);end=min(10,math.sqrt(2*p.travel/abs(a))) if abs(a)>1e-12 else 10
        series=[dict(t=t,displacement=.5*a*t*t,velocity=a*t,energy=.5*(p.mass1+p.mass2)*(a*t)**2+(p.mass1-p.mass2)*p.gravity*.5*a*t*t) for t in map(float,np.linspace(0,end,401))]
        summary=dict(acceleration=a,tension=T,endTime=end,travelLimited=end<10)
        checks=[dict(name='Newton laws and mechanical energy',passed=abs(T-p.mass1*p.gravity-p.mass1*a)<1e-9 and abs(p.mass2*p.gravity-T-p.mass2*a)<1e-9 and max(abs(s['energy']) for s in series)<1e-8,detail='Massless frictionless fixed pulley; motion stops before either mass reaches its allowed travel.')]
    checks.append(dict(name='Finite state',passed=all(math.isfinite(v) for row in series for v in row.values()),detail='All positions, velocities and energies are finite.'))
    return dict(experiment=id,model_version=VERSION,parameters=p.model_dump(),engine='Exact ideal mechanics',series=series,summary=summary,verification={'checks':checks})
