"""Generate original reusable assets with the same worker used by uploaded diagrams."""
import json
import hashlib
from pathlib import Path
from backend.core_lab.catalog import ROOT, IDS, catalog, plan
from backend.diagram_lab.blender_worker import BlenderWorker
from backend.diagram_lab.generation import validate_glb


def main():
    worker=BlenderWorker(ROOT/'.local/core-assets')
    output=ROOT/'public/models/core';output.mkdir(parents=True,exist_ok=True)
    reports=[]
    for id in IDS:
        data=worker.build(id,plan(id));doc=validate_glb(data)
        name=f'{id}-{hashlib.sha256(data).hexdigest()[:16]}.glb'
        (output/name).write_bytes(data)
        reports.append(dict(id=id,asset_url=f'/models/core/{name}',bytes=len(data),meshes=len(doc['meshes']),nodes=len(doc.get('nodes',[])),textures=len(doc.get('images',[]))))
        print(json.dumps(reports[-1]),flush=True)
    public=ROOT/'public/core';public.mkdir(exist_ok=True)
    manifest_path=ROOT/'public/models/manifest.json';manifest=json.loads(manifest_path.read_text())
    manifest['assets'].update({item['id']:item['asset_url'] for item in reports})
    manifest['core_assets']=reports
    manifest_path.write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    (public/'catalog.json').write_text(json.dumps(catalog(),indent=2),encoding='utf-8')


if __name__=='__main__':main()
