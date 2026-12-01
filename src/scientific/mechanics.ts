export type MechanicsId='spring_mass'|'atwood_pulley';
export const isMechanicsId=(id:unknown):id is MechanicsId=>id==='spring_mass'||id==='atwood_pulley';
export type MechanicsParameters=Record<string,number>;
export const MECHANICS_VERSION='mechanics-1';
export const mechanicsCards=[{id:'spring_mass' as const,title:'Find the rhythm of a spring',subtitle:'Spring and mass',subject:'Physics',description:'Change mass, stiffness and damping; compare exact motion and energy.'},{id:'atwood_pulley' as const,title:'Let two masses compete',subtitle:'Atwood pulley',subject:'Physics',description:'Predict acceleration and tension from Newton laws and a fixed rope length.'}];
export interface MechanicsPoint {t:number;displacement:number;velocity:number;energy:number;}
export function mechanicsPoint(id:MechanicsId,p:MechanicsParameters,t:number):MechanicsPoint{
 if(id==='atwood_pulley'){const a=p.gravity*(p.mass2-p.mass1)/(p.mass1+p.mass2),end=Math.abs(a)>1e-12?Math.min(10,Math.sqrt(2*p.travel/Math.abs(a))):10;t=Math.min(t,end);const displacement=.5*a*t*t,velocity=a*t;return {t,displacement,velocity,energy:.5*(p.mass1+p.mass2)*velocity*velocity+(p.mass1-p.mass2)*p.gravity*displacement};}
 const alpha=p.damping/(2*p.mass),w2=p.stiffness/p.mass,delta=w2-alpha*alpha;let x:number,v:number;
 if(delta>1e-10){const w=Math.sqrt(delta),A=p.displacement,B=(p.velocity+alpha*A)/w,f=A*Math.cos(w*t)+B*Math.sin(w*t),df=w*(-A*Math.sin(w*t)+B*Math.cos(w*t));x=Math.exp(-alpha*t)*f;v=Math.exp(-alpha*t)*(df-alpha*f);}
 else if(delta>=-1e-10){const B=p.velocity+alpha*p.displacement,f=p.displacement+B*t;x=Math.exp(-alpha*t)*f;v=Math.exp(-alpha*t)*(B-alpha*f);}
 else{const d=Math.sqrt(-delta),r1=-w2/(alpha+d),r2=-alpha-d,A=(p.velocity-r2*p.displacement)/(r1-r2),B=p.displacement-A;x=A*Math.exp(r1*t)+B*Math.exp(r2*t);v=r1*A*Math.exp(r1*t)+r2*B*Math.exp(r2*t);}
 return {t,displacement:x,velocity:v,energy:.5*p.mass*v*v+.5*p.stiffness*x*x};
}
export function mechanicsResult(id:MechanicsId,p:MechanicsParameters){
 const a=id==='atwood_pulley'?p.gravity*(p.mass2-p.mass1)/(p.mass1+p.mass2):0,duration=id==='spring_mass'?20:Math.abs(a)>1e-12?Math.min(10,Math.sqrt(2*p.travel/Math.abs(a))):10;
 const series=Array.from({length:1001},(_,i)=>mechanicsPoint(id,p,duration*i/1000));
 return {series,duration,summary:id==='spring_mass'?{naturalFrequency:Math.sqrt(p.stiffness/p.mass),initialEnergy:series[0].energy}:{acceleration:a,tension:2*p.mass1*p.mass2*p.gravity/(p.mass1+p.mass2)}};
}
