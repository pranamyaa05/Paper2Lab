"""Only provider-owned HTTPS endpoints; bounded reads, no ambient credentials."""
import httpx,time
from .errors import PipelineError

def get(url,*,params=None,client=None,limit=2*1024*1024,timeout=40):
    def call(c):
        started=time.monotonic()
        try:
            with c.stream('GET',url,params=params,timeout=httpx.Timeout(timeout,connect=min(8,timeout))) as response:
                if response.status_code==404:raise PipelineError('SOURCE_NOT_FOUND','The scientific source has no matching record or 3D conformer.',status=404)
                if response.status_code==429:raise PipelineError('SOURCE_RATE_LIMIT','The scientific source is rate limited. Use cached experiments or retry later.',True,429)
                if response.status_code!=200:raise PipelineError('SOURCE_UNAVAILABLE',f'The scientific source returned HTTP {response.status_code}. No substitute model was generated.',True,502)
                data=bytearray()
                for chunk in response.iter_bytes():
                    if time.monotonic()-started>timeout:raise PipelineError('SOURCE_TIMEOUT','The scientific source exceeded its download time budget. No request was automatically repeated.',True,504)
                    data.extend(chunk)
                    if len(data)>limit:raise PipelineError('SOURCE_SIZE','The source asset exceeds the configured download budget.',status=413)
                return bytes(data)
        except httpx.TimeoutException as error:raise PipelineError('SOURCE_TIMEOUT','The scientific source timed out; no automatic request was repeated.',True,504) from error
        except httpx.HTTPError as error:raise PipelineError('SOURCE_CONNECTION','The scientific source could not be reached. Cached experiments remain available.',True,502) from error
    if client is not None:return call(client)
    with httpx.Client(timeout=httpx.Timeout(timeout,connect=min(10,timeout)),follow_redirects=False,trust_env=False,headers={'User-Agent':'Paper2Lab educational scientific asset retrieval'}) as c:return call(c)
