#!/usr/bin/env python3
"""Check that the shared-lab store really works against your S3 (AWS, MinIO or R2).

    python3 scripts/check_s3.py            reads AWS_* settings from .env / the environment

It reports what is configured, writes one small test object where shared labs live, reads it back, lists it, and deletes it.
Nothing here prints your keys. Exit code 0 means shared labs will sync.
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
env = ROOT / ".env"
if env.exists():
    for line in env.read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, _, v = line.partition("=")
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))

bucket = os.getenv("AWS_S3_BUCKET", "")
prefix = os.getenv("AWS_S3_PREFIX", "paper2lab/shared-labs")
endpoint = os.getenv("AWS_S3_ENDPOINT_URL", "")
region = os.getenv("AWS_REGION") or os.getenv("AWS_DEFAULT_REGION", "us-east-1")

print(f"bucket    : {bucket or '(not set: the app will use its local folder .cache/shared_s3_repo)'}")
print(f"endpoint  : {endpoint or 'AWS S3'}")
print(f"region    : {region}")
print(f"prefix    : {prefix}")
print(f"key id set: {bool(os.getenv('AWS_ACCESS_KEY_ID'))}   secret set: {bool(os.getenv('AWS_SECRET_ACCESS_KEY'))}")
if not bucket:
    sys.exit("Set AWS_S3_BUCKET to test S3.")

try:
    import boto3
    from botocore.config import Config
except ImportError:
    sys.exit("boto3 is not installed:  pip install boto3  (it is in backend/requirements.txt)")

client = boto3.client("s3", region_name=region, **({"endpoint_url": endpoint} if endpoint else {}), config=Config(connect_timeout=5, read_timeout=10, retries={"max_attempts": 1}))
key = f"{prefix}/_check/{int(time.time())}.json"
try:
    client.head_bucket(Bucket=bucket)
    print("head_bucket: ok")
    client.put_object(Bucket=bucket, Key=key, Body=b'{"check": true}', ContentType="application/json")
    print("put_object : ok")
    body = client.get_object(Bucket=bucket, Key=key)["Body"].read()
    assert body == b'{"check": true}', "read back a different body"
    print("get_object : ok")
    listed = client.list_objects_v2(Bucket=bucket, Prefix=f"{prefix}/_check/").get("KeyCount", 0)
    print(f"list       : ok ({listed} check object)")
    client.delete_object(Bucket=bucket, Key=key)
    print("delete     : ok")
except Exception as exc:  # noqa: BLE001 - show the reason, never the keys
    sys.exit(f"S3 check failed: {type(exc).__name__}: {str(exc)[:200]}")
print("S3 is ready for shared labs.")
