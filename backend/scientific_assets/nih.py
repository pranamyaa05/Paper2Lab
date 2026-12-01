"""NIH public website adapter, observed 2026-12-01; not an invented API.

Search: /discover?q=...&sort=relevant (official search UI).
Entry: server-rendered public submission metadata in Next Flight payloads.
Download: /api/download?submissionId=...&fileIds=... (official download UI).
NIH does not document a general stable developer API in its public FAQ.
Fail closed when this website contract changes; retain source references.
"""
import io,json,re,zipfile
from urllib.parse import urlencode,urlsplit,parse_qs
from html import unescape
from .http import get
from .contracts import License
from ..foundation.errors import PipelineError
from ..diagram_lab.generation import validate_glb

BASE='https://3d.nih.gov'

def parse_reference(value):
    value=str(value).strip();version=None
    if value.startswith(('https://','http://')):
        try:url=urlsplit(value);port=url.port
        except ValueError as error:raise PipelineError('INVALID_SOURCE_ID','Malformed NIH entry URL.') from error
        if url.scheme!='https' or url.hostname!='3d.nih.gov' or port not in (None,443) or url.username or url.password:raise PipelineError('INVALID_SOURCE_ID','Use an HTTPS entry URL from 3d.nih.gov.')
        match=re.fullmatch(r'/entries/((?:3DPX-)?\d{1,6})/?',url.path)
        if not match:raise PipelineError('INVALID_SOURCE_ID','Use an NIH entry ID or entry URL.')
        value=match[1];query=parse_qs(url.query)
        if set(query)-{'version'} or len(query.get('version',[]))>1:raise PipelineError('INVALID_SOURCE_ID','Only an optional NIH version parameter is supported.')
        version=next(iter(query.get('version',[])),None)
        if version and not re.fullmatch(r'\d{1,4}(?:\.\d{1,4})?',version):raise PipelineError('INVALID_SOURCE_ID','Invalid NIH version.')
    if not re.fullmatch(r'(?:3DPX-)?\d{1,6}',value):raise PipelineError('INVALID_SOURCE_ID','Invalid NIH entry identifier.')
    return str(int(value.removeprefix('3DPX-'))),version

def flight(html):
    chunks=re.findall(r'self\.__next_f\.push\(\[1,("(?:[^"\\]|\\.)*")\]\)',html)
    return ''.join(json.loads(c) for c in chunks)

def plain(text):return unescape(re.sub('<[^>]+>',' ',text or '')).strip()

def source_text(value,payload):
    # Next Flight can reference a length-prefixed UTF-8 text record. This is a
    # website contract, never treated as a documented scientific API.
    if isinstance(value,str) and re.fullmatch(r'\$[0-9a-f]+',value):
        match=re.search(r'(?:^|\n)'+re.escape(value[1:])+r':T([0-9a-f]+),',payload)
        if not match:return ''
        size=int(match.group(1),16)
        if size>100000:return ''
        return payload[match.end():].encode('utf-8')[:size].decode('utf-8',errors='strict')
    return value if isinstance(value,str) else ''

class NIHProvider:
    def __init__(self,client=None,registry=None):self.client,self.registry=client,registry

    def discover(self,query):
        if not 1<=len(query.strip())<=100:raise PipelineError('INVALID_SEARCH','Use a scientific search phrase of 1–100 characters.')
        if self.registry:
            local=[a for a in self.registry.search(query,'biology') if a.source.startswith('NIH')]
            if local:return [dict(id=a.id,source_url=a.source_url,license_status=a.license.identifier,provider='NIH 3D',cached=True) for a in local]
            cached=self.registry.query('nih-search',query.casefold())
            if cached is not None:return cached
        html=get(BASE+'/discover',params={'q':query,'sort':'relevant'},client=self.client,limit=3*1024*1024,timeout=8).decode('utf-8')
        ids=list(dict.fromkeys(re.findall(r'/entries/((?:3DPX-)?\d{1,6})(?!\d)',html)))[:20]
        result=[dict(id=id,source_url=BASE+'/entries/'+id,license_status='Inspect the individual entry before downloading',provider='NIH 3D') for id in ids]
        if not result:
            # The current search UI executes a deployment-specific Next server
            # action. Do not treat its client-rendered HTML as an empty catalog,
            # or invent a stable search API. Offer the real public search page.
            result=[dict(id=None,source_url=BASE+'/discover?'+urlencode({'q':query,'sort':'relevant'}),license_status='Inspect each entry before downloading',provider='NIH 3D',discovery_mode='external_reference',message='NIH search results are loaded by its website. Browse the linked public search, then retrieve a verified entry by its ID.')]
        if self.registry:self.registry.cache_query('nih-search',query.casefold(),result)
        return result

    def entry(self,id):
        id,version=parse_reference(id);key=id+('@'+version if version else '')
        if self.registry:
            cached=self.registry.query('nih-entry',key)
            if cached is not None and 'biology' in cached:return cached
        html=get(BASE+'/entries/'+id,**({'params':{'version':version}} if version else {}),client=self.client,limit=3*1024*1024,timeout=12).decode('utf-8')
        payload=flight(html)
        try:
            start=payload.index('"submission":')+len('"submission":');record,_=json.JSONDecoder().raw_decode(payload[start:].lstrip())
            if record['submissionStatus']!='Published':raise ValueError('Not published')
            if version and str(record['version'])!=version:raise ValueError('Requested source version was not returned')
            metadata=record['metadata'];license_id=metadata['license']
            urls=re.findall(r'https://creativecommons.org/licenses/[^"\\<> ]+',html)
            license_url=next((u for u in urls if '/by/4.0/' in u),'')
            allowed=license_id=='Public Domain' or license_id=='CC-BY' and bool(license_url)
            license=License(identifier='Public-Domain' if license_id=='Public Domain' else 'CC-BY-4.0' if allowed else license_id,url=license_url,attribution=plain(metadata.get('attributionInstructions')) or 'NIH 3D entry '+str(record['entryId']),redistribution=allowed,derivatives=allowed)
            files=list(record.get('inputFiles',[]))
            for run in record.get('workflowRuns',[]):files+=run.get('outputFiles',[])
            files=[{'id':f['fileId'],'name':f['name'],'size':f.get('fileSize',0)} for f in files if str(f.get('name','')).lower().endswith('.glb')]
            from .anatomy import context
            description=plain(source_text(metadata.get('description',''),payload))[:20000]
            taxonomy=source_text(metadata.get('taxonomy',''),payload)
            identity=context(metadata['title'],evidence=metadata['title']+'; taxonomy: '+taxonomy+'; '+description)
            if not identity.species:identity.species=context(taxonomy).species or context(description).species
            identity.region='whole organ'
            result=dict(id=str(record['entryId']),title=metadata['title'],version=str(record['version']),submission_id=record['submissionId'],source_url=BASE+'/entries/'+str(record['entryId']),license=license.model_dump(),files=files,biology=identity.model_dump())
            if self.registry:self.registry.cache_query('nih-entry',key,result)
            return result
        except (ValueError,KeyError,TypeError) as error:raise PipelineError('NIH_CONTRACT_CHANGED','NIH public metadata could not be verified. Open the source entry; no guessed API or model was used.',status=502) from error

    def download(self,entry,file_id):
        if not entry['license']['redistribution']:raise PipelineError('LICENSE_RESTRICTED','This NIH asset is an external reference only; redistribution permission was not verified.',status=403)
        file=next((f for f in entry['files'] if f['id']==file_id),None)
        if not file or file['size']>32*1024*1024:raise PipelineError('SOURCE_SIZE','Choose a listed GLB smaller than 32 MiB.')
        data=get(BASE+'/api/download',params={'submissionId':entry['submission_id'],'fileIds':str(file_id)},client=self.client,limit=32*1024*1024,timeout=60)
        if data[:2]==b'PK':
            try:
                with zipfile.ZipFile(io.BytesIO(data)) as archive:
                    files=[f for f in archive.infolist() if f.filename.lower().endswith('.glb')]
                    if len(files)!=1 or files[0].file_size>32*1024*1024:raise ValueError('Unbounded archive')
                    data=archive.read(files[0])
            except (ValueError,zipfile.BadZipFile) as error:raise PipelineError('INVALID_ARCHIVE','The NIH download did not contain one bounded GLB.') from error
        validate_glb(data)
        return data
