"""Authored reusable geometry operations, never inferred equations or arbitrary code."""
import copy
from .catalog import coil
from ..core_lab.catalog import plan as core_plan

KINDS=['pulley','spring','mass','pendulum','motor','battery','switch','resistor','lens','mirror','piston']

def component(kind):
    if kind=='pulley':return [dict(id='rim',kind='torus',radius=.45,thickness=.07,color='#9ba9ab'),dict(id='hub',kind='cylinder',a=[0,0,-.15],b=[0,0,.15],radius=.13,color='#7d8f91')]
    if kind=='spring':return [coil('coil',top=(0,.7,0),height=1.4)]
    if kind=='mass':return [dict(id='block',kind='box',size=[.6,.6,.6],color='#bf9568')]
    if kind=='pendulum':return [dict(id='support',kind='box',size=[.7,.1,.25],position=[0,.8,0],color='#718c83'),dict(id='cord',kind='cylinder',a=[0,.75,0],b=[.3,-.4,0],radius=.018,color='#cfc5a5'),dict(id='bob',kind='sphere',position=[.3,-.6,0],radius=.22,color='#bf9568')]
    if kind=='motor':return copy.deepcopy(core_plan('dc_motor')['nodes'])
    if kind=='battery':return [dict(id='case',kind='cylinder',a=[0,-.5,0],b=[0,.5,0],radius=.22,color='#6d8e76'),dict(id='terminal',kind='cylinder',a=[0,.5,0],b=[0,.58,0],radius=.1,color='#bcc3c4')]
    if kind=='switch':return [dict(id='base',kind='box',size=[.8,.1,.35],color='#768487'),dict(id='blade',kind='cylinder',a=[-.3,.1,0],b=[.3,.4,0],radius=.035,color='#c7b57f')]
    if kind=='resistor':return [dict(id='body',kind='cylinder',a=[-.3,0,0],b=[.3,0,0],radius=.12,color='#bd9a74'),dict(id='lead1',kind='cylinder',a=[-.6,0,0],b=[-.3,0,0],radius=.025,color='#adb9bd'),dict(id='lead2',kind='cylinder',a=[.3,0,0],b=[.6,0,0],radius=.025,color='#adb9bd')]
    if kind=='lens':return [dict(id='glass',kind='ellipsoid',size=[.12,.55,.55],color='#aed5d8',opacity=.4,roughness=.1)]
    if kind=='mirror':return [dict(id='surface',kind='box',size=[.06,1,.65],color='#d3dbdd',metalness=.95,roughness=.08)]
    if kind=='piston':return [dict(id='cylinder',kind='cylinder',a=[0,-.5,0],b=[0,.4,0],radius=.3,color='#9bb9bb',opacity=.3),dict(id='head',kind='cylinder',a=[0,.1,0],b=[0,.2,0],radius=.27,color='#8d9e8b'),dict(id='rod',kind='cylinder',a=[0,.2,0],b=[0,.85,0],radius=.07,color='#bec4c5')]
    raise ValueError('Unsupported mechanical component')

def library():
    nodes=[]
    for i,kind in enumerate(KINDS):
        nodes.append(dict(id=kind,kind='group',position=[(i%4-1.5)*2.7,(1-i//4)*3,0],label=kind.title(),explanation='Authored reusable '+kind+'; dimensions are display units, not a solver.'))
        for n in component(kind):
            node={**n,'id':kind+'_'+n['id'],'parent_id':kind+'_'+n['parent_id'] if n.get('parent_id') else kind};nodes.append(node)
    return {'nodes':nodes}
