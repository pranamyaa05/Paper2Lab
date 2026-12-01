"""Stable error envelopes even for validation, missing routes and unexpected crashes."""
import logging
from fastapi import HTTPException,Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

def install(app):
    @app.exception_handler(StarletteHTTPException)
    async def http_error(request:Request,error):
        message=error.detail if isinstance(error.detail,str) else 'The request does not match the supported scientific schema.'
        detail=[{k:v for k,v in item.items() if k in {'loc','type','msg'}} for item in error.detail] if isinstance(error.detail,list) else message
        return JSONResponse({'error':{'code':f'HTTP_{error.status_code}','message':message,'retryable':error.status_code>=500},'detail':detail},status_code=error.status_code,headers=error.headers)
    @app.exception_handler(RequestValidationError)
    async def invalid_request(request:Request,error):
        details=[{'loc':list(e['loc']),'type':e['type'],'msg':e['msg']} for e in error.errors()]
        return JSONResponse({'error':{'code':'INVALID_REQUEST','message':'The request contains invalid or missing fields.','retryable':False},'detail':details},status_code=422)
    @app.exception_handler(Exception)
    async def unexpected(request:Request,error):
        # Never log request bodies, credentials, provider payloads or exception messages.
        logging.getLogger('paper2lab').error('Unhandled backend exception: %s',type(error).__name__)
        return JSONResponse({'error':{'code':'INTERNAL_ERROR','message':'The backend could not complete the request. Check server logs and retry.','retryable':True}},status_code=500)
