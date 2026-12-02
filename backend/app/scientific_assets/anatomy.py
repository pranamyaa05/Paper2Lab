"""Conservative matching of recognized anatomy against source metadata and mesh labels."""
import re
from .contracts import BiologicalContext

SYSTEM_ORGANS={
    'respiratory_system':('respiratory system','respiratory tract','trachea','windpipe','bronchi','bronchus','bronchioles','alveoli','larynx','both lungs'),
    'excretory_system':('excretory system','urinary system','renal system','both kidneys','human kidney model','ureter','ureters','renal artery','renal vein','inferior vena cava'),
    'circulatory_system':('circulatory system','cardiovascular system','blood circulation','systemic circulation','pulmonary circulation'),
}
ORGANS={
    'small intestine':('small intestine','duodenum','jejunum','ileum'),
    'large intestine':('large intestine','colon','cecum','caecum','rectum','sigmoid colon'),
    'eye':('eye','eyeball','human eye','cornea','retina','sclera'),
    'heart':('heart','cardiac'),
    'kidney':('kidney','kidneys','renal'),
    'lung':('lung','lungs','pulmonary','respiratory system','respiratory','trachea','bronchi','bronchus'),
    'brain':('brain','cerebrum','cerebral'),
    'liver':('liver','hepatic'),
}
ORGANS.update({name:(name,) for name in ('spleen','pancreas','stomach','bladder','uterus','ovary','prostate','ear','skin','bone','placenta','lymph node','spinal cord','leaf','flower')})
ORGANS['intestine']=('intestine','intestines','bowel')  # unspecified: matches the small or the large intestine model
INTESTINES={'small intestine','large intestine'}
BODY_REGIONS={'heart':{'thorax','chest','thoracic'},'lung':{'thorax','chest','thoracic'},'respiratory_system':{'thorax','chest','thoracic'},'brain':{'head','cranial','cranium'},'kidney':{'abdomen','abdominal','retroperitoneal','retroperitoneum'},'excretory_system':{'abdomen','abdominal','pelvis'},'circulatory_system':{'thorax','chest','thoracic'},'liver':{'abdomen','abdominal'}}
BODY_REGIONS['brain'].update({'central nervous system','nervous system','cns','encephalon'})
BODY_REGIONS['kidney'].update({'urinary system','urinary','renal system','excretory system'})
BODY_REGIONS['excretory_system'].update({'urinary system','urinary','renal system','kidneys'})
BODY_REGIONS['lung'].update({'respiratory system','respiratory','airways'})
BODY_REGIONS['respiratory_system'].update({'respiratory system','respiratory','airways','lungs'})
SPECIES={'human':('human','homo sapiens','visible human'), 'mouse':('mouse','mus musculus'), 'rat':('rat','rattus'), 'frog':('frog','xenopus'), 'zebrafish':('zebrafish','danio rerio')}
ALIASES={'left cardiac atrium':'left atrium','right cardiac atrium':'right atrium','heart left ventricle':'left ventricle','heart right ventricle':'right ventricle','left ventricular chamber':'left ventricle','right ventricular chamber':'right ventricle','renal cortex':'kidney cortex','renal medulla':'kidney medulla','interventricular septum':'septum','cerebral cortex':'cortex','cerebrum':'cerebrum'}
QUERY_SYNONYMS={'brain':['cerebrum','human brain'],'kidney':['human kidney model','kidneys'],'excretory_system':['human kidney','urinary system','kidneys'],'lung':['human lungs','respiratory system'],'respiratory_system':['respiratory system','lungs trachea','human lungs'],'heart':['cardiac','human heart'],'circulatory_system':['heart vessels','circulatory system']}

def search_variants(required):
    """Short public search phrases favoring system-level anatomy when airways/vessels/bilateral views appear."""
    organ=term(words(required.organ),{**SYSTEM_ORGANS,**ORGANS}) or words(required.organ)
    if not organ:return []
    return list(dict.fromkeys([*QUERY_SYNONYMS.get(organ,[organ]),*([required.species+' '+organ.replace('_',' ')] if required.species else []),organ.replace('_',' ')]))[:3]

def words(value):
    value=re.sub(r'([a-z])([A-Z])',r'\1 \2',value)
    return re.sub(r'[^a-z0-9]+',' ',value.casefold()).strip()

def term(text,options):
    return next((key for key,aliases in options.items() if any(re.search(r'\b'+re.escape(a)+r'\b',text) for a in aliases)), '')

def context(text,*,evidence=''):
    text=words(text)
    return BiologicalContext(organ=term(text,ORGANS),species=term(text,SPECIES),laterality='bilateral' if 'bilateral' in text or 'both kidneys' in text else 'right' if re.search(r'\bright\b',text) else 'left' if re.search(r'\bleft\b',text) else '',sex='female' if re.search(r'\bfemale\b',text) else 'male' if re.search(r'\bmale\b',text) else '',condition='abnormal' if re.search(r'\b(tetralogy|defect|congenital|tumor|tumour|disease|fetal)\b',text) else '',evidence=evidence[:1500])

def recognized_context(spec):
    base=context(spec.topic)
    hints=spec.biology
    if hints:
        for field in ('organ','species','region','laterality','sex','condition'):
            if getattr(hints,field):
                value=words(getattr(hints,field))
                setattr(base,field,(term(value,ORGANS) or value) if field=='organ' else (term(value,SPECIES) or value) if field=='species' else value)
    if not base.organ:base.organ=term(words(' '.join(c.type+' '+c.label for c in spec.components)),ORGANS)
    if not base.species:base.species=term(words(' '.join(c.label for c in spec.components)),SPECIES)
    # Uncertainty mentioning a defect must never attach a normal reference.
    if context(spec.uncertainty).condition:base.condition='abnormal'
    return base

def is_biology(spec):
    return bool(spec.biology and spec.biology.organ or recognized_context(spec).organ or re.search(r'biolog|anatom|medicin|neuro|physiolog|botan|zoolog',spec.subject,re.I))

def canonical(value):
    value=words(value)
    value=re.sub(r'^(?:vh [mf]|vh|allen|source part \d+)\s*','',value)
    side=re.search(r' (l|r)$',value)
    if side:value=('left' if side[1]=='l' else 'right')+' '+value[:-2]
    value=value.replace('outer cortex of kidney','kidney cortex').replace('capsule of kidney','kidney capsule')
    return ALIASES.get(value,value)

def component_bindings(spec,asset):
    index={}
    for c in asset.components:
        for value in (c.id,c.label,c.mesh_id,*c.source_names):
            key=canonical(value);index.setdefault(key,[]).append(c.mesh_id)
            if key.startswith(('left ','right ')):index.setdefault(key.split(' ',1)[1],[]).append(c.mesh_id)
        if asset.biology and c.id in {'whole_organ','heart'}:
            index.setdefault(asset.biology.organ,[]).append(c.mesh_id)
            if asset.biology.laterality in {'left','right'}:index.setdefault(asset.biology.laterality+' '+asset.biology.organ,[]).append(c.mesh_id)
    result={}
    for c in spec.components:
        nodes=set()
        for value in (c.id,c.label):nodes.update(index.get(canonical(value),[]))
        node=next(iter(nodes)) if len(nodes)==1 else None
        group=next((g for g in asset.educational_groups if canonical(g.label) in {canonical(c.id),canonical(c.label)}),None)
        if node is None and group:node=group.id
        result[c.id]={'role':c.role,'node':node,'binding_status':'mapped_to_verified_source_part' if node else 'not_in_source_asset'}
    return result

def compatible(required,actual):
    if not actual or not actual.evidence:return False,'Source anatomical identity is not verified'
    if not required.organ or not (actual.organ==required.organ or required.organ=='intestine' and actual.organ in INTESTINES):return False,'Organ mismatch or unknown organ'
    if not required.species:return False,'Diagram species is unknown; specify it before automatic selection'
    if actual.species!=required.species:return False,'Species mismatch or unknown source species'
    for field in ('laterality','sex','condition'):
        wanted=getattr(required,field)
        if wanted and getattr(actual,field)!=wanted:return False,field+' mismatch or not verified'
    if required.region and required.region not in {'whole organ',required.organ,words(actual.region),*BODY_REGIONS.get(required.organ,set())}:return False,'Requested anatomical region is not verified'
    return True,''

def rank(spec,asset):
    ok,reason=compatible(recognized_context(spec),asset.biology)
    if not ok or not asset.license.redistribution:return {'compatible':False,'reason':reason or 'Redistribution not permitted','coverage':0,'score':0}
    bindings=component_bindings(spec,asset);coverage=sum(v['node'] is not None for v in bindings.values())/len(bindings)
    # Anatomical identity and label coverage are separate. A verified whole-brain
    # reference remains useful when its atlas names differ from textbook labels.
    usable=asset.format=='glb' and bool(asset.asset_url and asset.components)
    return {'compatible':usable,'reason':'' if usable else 'No validated renderable source model','coverage':coverage,'score':round(100*coverage,2),'bindings':bindings,'scope':'named_parts' if coverage==1 else 'partial_reference','unavailable':[c.label for c in spec.components if not bindings[c.id]['node']]}
