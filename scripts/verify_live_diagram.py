"""Manual, opt-in real upload through Vite. Never runs as part of pytest."""
import argparse,json,time
from pathlib import Path
import httpx

def main():
    parser=argparse.ArgumentParser();parser.add_argument('image');parser.add_argument('--name',required=True);parser.add_argument('--url',default='http://127.0.0.1:5174');args=parser.parse_args()
    folder=Path('.local/generic-live');folder.mkdir(parents=True,exist_ok=True)
    with httpx.Client(base_url=args.url,timeout=30) as client:
        response=client.post('/api/diagram-lab/jobs',files={'file':(Path(args.image).name,Path(args.image).read_bytes(),'image/png')});response.raise_for_status()
        private=response.json();headers={'Authorization':'Bearer '+private['access_token']}
        path=folder/(args.name+'-private.json');path.write_text(json.dumps(private),encoding='utf-8')
        last=None
        for _ in range(480):
            response=client.get('/api/diagram-lab/jobs/'+private['job_id'],headers=headers);response.raise_for_status();body=response.json()
            if body['status']!=last:print(body['status'],flush=True);last=body['status']
            if last in ('ready','failed','unsupported','interrupted'):
                private['response']=body;path.write_text(json.dumps(private,indent=2),encoding='utf-8')
                if last!='ready':print(json.dumps(body['error']));raise SystemExit(1)
                result=body['result']
                print(json.dumps({k:result.get(k) for k in ('topic','analysis_source','analysis_cache_hit','model_cache_hit','generation_method','recognition_evidence')},indent=2),flush=True)
                asset=result['render'].get('asset_url')
                if asset:
                    raw=client.get(asset);raw.raise_for_status();(folder/(args.name+'.glb')).write_bytes(raw.content);print('GLB bytes:',len(raw.content),flush=True)
                return
            time.sleep(.5)
        raise SystemExit('Timeout; no resubmission made')

if __name__=='__main__':main()
