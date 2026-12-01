"""Documented PUG REST name/CID/3D record retrieval; coordinates are not dynamics."""
import hashlib,json,math
from urllib.parse import quote
from .http import get
from .contracts import ScientificAsset,License,AssetComponent
from ..foundation.errors import PipelineError

BASE='https://pubchem.ncbi.nlm.nih.gov/rest/pug'
ELEMENTS={1:('H','Hydrogen',1.2,'#edf0ed'),6:('C','Carbon',1.7,'#445464'),7:('N','Nitrogen',1.55,'#6283d2'),8:('O','Oxygen',1.52,'#d16b6b'),9:('F','Fluorine',1.47,'#88bb92'),11:('Na','Sodium',2.27,'#a88bc5'),12:('Mg','Magnesium',1.73,'#82b69c'),15:('P','Phosphorus',1.8,'#d7a35c'),16:('S','Sulfur',1.8,'#d3c56a'),17:('Cl','Chlorine',1.75,'#7ba96a'),19:('K','Potassium',2.75,'#a37dbb'),20:('Ca','Calcium',2.31,'#9eae79'),35:('Br','Bromine',1.85,'#a86554'),53:('I','Iodine',1.98,'#85689b')}

def interpret(record,cid):
    try:
        c=record['PC_Compounds'][0]
        if c['id']['id']['cid']!=cid:raise ValueError('Mismatched CID')
        ids=c['atoms']['aid'];elements=c['atoms']['element']
        if not 1<=len(ids)<=80 or len(set(ids))!=len(ids) or len(ids)!=len(elements):raise ValueError('Atom budget or identity (maximum 80 atoms)')
        if any(not isinstance(id,int) or not 0<id<10000 for id in ids) or any(not isinstance(e,int) or not 1<=e<=118 for e in elements):raise ValueError('Invalid atomic identifiers or elements')
        coords=c['coords'][0];conf=coords['conformers'][0];dimension=3 if 'z' in conf else 2
        if not all(len(conf[a])==len(coords['aid']) for a in ('x','y')+('z',) if a in conf):raise ValueError('Coordinate count')
        positions={id:[float(conf['x'][i]),float(conf['y'][i]),float(conf.get('z',[0]*len(ids))[i])] for i,id in enumerate(coords['aid'])}
        if set(ids)!=set(positions) or any(not math.isfinite(v) or abs(v)>10000 for p in positions.values() for v in p):raise ValueError('Invalid coordinates')
        atoms=[dict(id=f'atom_{id}',aid=id,atomic_number=element,symbol=ELEMENTS.get(element,(str(element),))[0],position=positions[id]) for id,element in zip(ids,elements)]
        bonds=[];b=c.get('bonds',{})
        if not len(b.get('aid1',[]))==len(b.get('aid2',[]))==len(b.get('order',[])):raise ValueError('Bond count')
        seen=set()
        for a,z,order in zip(b.get('aid1',[]),b.get('aid2',[]),b.get('order',[])):
            pair=tuple(sorted((a,z)))
            if a not in ids or z not in ids or a==z or pair in seen or order not in (1,2,3,4):raise ValueError('Invalid bonding')
            seen.add(pair);bonds.append(dict(id=f'bond_{a}_{z}',from_=f'atom_{a}',to=f'atom_{z}',order=order))
        properties={}
        for p in c.get('props',[]):
            label=p.get('urn',{}).get('label');value=p.get('value',{})
            if label in ('Molecular Formula','Molecular Weight'):properties[label]=value.get('sval',value.get('fval'))
        weight=float(properties.get('Molecular Weight') or 0)
        if not math.isfinite(weight) or weight<0:raise ValueError('Invalid molecular weight')
        return dict(cid=cid,atoms=atoms,bonds=bonds,coordinate_dimension=dimension,coordinate_units='angstrom' if dimension==3 else 'PubChem 2D layout units',formula=properties.get('Molecular Formula',''),molar_mass=weight or None,conformer_id=next((d['value'].get('sval') for d in conf.get('data',[]) if d.get('urn',{}).get('name')=='ID'),None))
    except (KeyError,ValueError,IndexError,TypeError) as error:raise PipelineError('INVALID_MOLECULAR_RECORD','PubChem returned an unsupported or invalid molecular record. No molecular coordinates were invented.') from error

class PubChemProvider:
    def __init__(self,registry,client=None):self.registry,self.client=registry,client

    def properties(self,asset):
        data=asset.molecular_data
        if data['molar_mass'] is not None or data.get('properties_attempted'):return asset
        data={**data,'properties_attempted':True}
        try:
            # A 3D-only conformer record may omit ordinary compound properties.
            raw=get(BASE+f'/compound/cid/{data["cid"]}/property/MolecularFormula,MolecularWeight/JSON',client=self.client)
            row=json.loads(raw)['PropertyTable']['Properties'][0]
            weight=float(row['MolecularWeight'])
            if row['CID']!=data['cid'] or not math.isfinite(weight) or weight<=0:raise ValueError('Invalid properties')
            data.update(formula=row['MolecularFormula'],molar_mass=weight,properties_source=BASE+f'/compound/cid/{data["cid"]}/property/MolecularFormula,MolecularWeight/JSON')
        except (PipelineError,ValueError,KeyError,IndexError,TypeError):data['properties_status']='Unavailable; structure remains usable, concentration calculator disabled.'
        return self.registry.register(asset.model_copy(update={'molecular_data':data}))

    def retrieve(self,name):
        if not 1<=len(name.strip())<=100:raise PipelineError('INVALID_COMPOUND','Enter a compound name of 1–100 characters.')
        # Exact cached provider aliases are persisted with the asset's title.
        matches=[a for a in self.registry.search(name,'chemistry') if a.id.startswith('pubchem-') and a.title.casefold()==name.casefold()]
        if matches:return self.properties(matches[0]),True
        try:lookup=json.loads(get(BASE+'/compound/name/'+quote(name.strip(),safe='')+'/cids/JSON',client=self.client))['IdentifierList']['CID']
        except (ValueError,KeyError,TypeError) as error:raise PipelineError('INVALID_SOURCE_RESPONSE','PubChem name lookup returned invalid JSON.') from error
        if not lookup or not isinstance(lookup[0],int) or lookup[0]<=0:raise PipelineError('COMPOUND_NOT_FOUND','No PubChem compound matches that name.',status=404)
        cid=lookup[0];cached=self.registry.get(f'pubchem-{cid}')
        if cached:return self.properties(cached),True
        try:raw=get(BASE+f'/compound/cid/{cid}/record/JSON',params={'record_type':'3d'},client=self.client)
        except PipelineError as error:
            if error.code!='SOURCE_NOT_FOUND':raise
            raw=get(BASE+f'/compound/cid/{cid}/record/JSON',params={'record_type':'2d'},client=self.client)
        data=interpret(json.loads(raw),cid)
        components=[]
        for atom in data['atoms']:
            element=ELEMENTS.get(atom['atomic_number'],(str(atom['atomic_number']),'Element '+str(atom['atomic_number']),1.7,'#b7956e'))
            components.append(AssetComponent(id=atom['id'],mesh_id=atom['id'],label=f'{element[0]}{atom["aid"]} · {element[1]}',explanation=f'Atomic number {atom["atomic_number"]}; PubChem atom ID {atom["aid"]}. Position is from the source conformer, not a molecular dynamics trajectory.'))
        asset=ScientificAsset(id=f'pubchem-{cid}',topic=name.lower().replace(' ','_')+'_molecule',subject='chemistry',title=name,source='PubChem PUG REST',source_url=f'https://pubchem.ncbi.nlm.nih.gov/compound/{cid}',license=License(identifier='PubChem-Data',url='https://pubchem.ncbi.nlm.nih.gov/docs/pubchem3d',attribution=f'PubChem CID {cid}; NCBI/NLM. Source conformer {data["conformer_id"] or "2D record"}. NCBI places no restrictions on its data distribution; original submitters may retain rights. Only structure facts and computed coordinates are included here, not third-party annotations.',redistribution=True,derivatives=True),format='molecular_json',components=components,geometry_validation='Validated atom IDs, bonding, coordinate counts and finite coordinates; source record is not a dynamics model',review_status='Scientific database coordinates; computed conformer is not experimental measurement',offline_available=True,version='pug-record-1',sha256=hashlib.sha256(raw).hexdigest(),molecular_data=data,assumptions=['No molecular dynamics or chemical reaction is simulated.','Ball-and-stick radii are display choices; space filling uses approximate van der Waals radii.']+(['No 3D conformer is available. This is explicitly a 2D source layout.'] if data['coordinate_dimension']==2 else ['PubChem computed 3D conformer; coordinates are in angstroms.']))
        render_nodes(asset) # Bound rendering complexity before caching a new record.
        return self.properties(self.registry.register(asset)),False

def render_nodes(asset):
    data=asset.molecular_data;nodes=[];atoms={a['id']:a for a in data['atoms']};info={c.id:c for c in asset.components}
    for atom in data['atoms']:
        _,_,radius,color=ELEMENTS.get(atom['atomic_number'],('','',1.7,'#b7956e'))
        nodes.append(dict(id=atom['id'],kind='sphere',radius=.23 if atom['atomic_number']==1 else .32,vdw_radius=radius,position=atom['position'],color=color,label=info[atom['id']].label,explanation=info[atom['id']].explanation,roughness=.55))
    for bond in data['bonds']:
        a,b=atoms[bond['from_']]['position'],atoms[bond['to']]['position']
        for i in range(min(bond['order'],3)):
            offset=(i-(min(bond['order'],3)-1)/2)*.1
            nodes.append(dict(id=bond['id']+f'_{i}',kind='cylinder',a=[a[0],a[1],a[2]+offset],b=[b[0],b[1],b[2]+offset],radius=.055,color='#b2babc',label=f'Bond {bond["from_"]} – {bond["to"]}, order {bond["order"]}',explanation='Source PubChem connectivity. Bond display radius is illustrative.'))
    if len(nodes)>300:raise PipelineError('MOLECULE_BUDGET','This molecule exceeds the 300-node educational viewer budget. Open the PubChem source for a larger structure.')
    return nodes
