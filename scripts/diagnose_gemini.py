"""Explicit live diagnostic. Run manually; never imported by automated tests.

Records only sanitized protocol metadata, never credentials or image contents.
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from dotenv import load_dotenv
from google.genai import errors,types
from backend.diagram_lab.free_tier import require_free_project,sdk_client,FREE_MODEL
from backend.diagram_lab.providers import preview_for_provider,prompt
from backend.diagram_lab.contracts import DiagramSpec
import os

def main():
    parser=argparse.ArgumentParser();parser.add_argument('image');parser.add_argument('--stage',choices=['text','image','json','original-schema'],required=True)
    args=parser.parse_args();load_dotenv();require_free_project()
    key=os.environ['GEMINI_API_KEY'];client=sdk_client(key)
    config={'max_output_tokens':300}
    contents='Reply with exactly OK.'
    record={'stage':args.stage,'model':FREE_MODEL,'endpoint':'generativelanguage.googleapis.com/v1beta','retries':0}
    if args.stage!='text':
        image,mime=preview_for_provider(Path(args.image).read_bytes())
        record.update(image_mime=mime,image_bytes=len(image),image_sha256=hashlib.sha256(image).hexdigest())
        contents=[types.Part.from_text(text='Identify this diagram and name three visible labeled components.'),types.Part.from_bytes(data=image,mime_type=mime)]
    if args.stage=='json':
        config.update(response_mime_type='application/json',response_json_schema={'type':'object','properties':{'topic':{'type':'string'},'components':{'type':'array','items':{'type':'string'}}},'required':['topic','components']})
    if args.stage=='original-schema':
        contents[0]=types.Part.from_text(text=prompt())
        config.update(response_mime_type='application/json',response_json_schema=DiagramSpec.model_json_schema(),temperature=.1,max_output_tokens=10000,automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),tools=[])
    record['configuration']={k:v for k,v in config.items() if k not in ('response_json_schema','automatic_function_calling')}
    record['schema_bytes']=len(json.dumps(config.get('response_json_schema',{})))
    try:
        response=client.models.generate_content(model=FREE_MODEL,contents=contents,config=types.GenerateContentConfig(**config))
        record.update(success=True,text=response.text,model_version=response.model_version,usage=response.usage_metadata.model_dump(mode='json',exclude_none=True))
    except errors.APIError as error:
        record.update(success=False,code=error.code,status=error.status,message=(error.message or '').replace(key,'[redacted]')[:5000])
    finally:client.close()
    target=Path('.local/generic-live/diagnostics');target.mkdir(parents=True,exist_ok=True)
    (target/(args.stage+'.json')).write_text(json.dumps(record,indent=2),encoding='utf-8')
    print(json.dumps(record,indent=2))

if __name__=='__main__':main()
