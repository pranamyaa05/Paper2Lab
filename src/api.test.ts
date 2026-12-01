import {afterEach,expect,it,vi} from 'vitest';
import {readJson,fetchJson} from './api';
afterEach(()=>vi.unstubAllGlobals());
it.each([200,502,503])('reports empty HTTP %s bodies without a JSON parser exception',async status=>{await expect(readJson(new Response('',{status}))).rejects.toMatchObject({code:'EMPTY_RESPONSE',status});});
it('reports proxy HTML without rendering or exposing the HTML',async()=>{await expect(readJson(new Response('<html>proxy secret</html>',{status:502}))).rejects.toMatchObject({code:'NON_JSON_RESPONSE'});});
it('preserves structured provider errors',async()=>{await expect(readJson(new Response(JSON.stringify({error:{code:'GEMINI_TEMPORARILY_UNAVAILABLE',message:'Try later'}}),{status:503}))).rejects.toMatchObject({code:'GEMINI_TEMPORARILY_UNAVAILABLE',message:'Try later'});});
it('parses JSON and safely handles network failures',async()=>{expect(await readJson(new Response('{"ok":true}'))).toEqual({ok:true});vi.stubGlobal('fetch',vi.fn().mockRejectedValue(new TypeError('Failed to fetch')));await expect(fetchJson('/api/test')).rejects.toMatchObject({code:'BACKEND_UNAVAILABLE'});});
it('reports a timeout without retrying',async()=>{const fetch=vi.fn().mockRejectedValue(new DOMException('timeout','TimeoutError'));vi.stubGlobal('fetch',fetch);await expect(fetchJson('/api/test')).rejects.toMatchObject({code:'REQUEST_TIMEOUT'});expect(fetch).toHaveBeenCalledTimes(1);});
