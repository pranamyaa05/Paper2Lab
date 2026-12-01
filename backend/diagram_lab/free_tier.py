"""Fail-closed free-project policy. Google, not the SDK, controls project billing."""
import os
import time
from google import genai
from google.genai import types, errors
from ..foundation.errors import PipelineError

FREE_MODEL='gemini-3.1-flash-lite'


def enabled():return os.getenv('AI_FREE_TIER_ENABLED','false').lower()=='true'


def policy_status():
    if os.getenv('AI_ALLOW_PAID_REQUESTS','false').lower()=='true':return 'PAID_POLICY_CONFLICT','Free-only recognition requires AI_ALLOW_PAID_REQUESTS=false. No request was sent.'
    if not os.getenv('GEMINI_API_KEY'):return 'UNDERSTANDING_NOT_CONFIGURED','Save GEMINI_API_KEY in the backend .env file. No image request has been sent.'
    if os.getenv('GEMINI_MODEL',FREE_MODEL)!=FREE_MODEL:return 'MODEL_NOT_ALLOWED',f'Free-only recognition is restricted to the explicitly selected {FREE_MODEL}; no model fallback is allowed.'
    if not enabled():return 'FREE_TIER_DISABLED','Enable AI_FREE_TIER_ENABLED=true to authorize free-project image recognition. Paid requests remain disabled.'
    if os.getenv('AI_FREE_TIER_PROJECT_CONFIRMED','false').lower()!='true':return 'FREE_PROJECT_NOT_CONFIRMED','Confirm that this key belongs to a Google AI Studio Free-tier project with billing disabled, then set AI_FREE_TIER_PROJECT_CONFIRMED=true. The SDK cannot verify project billing.'
    return None,'Gemini free-project recognition enabled. Project billing-disabled status is operator-confirmed, not independently audited by this app.'


def require_free_project():
    code,message=policy_status()
    if code:raise PipelineError(code,message,status=403 if code!='UNDERSTANDING_NOT_CONFIGURED' else 503)


def sdk_client(key):
    # Explicit Developer API credentials; no ADC, Vertex, paid tools, routing or retries.
    return genai.Client(api_key=key,enterprise=False,http_options=types.HttpOptions(timeout=60000,retry_options=types.HttpRetryOptions(attempts=1)))


class QuotaExceeded(PipelineError):
    def __init__(self,delay=None):
        self.retry_after_seconds=delay
        super().__init__('GEMINI_QUOTA_EXHAUSTED','Gemini free-project quota is exhausted. No retry, billing upgrade or alternate model was attempted. Retry later after the provider quota resets.',True,429)


def safe_sdk_error(error):
    code=getattr(error,'code',None)
    if code==429:
        delay=None;body=getattr(error,'details',{}) or {}
        for detail in body.get('error',{}).get('details',[]):
            if str(detail.get('@type','')).endswith('RetryInfo'):
                try:delay=max(1,min(86400,float(str(detail['retryDelay']).removesuffix('s'))))
                except (ValueError,KeyError):pass
        return QuotaExceeded(delay)
    if code in (401,403):return PipelineError('GEMINI_ACCESS_DENIED','Gemini refused this key or model. Check key restrictions and Free-tier access; no alternate provider was used.',status=503)
    if code==404:return PipelineError('GEMINI_MODEL_UNAVAILABLE','The requested Gemini model is not available to this project. No fallback model was used.',status=503)
    if code==503:return PipelineError('GEMINI_TEMPORARILY_UNAVAILABLE','Gemini is temporarily unavailable or experiencing high demand (HTTP 503). No automatic retry or fallback was made. Try again later; existing experiments remain available.',True,503)
    if code==400:
        message=(getattr(error,'message','') or '').lower()
        if 'schema' in message or 'constraint' in message:return PipelineError('GEMINI_SCHEMA_REJECTED','Gemini rejected the structured-output schema. The backend protocol diagnostic contains the sanitized reason. No retry or provider fallback was made.',status=502)
        return PipelineError('GEMINI_INVALID_REQUEST','Gemini rejected the request as invalid (HTTP 400). Check the sanitized backend diagnostic for model, image or parameter errors. No automatic retry was made.',status=502)
    return PipelineError('GEMINI_REQUEST_FAILED',f'Gemini request failed (HTTP {code or "unknown"}). No automatic retry or provider fallback was made.',status=502)
