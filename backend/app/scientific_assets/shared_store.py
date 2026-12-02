"""Shared open-source & AWS S3 object storage repository for generated 3D labs.

Allows uploaded diagram simulations (LabSpec + GLB/model URL + source diagram thumbnail)
to be persisted once into an S3 bucket (AWS S3 or S3-compatible MinIO/R2) with a local
disk mirror fallback, so any student uploading the same or conceptually matching diagram
receives the verified 3D simulation directly without burning Gemini API tokens.
"""
from __future__ import annotations

import base64
import hashlib
import importlib.util
import json
import logging
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from ..core.config import settings

log = logging.getLogger("paper2lab.shared_store")

_TOKEN_RE = re.compile(r"[a-z0-9]{3,}")
_STOP_WORDS = {"the", "and", "with", "for", "from", "into", "diagram", "model", "human", "action", "simple", "showing", "labeled"}


CURRENT_CAD_VERSION = 5


def _image_hashes(image_b64: str) -> tuple[str, str]:
    """Return (sha256_hex, 64-bit dhash hex) for exact + near-duplicate diagram matching."""
    raw = base64.b64decode(image_b64)
    sha = hashlib.sha256(raw).hexdigest()
    arr = np.frombuffer(raw, np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_GRAYSCALE)
    if img is None:
        return sha, ""
    small = cv2.resize(img, (9, 8), interpolation=cv2.INTER_AREA)
    diff = small[:, 1:] > small[:, :-1]
    bits = 0
    for bit in diff.flatten():
        bits = (bits << 1) | int(bool(bit))
    return sha, f"{bits:016x}"


def _dhash_distance(a: str, b: str) -> int:
    if not a or not b or len(a) != len(b):
        return 64
    return (int(a, 16) ^ int(b, 16)).bit_count()


LAB_ID_RE = re.compile(r"^s3-[0-9a-f]{12}$")
CONCEPT_OVERLAP = 0.8


def enabled() -> bool:
    """The shared cache can be switched off with SHARED_CACHE=0 (the test suite does)."""
    return os.getenv("SHARED_CACHE", "1") != "0"


def _make_thumbnail(image_b64_or_url: str | None) -> str | None:
    # A student's photo is not stored by default: only its hash is. Opt in with SHARED_STORE_THUMBNAILS=1.
    if not image_b64_or_url or os.getenv("SHARED_STORE_THUMBNAILS") != "1":
        return None
    try:
        raw_b64 = image_b64_or_url.split(",", 1)[1] if "," in image_b64_or_url else image_b64_or_url
        img = cv2.imdecode(np.frombuffer(base64.b64decode(raw_b64), np.uint8), cv2.IMREAD_COLOR)
        if img is None:
            return None
        scale = min(1.0, 360.0 / max(img.shape[:2]))
        if scale < 1.0:
            img = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        ok, enc = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 78])
        if not ok:
            return None
        return "data:image/jpeg;base64," + base64.b64encode(enc).decode()
    except Exception:
        return None


def _tokens(text: str) -> set[str]:
    return {t for t in _TOKEN_RE.findall(text.lower()) if t not in _STOP_WORDS}


def _concept_tokens(title: str, concept: str, parts: list[dict[str, Any]]) -> list[str]:
    part_names = " ".join(f"{p.get('id', '')} {p.get('name', '')}" for p in parts if isinstance(p, dict))
    return sorted(_tokens(f"{title} {concept} {part_names}"))


class SharedLabStore:
    def __init__(self, root: Path | None = None):
        self.root = root or settings.shared_repo_dir
        self.labs_dir = self.root / "labs"
        self.models_dir = self.root / "models"
        self.index_path = self.root / "index.json"
        self._s3_client = None

    def _get_s3(self):
        if not settings.aws_s3_bucket:
            return None
        if self._s3_client is not None:
            return self._s3_client
        if importlib.util.find_spec("boto3") is None:
            log.warning("AWS_S3_BUCKET is set but boto3 is not installed; using local S3 mirror directory.")
            return None
        import boto3  # type: ignore[import-not-found]

        kwargs: dict[str, Any] = {"region_name": settings.aws_region}
        if settings.aws_s3_endpoint:
            kwargs["endpoint_url"] = settings.aws_s3_endpoint
        self._s3_client = boto3.client("s3", **kwargs)
        return self._s3_client

    def status(self) -> dict[str, Any]:
        s3 = self._get_s3()
        backend = (
            "s3_compatible"
            if (s3 and settings.aws_s3_endpoint)
            else "aws_s3"
            if s3
            else "local_s3_mirror"
        )
        return {
            "configured": bool(s3),
            "bucket": settings.aws_s3_bucket or None,
            "endpoint": settings.aws_s3_endpoint or None,
            "backend": backend,
        }

    def _read_index(self) -> list[dict[str, Any]]:
        if self.index_path.is_file():
            try:
                data = json.loads(self.index_path.read_text(encoding="utf-8"))
                if isinstance(data, list):
                    return data
            except Exception:
                pass
        return []

    def _write_index(self, entries: list[dict[str, Any]]) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        self.index_path.write_text(json.dumps(entries, indent=2), encoding="utf-8")

    def list_entries(self, limit: int = 30) -> list[dict[str, Any]]:
        entries = self._read_index()
        s3 = self._get_s3()
        if s3 and not entries:
            try:
                obj = s3.get_object(Bucket=settings.aws_s3_bucket, Key=f"{settings.aws_s3_prefix}/index.json")
                remote = json.loads(obj["Body"].read().decode("utf-8"))
                if isinstance(remote, list):
                    self._write_index(remote)
                    entries = remote
            except Exception:
                pass
        return sorted(entries, key=lambda e: str(e.get("savedAt", "")), reverse=True)[:limit]

    def _load_full_record(self, lab_id: str) -> dict[str, Any] | None:
        if not LAB_ID_RE.fullmatch(lab_id or ""):
            return None
        local_file = self.labs_dir / f"{lab_id}.json"
        if local_file.is_file():
            try:
                return json.loads(local_file.read_text(encoding="utf-8"))
            except Exception:
                pass
        s3 = self._get_s3()
        if s3:
            try:
                obj = s3.get_object(Bucket=settings.aws_s3_bucket, Key=f"{settings.aws_s3_prefix}/labs/{lab_id}.json")
                record = json.loads(obj["Body"].read().decode("utf-8"))
                self.labs_dir.mkdir(parents=True, exist_ok=True)
                local_file.write_text(json.dumps(record), encoding="utf-8")
                return record
            except Exception:
                pass
        return None

    def publish(
        self,
        *,
        spec: dict[str, Any],
        values: dict[str, Any] | None = None,
        image_b64_or_url: str | None = None,
        note: str | None = None,
    ) -> dict[str, Any]:
        """Persist a verified generated simulation into S3 (when configured) and the local S3 mirror."""
        self.labs_dir.mkdir(parents=True, exist_ok=True)
        self.models_dir.mkdir(parents=True, exist_ok=True)

        title = str(spec.get("title") or "Untitled Experiment").strip()
        subject = str(spec.get("subject") or "physics").lower()
        concept = str(spec.get("concept") or "")
        parts = spec.get("parts") or []

        raw_b64 = ""
        if image_b64_or_url:
            raw_b64 = image_b64_or_url.split(",", 1)[1] if "," in image_b64_or_url else image_b64_or_url

        img_sha, dhash = _image_hashes(raw_b64) if raw_b64 else ("", "")
        key_seed = f"{img_sha}|{subject}|{title.lower()}|{spec.get('template', 'generic')}"
        lab_id = "s3-" + hashlib.sha256(key_seed.encode("utf-8")).hexdigest()[:12]
        saved_at = datetime.now(timezone.utc).isoformat()
        thumb = _make_thumbnail(image_b64_or_url)
        st = self.status()

        record = {
            "id": lab_id,
            "cadVersion": CURRENT_CAD_VERSION,
            "savedAt": saved_at,
            "title": title,
            "subject": subject,
            "concept": concept,
            "imageSha256": img_sha,
            "dhash": dhash,
            "keywords": _concept_tokens(title, concept, parts),
            "spec": spec,
            "values": values or {},
            "imageUrl": thumb,
            "note": note or "Loaded from shared S3 simulation cache (reused without re-running Gemini).",
            "storageBackend": st["backend"],
            "s3Uri": f"s3://{settings.aws_s3_bucket}/{settings.aws_s3_prefix}/labs/{lab_id}.json" if st["configured"] else None,
        }

        record_bytes = json.dumps(record, allow_nan=False).encode("utf-8")
        (self.labs_dir / f"{lab_id}.json").write_bytes(record_bytes)

        # Update catalog index (deduplicating by id or identical title+imageSha256)
        entries = [
            e
            for e in self._read_index()
            if e.get("id") != lab_id and not (img_sha and e.get("imageSha256") == img_sha)
        ]
        summary = {
            "id": lab_id,
            "cadVersion": CURRENT_CAD_VERSION,
            "savedAt": saved_at,
            "title": title,
            "subject": subject,
            "concept": concept,
            "imageSha256": img_sha,
            "dhash": dhash,
            "keywords": record["keywords"],
            "imageUrl": thumb,
            "storageBackend": st["backend"],
            "s3Uri": record["s3Uri"],
        }
        entries.insert(0, summary)
        entries = entries[:60]
        self._write_index(entries)

        s3 = self._get_s3()
        if s3:
            try:
                s3.put_object(
                    Bucket=settings.aws_s3_bucket,
                    Key=f"{settings.aws_s3_prefix}/labs/{lab_id}.json",
                    Body=record_bytes,
                    ContentType="application/json",
                )
                s3.put_object(
                    Bucket=settings.aws_s3_bucket,
                    Key=f"{settings.aws_s3_prefix}/index.json",
                    Body=json.dumps(entries).encode("utf-8"),
                    ContentType="application/json",
                )
            except Exception as exc:
                log.warning("AWS S3 upload skipped (%s), kept in local mirror", exc)

        return record

    def _to_analyze_response(self, record: dict[str, Any], reason: str) -> dict[str, Any]:
        spec = dict(record.get("spec") or {})
        spec.setdefault("template", "generic")
        backend_label = "AWS S3 Shared Bucket" if record.get("storageBackend") == "aws_s3" else "Shared Simulation Store"
        note = f"Reused saved simulation from {backend_label} ({reason}) — 0 Gemini tokens used."
        return {
            "mode": "generic" if spec.get("template") == "generic" else "template",
            "spec": spec,
            "validation": {"ok": True, "warnings": [], "repairs": [note]},
            "note": note,
            "meta": {
                "builder": "shared_s3_cache",
                "cacheHit": True,
                "sharedLabId": record.get("id"),
                "storageBackend": record.get("storageBackend", "local_s3_mirror"),
            },
        }

    def lookup_image(self, image_b64: str) -> dict[str, Any] | None:
        """Exact SHA-256 or near-duplicate dHash match against S3 / shared repository (0 Gemini tokens)."""
        try:
            sha, dhash = _image_hashes(image_b64)
        except Exception:
            return None
        for entry in self.list_entries(60):
            if int(entry.get("cadVersion", 1)) < CURRENT_CAD_VERSION:
                continue
            if sha and entry.get("imageSha256") == sha:
                rec = self._load_full_record(str(entry["id"]))
                if rec:
                    return self._to_analyze_response(rec, "exact diagram match")
            if dhash and _dhash_distance(dhash, str(entry.get("dhash", ""))) <= 5:
                rec = self._load_full_record(str(entry["id"]))
                if rec:
                    return self._to_analyze_response(rec, "visual diagram match")
        return None

    def lookup_concept(self, vision_raw: dict[str, Any]) -> dict[str, Any] | None:
        """Reuse an existing S3-backed simulation when another user uploads a diagram of the same concept."""
        title = str(vision_raw.get("title") or "").strip().lower()
        subject = str(vision_raw.get("subject") or "").lower()
        q_tokens = set(_concept_tokens(title, str(vision_raw.get("concept") or ""), vision_raw.get("parts") or []))
        if not title and len(q_tokens) < 2:
            return None
        for entry in self.list_entries(60):
            if int(entry.get("cadVersion", 1)) < CURRENT_CAD_VERSION:
                continue
            if subject and str(entry.get("subject", "")).lower() != subject:
                continue
            etitle = str(entry.get("title") or "").strip().lower()
            etoks = set(entry.get("keywords") or [])
            if title and etitle == title:
                rec = self._load_full_record(str(entry["id"]))
                if rec:
                    return self._to_analyze_response(rec, f"concept match '{entry.get('title')}'")
            if len(q_tokens) >= 4 and len(etoks) >= 4:
                overlap = len(q_tokens & etoks) / max(len(q_tokens | etoks), 1)
                if overlap >= CONCEPT_OVERLAP:
                    rec = self._load_full_record(str(entry["id"]))
                    if rec:
                        return self._to_analyze_response(rec, f"shared concept '{entry.get('title')}'")
        return None


_shared_store: SharedLabStore | None = None


def get_shared_store() -> SharedLabStore:
    global _shared_store
    if _shared_store is None:
        _shared_store = SharedLabStore()
    return _shared_store
