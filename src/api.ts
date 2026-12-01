/** All API failures become useful errors, including an empty Vite 502 response. */
export class ApiError extends Error {
 constructor(message:string,public code:string,public status=0){super(message);this.name='ApiError';}
}
export async function readJson<T=any>(response:Response):Promise<T>{
 let text:string;
 try{text=await response.text();}catch{throw new ApiError('The backend response was interrupted. Check the server and retry.','RESPONSE_INTERRUPTED',response.status);}
 if(!text.trim())throw new ApiError(`The backend returned an empty response (HTTP ${response.status}). It may be restarting; retry when it is ready.`,'EMPTY_RESPONSE',response.status);
 let data:any;
 try{data=JSON.parse(text);}catch{throw new ApiError(`The server returned a non-JSON response (HTTP ${response.status}). Check the API address or proxy and retry.`,'NON_JSON_RESPONSE',response.status);}
 if(!response.ok){const message=data?.error?.message??(typeof data?.detail==='string'?data.detail:undefined);throw new ApiError(message??`The backend request failed (HTTP ${response.status}).`,data?.error?.code??'HTTP_ERROR',response.status);}
 return data as T;
}
export async function fetchJson<T=any>(url:string,init:RequestInit={},timeout=15000):Promise<T>{
 try{return await readJson<T>(await fetch(url,{...init,signal:AbortSignal.any([...(init.signal?[init.signal]:[]),AbortSignal.timeout(timeout)])}));}
 catch(error){
  if(error instanceof ApiError)throw error;
  if(init.signal?.aborted)throw error;
  if(error instanceof Error&&error.name==='TimeoutError')throw new ApiError('The backend request timed out. No request was automatically retried.','REQUEST_TIMEOUT');
  throw new ApiError('The backend could not be reached. Check the connection and server, then retry.','BACKEND_UNAVAILABLE');
 }
}
