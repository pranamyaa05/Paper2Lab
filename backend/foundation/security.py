import hashlib
import secrets
import time
from collections import OrderedDict, deque
from threading import Lock
from fastapi import Request
from starlette.responses import JSONResponse
from .errors import PipelineError


def token_hash(token: str):
    return hashlib.sha256(token.encode()).hexdigest()


def valid_token(token: str, digest: str):
    return len(token) <= 200 and secrets.compare_digest(token_hash(token), digest)


class LocalRateLimiter:
    """Single-process defense. Production also needs ingress/distributed quotas."""
    def __init__(self):
        self.entries, self.lock = OrderedDict(), Lock()

    def check(self, request: Request, limit: int):
        key = request.client.host if request.client else 'unknown'
        current = time.monotonic()
        with self.lock:
            queue = self.entries.setdefault(key, deque())
            while queue and queue[0] <= current - 60:
                queue.popleft()
            if len(queue) >= limit:
                raise PipelineError('RATE_LIMIT', 'Too many processing requests. Retry after one minute.', True, 429)
            queue.append(current)
            self.entries.move_to_end(key)
            if len(self.entries) > 4096:
                self.entries.popitem(last=False)


class BodyLimitExceeded(Exception):
    pass


class FoundationIngress:
    """Count streamed bytes before multipart parsing; never trust Content-Length."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http' or not scope['path'].startswith(('/api/v1/', '/api/diagram-lab/')):
            return await self.app(scope, receive, send)
        limit = 9 * 1024 * 1024 if scope['path'] == '/api/v1/diagrams' else 6*1024*1024 if scope['path']=='/api/diagram-lab/jobs' else 256 * 1024
        count = 0
        async def bounded_receive():
            nonlocal count
            message = await receive()
            count += len(message.get('body', b''))
            if count > limit:
                raise BodyLimitExceeded()
            return message
        async def no_cache_send(message):
            if message['type'] == 'http.response.start':
                message['headers'] = list(message.get('headers', [])) + ([] if '/assets/' in scope['path'] else [(b'cache-control', b'no-store')]) + [(b'x-content-type-options', b'nosniff')]
            await send(message)
        try:
            await self.app(scope, bounded_receive, no_cache_send)
        except BodyLimitExceeded:
            await JSONResponse({'error':{'code':'REQUEST_SIZE','message':'Request exceeds its byte limit.','retryable':False}}, status_code=413)(scope, receive, no_cache_send)
