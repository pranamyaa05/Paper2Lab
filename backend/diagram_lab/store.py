import hashlib
import json
import os
import secrets
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4
from ..scientific_assets.storage import storage
from ..foundation.errors import PipelineError


class Store:
    """Local MVP persistence with short transactions and content-addressed shared assets."""
    def __init__(self,root:Path):
        self.root=root.resolve();self.root.mkdir(parents=True,exist_ok=True)
        (self.root/'assets').mkdir(exist_ok=True);(self.root/'originals').mkdir(exist_ok=True)
        with self.db() as db:
            db.executescript('''
              PRAGMA journal_mode=WAL;
              CREATE TABLE IF NOT EXISTS analyses(hash TEXT PRIMARY KEY,version TEXT NOT NULL,output TEXT NOT NULL,source TEXT NOT NULL,created REAL NOT NULL);
              CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY,token_hash TEXT NOT NULL,image_hash TEXT NOT NULL,filename TEXT NOT NULL,mime TEXT NOT NULL,original TEXT NOT NULL,status TEXT NOT NULL,progress INTEGER NOT NULL DEFAULT 0,payload TEXT NOT NULL,error TEXT,provider_task TEXT,created REAL NOT NULL);
              CREATE TABLE IF NOT EXISTS experiments(id TEXT PRIMARY KEY,job_id TEXT NOT NULL,token_hash TEXT NOT NULL,payload TEXT NOT NULL,created REAL NOT NULL);
              CREATE TABLE IF NOT EXISTS model_cache(key TEXT PRIMARY KEY,render TEXT NOT NULL,created REAL NOT NULL);
              CREATE TABLE IF NOT EXISTS provider_state(key TEXT PRIMARY KEY,value TEXT NOT NULL);
              CREATE TABLE IF NOT EXISTS recognition_events(id INTEGER PRIMARY KEY AUTOINCREMENT,job_id TEXT NOT NULL,image_hash TEXT NOT NULL,metadata TEXT NOT NULL,created REAL NOT NULL);
              CREATE TABLE IF NOT EXISTS asset_blobs(digest TEXT PRIMARY KEY,created REAL NOT NULL);
              PRAGMA user_version=1;
            ''')
            # Restarting must not resubmit a potentially paid operation.
            db.execute("UPDATE jobs SET status='interrupted',error=? WHERE status NOT IN ('ready','discovery_required','failed','unsupported','awaiting_generation_approval','interrupted')",(json.dumps({'code':'INTERRUPTED','message':'Processing was interrupted. Submit the image again to reuse any valid cached analysis; paid work is not automatically resubmitted.'}),))

    @contextmanager
    def db(self):
        db=sqlite3.connect(self.root/'experiments.sqlite3',timeout=10)
        db.row_factory=sqlite3.Row
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback();raise
        finally:db.close()

    def create_job(self,data,mime,filename):
        id=str(uuid4());token=secrets.token_urlsafe(32);digest=hashlib.sha256(data).hexdigest()
        path=self.root/'originals'/id
        with os.fdopen(os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'wb') as file:file.write(data)
        try:
            with self.db() as db:
                db.execute('BEGIN IMMEDIATE')
                queued=db.execute("SELECT count(*) FROM jobs WHERE status NOT IN ('ready','discovery_required','failed','unsupported','interrupted')").fetchone()[0]
                if queued>=max(1,min(20,int(os.getenv('MAX_QUEUED_DIAGRAMS','6')))):raise PipelineError('QUEUE_FULL','The bounded diagram queue is full. Retry after the current jobs finish.',True,429)
                db.execute('INSERT INTO jobs(id,token_hash,image_hash,filename,mime,original,status,payload,created) VALUES(?,?,?,?,?,?,?,?,?)',(id,self.token_hash(token),digest,filename[:128],mime,str(path),'queued','{}',time.time()))
        except Exception:path.unlink(missing_ok=True);raise
        return id,token

    @staticmethod
    def token_hash(token):return hashlib.sha256(token.encode()).hexdigest()

    def job(self,id,token=None):
        with self.db() as db:row=db.execute('SELECT * FROM jobs WHERE id=?',(id,)).fetchone()
        if row is None or (token is not None and (len(token)>200 or not secrets.compare_digest(row['token_hash'],self.token_hash(token)))):return None
        return {**dict(row),'payload':json.loads(row['payload']),'error':json.loads(row['error']) if row['error'] else None}

    def update(self,id,status,progress=0,payload=None,error=None,task=None):
        with self.db() as db:
            db.execute('UPDATE jobs SET status=?,progress=?,error=? WHERE id=?',(status,int(progress),json.dumps(error) if error else None,id))
            if payload is not None:db.execute('UPDATE jobs SET payload=? WHERE id=?',(json.dumps(payload,allow_nan=False),id))
            if task:db.execute('UPDATE jobs SET provider_task=? WHERE id=?',(task,id))

    def claim_generation(self,id):
        with self.db() as db:
            result=db.execute("UPDATE jobs SET status='generating_model' WHERE id=? AND (status='awaiting_generation_approval' OR (status='failed' AND provider_task IS NOT NULL))",(id,))
            return result.rowcount==1

    def analysis(self,digest,version):
        with self.db() as db:row=db.execute('SELECT * FROM analyses WHERE hash=? AND version=?',(digest,version)).fetchone()
        if row and time.time()-row['created']<7*86400:return json.loads(row['output']),row['source']
        return None

    def cache_analysis(self,digest,version,spec,source):
        with self.db() as db:db.execute('INSERT OR REPLACE INTO analyses VALUES(?,?,?,?,?)',(digest,version,json.dumps(spec,allow_nan=False),source,time.time()))

    def asset(self,data):
        digest=storage(self.root/'assets').put(data)
        with self.db() as db:db.execute('INSERT OR IGNORE INTO asset_blobs VALUES(?,?)',(digest,time.time()))
        return f'/api/diagram-lab/assets/{digest}.glb'

    def model(self,key):
        with self.db() as db:row=db.execute('SELECT render FROM model_cache WHERE key=?',(key,)).fetchone()
        return json.loads(row['render']) if row else None

    def cache_model(self,key,render):
        with self.db() as db:db.execute('INSERT OR REPLACE INTO model_cache VALUES(?,?,?)',(key,json.dumps(render,allow_nan=False),time.time()))

    def exact_analysis(self,digest,version):
        with self.db() as db:rows=db.execute("SELECT payload FROM jobs WHERE image_hash=? AND status='ready' ORDER BY created DESC LIMIT 20",(digest,)).fetchall()
        for row in rows:
            bundle=json.loads(row['payload'])
            if bundle.get('analysis_version')==version:return bundle['analysis'],bundle['analysis_source']
        return None

    def provider_state(self,key,default=None):
        with self.db() as db:row=db.execute('SELECT value FROM provider_state WHERE key=?',(key,)).fetchone()
        return json.loads(row['value']) if row else default

    def set_provider_state(self,key,value):
        with self.db() as db:db.execute('INSERT OR REPLACE INTO provider_state VALUES(?,?)',(key,json.dumps(value,allow_nan=False)))

    def recognition_event(self,job,metadata):
        with self.db() as db:db.execute('INSERT INTO recognition_events(job_id,image_hash,metadata,created) VALUES(?,?,?,?)',(job['id'],job['image_hash'],json.dumps(metadata,allow_nan=False),time.time()))

    def recognition_events(self,id):
        with self.db() as db:rows=db.execute('SELECT metadata,created FROM recognition_events WHERE job_id=? ORDER BY id',(id,)).fetchall()
        return [{**json.loads(row['metadata']),'created':row['created']} for row in rows]

    def generated_models(self):
        with self.db() as db:rows=db.execute('SELECT key,render FROM model_cache ORDER BY created DESC LIMIT 100').fetchall()
        result=[]
        for row in rows:
            render=json.loads(row['render'])
            if render.get('scene_spec_version'):
                result.append(dict(model_id=row['key'],topic=render.get('scientific_topic'),asset_path=render.get('asset_url'),solver_id=None,version=render['scene_spec_version'],components=[n['id'] for n in render.get('nodes',[]) if n.get('label')],source='Generated geometric approximation; shared cached asset',validation='Bounded scene and GLB structure validated; scientific accuracy unverified'))
        return result

    def save(self,job,parameters,verification=None,view_state=None,initial_state=None):
        bundle={**job['payload'],'parameters':parameters}
        if view_state is not None:bundle['view_state']=view_state
        if bundle.get('simulation'):
            bundle['simulation']={**bundle['simulation'],'parameters':parameters,'verification':verification}
        if bundle.get('experiment_spec'):
            bundle['experiment_spec']={**bundle['experiment_spec'],'parameters':parameters}
            if initial_state is not None:bundle['experiment_spec']['initial_state']=initial_state
        id=bundle['id']
        with self.db() as db:db.execute('INSERT OR REPLACE INTO experiments VALUES(?,?,?,?,?)',(id,job['id'],job['token_hash'],json.dumps(bundle,allow_nan=False),time.time()))
        return bundle

    def experiment(self,id,token):
        with self.db() as db:row=db.execute('SELECT * FROM experiments WHERE id=?',(id,)).fetchone()
        if row is None or len(token)>200 or not secrets.compare_digest(row['token_hash'],self.token_hash(token)):return None
        return json.loads(row['payload'])
