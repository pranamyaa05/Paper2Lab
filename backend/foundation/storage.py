import io
import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Protocol
from uuid import uuid4
import boto3
from botocore.config import Config
from .config import Settings

KEY = re.compile(r'^[a-f0-9]{32}/(?:original|preview)\.(?:png|jpg|pdf)$')


class Storage(Protocol):
    def put(self, key: str, data: bytes, content_type: str) -> None: ...
    def get(self, key: str, limit: int) -> bytes: ...
    def delete(self, key: str) -> None: ...


class LocalStorage:
    def __init__(self, root: Path):
        self.root = root.resolve()

    def path(self, key):
        if not KEY.fullmatch(key):
            raise ValueError('Invalid private object key')
        path = (self.root / key).resolve()
        if not path.is_relative_to(self.root):
            raise ValueError('Private object path escapes storage')
        return path

    def put(self, key, data, content_type):
        path = self.path(key)
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        temporary = path.with_name(uuid4().hex + '.tmp')
        try:
            with os.fdopen(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'wb') as file:
                file.write(data)
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)

    def get(self, key, limit):
        with self.path(key).open('rb') as file:
            data = file.read(limit + 1)
        if len(data) > limit:
            raise ValueError('Private object exceeds its stored size limit')
        return data

    def delete(self, key):
        self.path(key).unlink(missing_ok=True)


@lru_cache(maxsize=4)
def aws_client(service: str, region: str):
    return boto3.client(service, region_name=region, config=Config(
        connect_timeout=5, read_timeout=30, retries={'mode': 'adaptive', 'total_max_attempts': 2}))


class S3Storage:
    def __init__(self, bucket: str, client):
        self.bucket, self.client = bucket, client

    def checked(self, key):
        if not KEY.fullmatch(key):
            raise ValueError('Invalid private object key')
        return key

    def put(self, key, data, content_type):
        self.client.upload_fileobj(io.BytesIO(data), self.bucket, self.checked(key), ExtraArgs={
            'ContentType': content_type, 'ServerSideEncryption': 'AES256'})

    def get(self, key, limit):
        response = self.client.get_object(Bucket=self.bucket, Key=self.checked(key))
        try:
            data = response['Body'].read(limit + 1)
        finally:
            response['Body'].close()
        if len(data) > limit:
            raise ValueError('Stored object is too large')
        return data

    def delete(self, key):
        self.client.delete_object(Bucket=self.bucket, Key=self.checked(key))


def storage_for(settings: Settings, backend: str | None = None) -> Storage:
    if (backend or settings.storage_backend) == 's3':
        if not settings.s3_bucket:
            raise ValueError('S3 storage is not configured')
        return S3Storage(settings.s3_bucket, aws_client('s3', settings.region))
    return LocalStorage(settings.storage_root)
