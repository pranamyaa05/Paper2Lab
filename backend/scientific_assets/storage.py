"""Local content-addressed blobs, with an explicitly enabled S3-compatible backend.

No bucket creation, public ACL, paid service discovery or implicit credential lookup.
The SDK client is created only when an explicitly enabled cloud operation occurs.
"""
import hashlib,io,os,re
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit
from ..foundation.errors import PipelineError

MAX_BLOB=32*1024*1024

@lru_cache(maxsize=8)
def s3_client(endpoint,region):
    import boto3
    from botocore.config import Config
    return boto3.client('s3',region_name=region,endpoint_url=endpoint,config=Config(connect_timeout=5,read_timeout=20,retries={'total_max_attempts':1,'mode':'standard'},max_pool_connections=4,s3={'addressing_style':'path' if endpoint else 'auto'}))

class LocalAssetStorage:
    def __init__(self,root):self.root=Path(root);self.root.mkdir(parents=True,exist_ok=True)
    def put(self,data):
        if not 20<=len(data)<=MAX_BLOB:raise PipelineError('ASSET_SIZE','Invalid scientific asset size.')
        digest=hashlib.sha256(data).hexdigest();path=self.root/(digest+'.glb')
        if not path.exists():
            import uuid
            temp=path.with_suffix('.'+uuid.uuid4().hex+'.tmp');temp.write_bytes(data);os.replace(temp,path)
        return digest
    def read(self,digest):
        if not re.fullmatch(r'[a-f0-9]{64}',digest):raise PipelineError('NOT_FOUND','Asset not found.',status=404)
        path=self.root/(digest+'.glb')
        if not path.is_file():return None
        data=path.read_bytes()
        if hashlib.sha256(data).hexdigest()!=digest:raise PipelineError('ASSET_INTEGRITY','Cached asset checksum failed.')
        return data

class S3AssetStorage(LocalAssetStorage):
    def __init__(self,root,client=None):
        super().__init__(root);self.client=client
        if os.getenv('AWS_ASSET_STORAGE_ENABLED','false').lower()!='true':raise PipelineError('CLOUD_STORAGE_DISABLED','S3 asset operations require explicit AWS_ASSET_STORAGE_ENABLED=true.',status=503)
        self.bucket=os.getenv('ASSET_S3_BUCKET','')
        if not self.bucket:raise PipelineError('STORAGE_CONFIG','ASSET_S3_BUCKET must identify an existing bucket.',status=503)
        self.prefix=os.getenv('ASSET_S3_PREFIX','paper2lab/assets').strip('/')
        if not re.fullmatch(r'[A-Za-z0-9_/-]{1,100}',self.prefix) or '..' in self.prefix:raise PipelineError('STORAGE_CONFIG','Invalid asset key prefix.',status=503)
    def sdk(self):
        if self.client is None:
            endpoint=os.getenv('ASSET_S3_ENDPOINT') or None
            if endpoint:
                url=urlsplit(endpoint)
                if url.scheme!='https' and not(url.scheme=='http' and url.hostname in {'127.0.0.1','localhost'}):raise PipelineError('STORAGE_CONFIG','S3-compatible endpoints require HTTPS, except localhost.',status=503)
            self.client=s3_client(endpoint,os.getenv('AWS_REGION','us-east-1'))
        return self.client
    def key(self,digest):return self.prefix+'/'+digest+'.glb'
    def put(self,data):
        digest=super().put(data)
        context=hashlib.sha256((self.bucket+'/'+self.prefix+'/'+os.getenv('ASSET_S3_ENDPOINT','')).encode()).hexdigest()[:16]
        marker=self.root/(digest+'.s3-'+context+'.ok')
        if marker.is_file():return digest
        from boto3.s3.transfer import TransferConfig
        self.sdk().upload_fileobj(io.BytesIO(data),self.bucket,self.key(digest),ExtraArgs={'ContentType':'model/gltf-binary','ServerSideEncryption':'AES256','Metadata':{'sha256':digest}},Config=TransferConfig(max_concurrency=1,use_threads=False))
        marker.write_text('uploaded',encoding='ascii')
        return digest
    def read(self,digest):
        data=super().read(digest)
        if data is not None:return data
        response=self.sdk().get_object(Bucket=self.bucket,Key=self.key(digest));body=response['Body']
        try:data=body.read(MAX_BLOB+1)
        finally:body.close()
        if len(data)>MAX_BLOB or hashlib.sha256(data).hexdigest()!=digest:raise PipelineError('ASSET_INTEGRITY','Remote asset checksum or size failed.')
        super().put(data);return data

def storage(root):
    kind=os.getenv('ASSET_STORAGE','local')
    if kind not in {'local','s3'}:raise PipelineError('STORAGE_CONFIG','ASSET_STORAGE must be local or s3.',status=503)
    return S3AssetStorage(root) if kind=='s3' else LocalAssetStorage(root)
