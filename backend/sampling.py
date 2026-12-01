"""Snapshot interpolation matches the browser's display between solver samples."""
from bisect import bisect_right

def snapshot(result:dict,time:float)->dict:
    rows=result['series']
    if result['experiment']=='indicator':
        return min(rows,key=lambda row:abs(row['t']-time))
    t=max(rows[0]['t'],min(rows[-1]['t'],time))
    high=min(len(rows)-1,bisect_right([row['t'] for row in rows],t))
    low=max(0,high-1);a,b=rows[low],rows[high]
    fraction=0 if b['t']==a['t'] else (t-a['t'])/(b['t']-a['t'])
    point={**a,'t':t}
    for key in ['value','secondary','kinetic','potential','energy','comparison']:
        if key in a and key in b:point[key]=a[key]+(b[key]-a[key])*fraction
    for key in ['state','recoveryState']:
        if key in a and key in b:point[key]=[u+(v-u)*fraction for u,v in zip(a[key],b[key])]
    return point
