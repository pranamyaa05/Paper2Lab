"""Create original, reviewed reference diagrams; these are not claimed as AI output."""
import hashlib
import json
import math
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from backend.core_lab.catalog import catalog

ROOT=Path(__file__).resolve().parents[1]


def component(id,role,label=None,element=None):
    return dict(id=id,type=role,role=role,label=label or id,**({'element':element} if element else {}))


def edge(a,b,type='connected_to'):return {'from':a,'to':b,'type':type}


def main():
    output=ROOT/'public/diagrams';output.mkdir(exist_ok=True)
    font=ImageFont.load_default(size=23);small=ImageFont.load_default(size=18)
    samples=[]
    definitions=[
      ('pendulum','Simple pendulum','simple_pendulum','pendulum',[component('pivot','pivot'),component('string','string'),component('bob','bob')],[edge('pivot','string'),edge('string','bob')]),
      ('neuron','Myelinated neuron','neuron','neuron',[component('soma','soma'),component('dendrite','dendrite'),component('axon','axon'),component('myelin','myelin'),component('terminal','terminal')],[edge('dendrite','soma'),edge('soma','axon'),edge('myelin','axon','insulates'),edge('axon','terminal')]),
      ('water','Water molecule','water_molecule',None,[component('oxygen','atom','O','O'),component('hydrogen1','atom','H','H'),component('hydrogen2','atom','H','H')],[edge('oxygen','hydrogen1','bond_single'),edge('oxygen','hydrogen2','bond_single')]),
    ]
    for lab in catalog():
        parts=[component(c['id'],c['role'],c['label']) for c in lab['components'] if c['role']!='wire']
        if lab['id']=='dc_motor':relationships=[edge('rotor','shaft'),edge('rotor','stator'),edge('rotor','commutator'),edge('commutator','brushes')]
        elif lab['id']=='electrical_circuit':relationships=[edge('battery','switch'),edge('switch','ammeter'),edge('ammeter','resistor_1'),edge('resistor_1','resistor_2'),edge('resistor_2','battery')]
        else:
            relationships=[edge('cell_membrane','cytoplasm','contains')]+[edge('cytoplasm',p['id'],'contains') for p in parts if p['id'] not in {'cell_membrane','cytoplasm','cell_wall'}]
            if lab['id']=='plant_cell':relationships.append(edge('cell_wall','cell_membrane','contains'))
        definitions.append((lab['id'],lab['title'],lab['id'],lab['id'],parts,relationships))
    for id,title,topic,experiment,components,relationships in definitions:
        image=Image.new('RGB',(800,520),'#fafaf6');draw=ImageDraw.Draw(image);draw.text((32,24),title,fill='#253d42',font=font)
        if id=='pendulum':
            draw.rectangle((180,100,560,117),fill='#737f80');draw.ellipse((350,105,370,125),fill='#334e57');draw.line((360,115,490,350),fill='#344956',width=6);draw.ellipse((460,320,520,380),fill='#c59d55',outline='#344956',width=3)
            for pos,label in [((385,120),'pivot'),((450,215),'string'),((535,340),'bob')]:draw.text(pos,label,fill='#293e43',font=small)
        elif id=='neuron':
            draw.ellipse((210,205,305,300),fill='#b57885',outline='#604552',width=3)
            for dy in [-80,-35,35,80]:draw.line((230,250,145,250+dy,95,240+dy),fill='#9f6573',width=5)
            draw.line((300,250,650,250),fill='#a56f61',width=8)
            for x in [340,405,470,535]:draw.rounded_rectangle((x,236,x+45,264),radius=8,fill='#d6c59e',outline='#8e8066')
            draw.line((650,250,700,215),fill='#a56f61',width=4);draw.line((650,250,710,285),fill='#a56f61',width=4)
            for pos,label in [((70,125),'dendrite'),((210,325),'soma'),((420,300),'axon'),((405,175),'myelin'),((650,330),'terminal')]:draw.text(pos,label,fill='#293e43',font=small)
        elif id=='water':
            draw.line((400,220,270,330),fill='#7e9096',width=12);draw.line((400,220,530,330),fill='#7e9096',width=12)
            for x,y,r,color,label in [(400,220,47,'#b65f66','O'),(270,330,30,'#d4dedb','H'),(530,330,30,'#d4dedb','H')]:
                draw.ellipse((x-r,y-r,x+r,y+r),fill=color,outline='#485e65',width=3);draw.text((x-8,y-12),label,fill='#243f46',font=font)
        else:
            # Explicit original component-and-topology schematic, not an AI recognition result.
            positions={c['id']:(400+math.cos(i*math.tau/len(components))*265,260+math.sin(i*math.tau/len(components))*150) for i,c in enumerate(components)}
            for r in relationships:
                a,b=positions[r['from']],positions[r['to']];draw.line((*a,*b),fill='#9aa9a0',width=3)
            for c in components:
                x,y=positions[c['id']];draw.rounded_rectangle((x-65,y-21,x+65,y+21),radius=13,fill='#dee8d6',outline='#6e8b70',width=2)
                label=c['label'];draw.text((x-draw.textlength(label,font=small)/2,y-10),label,fill='#29464e',font=small)
        draw.text((32,465),'Reviewed Paper2Lab reference diagram; not AI-generated analysis.',fill='#77867e',font=small)
        path=output/f'{id}.png';image.save(path)
        spec=dict(topic=topic,subject='Chemistry' if id=='water' else 'Biology' if id in {'neuron','animal_cell','plant_cell'} else 'Physics',components=components,relationships=relationships,suggested_experiment=experiment,confidence=1.,uncertainty='Reviewed reference drawing. This does not imply automatic recognition of unrelated uploads.',parameters={})
        samples.append(dict(id=id,title=title,image=f'/diagrams/{id}.png',sha256=hashlib.sha256(path.read_bytes()).hexdigest(),spec=spec))
    (output/'samples.json').write_text(json.dumps(samples,indent=2),encoding='utf-8')


if __name__=='__main__':main()
