import json,sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from .contracts import ScientificAsset

ROOT=Path(__file__).resolve().parents[2]

class ScientificAssetRegistry:
    """A provider-independent persistent catalogue; cached records need no network."""
    def __init__(self,root:Path):
        self.root=Path(root);self.root.mkdir(parents=True,exist_ok=True)
        with self.db() as db:
            db.execute('CREATE TABLE IF NOT EXISTS scientific_assets(id TEXT PRIMARY KEY,record TEXT NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS scientific_queries(provider TEXT,query TEXT,response TEXT,created REAL,PRIMARY KEY(provider,query))')
        seed=ROOT/'public/scientific/catalog.json'
        if seed.is_file():
            for record in json.loads(seed.read_text(encoding='utf-8')):self.register(ScientificAsset.model_validate(record))

    @contextmanager
    def db(self):
        db=sqlite3.connect(self.root/'scientific-assets.sqlite3',timeout=10)
        try:yield db;db.commit()
        except Exception:db.rollback();raise
        finally:db.close()

    def query(self,provider,query):
        with self.db() as db:row=db.execute('SELECT response,created FROM scientific_queries WHERE provider=? AND query=?',(provider,query)).fetchone()
        return json.loads(row[0]) if row and time.time()-row[1]<3600 else None

    def cache_query(self,provider,query,value):
        with self.db() as db:db.execute('INSERT OR REPLACE INTO scientific_queries VALUES(?,?,?,?)',(provider,query,json.dumps(value),time.time()))

    def register(self,asset:ScientificAsset):
        from .education import enrich
        asset=enrich(asset)
        with self.db() as db:db.execute('INSERT OR REPLACE INTO scientific_assets VALUES(?,?)',(asset.id,asset.model_dump_json()))
        return asset

    def get(self,id):
        with self.db() as db:row=db.execute('SELECT record FROM scientific_assets WHERE id=?',(id,)).fetchone()
        from .education import enrich
        return enrich(ScientificAsset.model_validate_json(row[0])) if row else None

    def search(self,topic='',subject=None):
        with self.db() as db:rows=db.execute('SELECT record FROM scientific_assets ORDER BY id').fetchall()
        from .education import enrich
        result=[enrich(ScientificAsset.model_validate_json(row[0])) for row in rows]
        return [a for a in result if (not topic or topic.casefold().replace('_',' ') in (a.topic+' '+a.title).casefold().replace('_',' ')) and (not subject or a.subject==subject)]
