"""Biological & Organic 3D Model Generator Agent (TRELLIS HF + Blender 5.3 Cutaway)."""
from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
import os
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from ..core.config import settings
from ..core.gemini import GeminiClient
from .reconstruction import ReconstructionError, prepare_image

log = logging.getLogger("paper2lab.organic")

DEFAULT_ORGANIC_PARAMS = [
    {"id": "spin", "label": "Turntable", "min": 0, "max": 1, "step": 1, "value": 0, "kind": "toggle"},
    {"id": "explode", "label": "Explode parts", "min": 0, "max": 1, "step": 0.01, "value": 0.15},
]


class OrganicGeometryPart(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(min_length=1, max_length=48)
    name: str = Field(min_length=1, max_length=70)
    short: str = Field(default="", max_length=120)
    narration: str = Field(default="", max_length=500)
    shape: Literal["ellipsoid", "sphere", "lens", "disc", "ring", "cone", "tube", "nerve", "vessel"] = "ellipsoid"
    position: tuple[float, float, float] = (0.0, 0.0, 0.0)
    size: tuple[float, float, float] = (1.0, 1.0, 1.0)
    rotation: tuple[float, float, float] = (0.0, 0.0, 0.0)
    color: str = Field(default="#e58c8a", pattern=r"^#[a-fA-F0-9]{6}$")
    opacity: float = Field(default=1.0, ge=0.1, le=1.0)
    cutaway: bool = False
    hollow: bool = False
    wall_thickness: float = 0.04
    curve_points: list[tuple[float, float, float]] = Field(default_factory=list)
    radius: float = 0.06
    bbox: list[float] = Field(default_factory=lambda: [0.25, 0.25, 0.5, 0.5])


class OrganicAnatomyPlan(BaseModel):
    model_config = ConfigDict(extra="ignore")
    title: str = Field(min_length=1, max_length=90)
    concept: str = Field(default="3D anatomical cutaway", max_length=160)
    summary: str = Field(default="", max_length=320)
    intro: str = Field(default="", max_length=500)
    equations: list[str] = Field(default_factory=list, max_length=3)
    parts: list[OrganicGeometryPart] = Field(min_length=1, max_length=24)


def _organic_response_schema() -> dict[str, Any]:
    """Flatten $defs/prefixItems so Google's structured-output decoder accepts OrganicAnatomyPlan."""
    raw = OrganicAnatomyPlan.model_json_schema()
    defs = raw.get("$defs", {})

    def simplify(v: Any) -> Any:
        if isinstance(v, list):
            return [simplify(i) for i in v]
        if not isinstance(v, dict):
            return v
        if "$ref" in v:
            return simplify(defs[v["$ref"].split("/")[-1]])
        if "prefixItems" in v:
            return {"type": "array", "items": {"type": "number"}}
        allowed = {"type", "properties", "items", "required", "enum", "additionalProperties"}
        return {
            k: ({pk: simplify(pv) for pk, pv in val.items()} if k == "properties" else simplify(val))
            for k, val in v.items()
            if k in allowed
        }

    return simplify(raw)


def _find_glb_in_result(result: Any) -> Path | None:
    """Recursively scan Gradio return payload for a generated .glb file path."""
    if isinstance(result, (str, Path)):
        p = Path(str(result))
        if p.suffix.lower() == ".glb" and p.exists():
            return p
        return None
    if isinstance(result, dict):
        for k in ("path", "name", "url", "value"):
            if k in result:
                found = _find_glb_in_result(result[k])
                if found:
                    return found
        for v in result.values():
            found = _find_glb_in_result(v)
            if found:
                return found
    if isinstance(result, (list, tuple)):
        for item in result:
            found = _find_glb_in_result(item)
            if found:
                return found
    return None


def _predict_space_glb(space_id: str, img_path: Path) -> bytes:
    """Connect to one Gradio TRELLIS Space and run its exact API schema."""
    from gradio_client import Client, handle_file

    client_kwargs: dict[str, Any] = {}
    if settings.hf_token:
        client_kwargs["token"] = settings.hf_token
    try:
        client = Client(space_id, **client_kwargs)
    except TypeError:
        client = Client(space_id, hf_token=settings.hf_token or None)

    api = client.view_api(return_format="dict")
    endpoints: dict[str, Any] = api.get("named_endpoints", {}) if isinstance(api, dict) else {}

    if "/start_session" in endpoints:
        try:
            client.predict(api_name="/start_session")
        except Exception:
            pass

    img_input = handle_file(str(img_path))

    # Optional background removal preprocessing step on TRELLIS spaces
    proc_img = img_input
    if "/preprocess_image" in endpoints:
        try:
            res_prep = client.predict(img_input, api_name="/preprocess_image")
            prep_path = res_prep.get("path") if isinstance(res_prep, dict) else res_prep
            if isinstance(prep_path, str) and Path(prep_path).exists():
                proc_img = handle_file(prep_path)
        except Exception as exc:
            log.info("TRELLIS (%s) /preprocess_image skipped: %s", space_id, exc)

    # Space Type 1: trellis-community/TRELLIS single-shot /generate_and_extract_glb
    if "/generate_and_extract_glb" in endpoints:
        ep_params = {p.get("parameter_name") for p in endpoints["/generate_and_extract_glb"].get("parameters", [])}
        if "multiimages" in ep_params:
            res = client.predict(
                image=proc_img,
                multiimages=[],
                seed=0,
                ss_guidance_strength=7.5,
                ss_sampling_steps=12,
                slat_guidance_strength=3.0,
                slat_sampling_steps=12,
                multiimage_algo="stochastic",
                mesh_simplify=0.95,
                texture_size=1024,
                api_name="/generate_and_extract_glb",
            )
        else:
            res = client.predict(proc_img, api_name="/generate_and_extract_glb")
        glb_path = _find_glb_in_result(res)
        if glb_path:
            return glb_path.read_bytes()

    # Space Type 2: microsoft/TRELLIS.2 multi-step pipeline (/image_to_3d -> /extract_glb)
    if "/image_to_3d" in endpoints:
        ep_params = {p.get("parameter_name") for p in endpoints["/image_to_3d"].get("parameters", [])}
        if "resolution" in ep_params:
            client.predict(image=proc_img, seed=0, resolution="1024", api_name="/image_to_3d")
        elif len(ep_params) >= 6:
            client.predict(proc_img, 1, 7.5, 12, 3.0, 12, api_name="/image_to_3d")
        else:
            client.predict(proc_img, api_name="/image_to_3d")

    if "/extract_glb" in endpoints:
        ep_params = {p.get("parameter_name") for p in endpoints["/extract_glb"].get("parameters", [])}
        if "decimation_target" in ep_params:
            res_glb = client.predict(decimation_target=120000, texture_size=1024, api_name="/extract_glb")
        elif len(ep_params) >= 2:
            res_glb = client.predict(0.95, 1024, api_name="/extract_glb")
        else:
            res_glb = client.predict(api_name="/extract_glb")
        glb_path = _find_glb_in_result(res_glb)
        if glb_path:
            return glb_path.read_bytes()

    raise ReconstructionError(f"Space {space_id} completed without returning a GLB mesh.")


def _run_trellis_sync(image_b64: str) -> bytes:
    """Call live HuggingFace TRELLIS 2.0 Space (with TRELLIS 1.0 fallback) and return raw GLB bytes."""
    if not settings.hf_token:
        log.warning("HF_TOKEN is empty; calling TRELLIS Space without user token (may hit public quota).")

    spaces: list[str] = []
    for s in (settings.trellis_space, "microsoft/TRELLIS.2", "trellis-community/TRELLIS"):
        if s and s not in spaces:
            spaces.append(s)

    with tempfile.TemporaryDirectory(prefix="p2l-trellis-", ignore_cleanup_errors=True) as tmp:
        img_path = Path(tmp) / "diagram.jpg"
        img_path.write_bytes(base64.b64decode(image_b64))
        last_err: Exception | None = None
        for space_id in spaces:
            try:
                log.info("Trying HuggingFace TRELLIS Space: %s", space_id)
                return _predict_space_glb(space_id, img_path)
            except Exception as exc:
                last_err = exc
                log.warning("TRELLIS Space %s unavailable (%s); trying next fallback", space_id, exc)
        raise ReconstructionError(f"HuggingFace TRELLIS could not generate a 3D model right now ({last_err}). Try Blender Organic instead.")


def _run_blender_script_sync(script: Path, cmd_args: list[str], out_glb: Path, timeout: int = 90) -> Path:
    exe = settings.blender_executable
    if not exe.exists():
        raise ReconstructionError(f"Blender executable not found at {exe}")
    if not script.exists():
        raise ReconstructionError(f"Blender script not found at {script}")

    out_glb.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(exe),
        "--background",
        "--factory-startup",
        "--disable-autoexec",
        "--python-exit-code",
        "1",
        "--python",
        str(script.resolve()),
        "--",
        *cmd_args,
    ]
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, creationflags=flags)
    if proc.returncode != 0 or not out_glb.is_file():
        err = (proc.stderr or proc.stdout or "").strip()[-400:]
        raise ReconstructionError(f"Blender 5.3 generation failed (exit {proc.returncode}): {err}")
    return out_glb


def _enrich_part_spatial_hints(parts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Attach 3D anatomical depth & layer hints so Blender segmentation cleanly separates front/inner/posterior regions."""
    enriched: list[dict[str, Any]] = []
    for p in parts:
        item = dict(p)
        txt = f"{item.get('id', '')} {item.get('name', '')}".lower()
        if "depth_hint" not in item:
            if any(w in txt for w in ("cornea", "pupil", "iris", "anterior", "beak", "snout")):
                item["depth_hint"] = 0.88
            elif any(w in txt for w in ("lens", "nucleus", "mitochond", "atrium", "ventricle", "retina", "choroid", "medulla", "bronch")):
                item["depth_hint"] = 0.62
            elif any(w in txt for w in ("optic", "nerve", "stem", "spinal", "aorta", "vena", "ureter", "root", "tail")):
                item["depth_hint"] = 0.25
            else:
                item["depth_hint"] = 0.5
        enriched.append(item)
    return enriched


class OrganicGeneratorAgent:
    """Generates biology/anatomy 3D models via TRELLIS 2.0 (HF + Blender seg) or Blender Organic Cutaway."""

    def __init__(self, gemini: GeminiClient):
        self.gemini = gemini

    async def _ensure_parts(self, image_b64: str, current_spec: dict[str, Any] | None) -> dict[str, Any]:
        spec = dict(current_spec or {})
        subj = str(spec.get("subject", "")).lower()
        if subj and subj != "biology":
            raise ReconstructionError(
                "TRELLIS and Blender Organic builders are only for biological/anatomical diagrams; physics & chemistry use Manifold3D."
            )
        if spec.get("parts") and len(spec["parts"]) >= 2:
            return spec

        prompt = (
            "Identify the biological organism, organ, or cell structure in this diagram. "
            "Return JSON with: title, subject='biology', concept, summary, intro, "
            "parts: [{id, name, short, narration, bbox: [x,y,width,height] fractions 0..1 on image, color: '#RRGGBB'}]."
        )
        raw, _ = await self.gemini.json(
            "vision",
            {"v": 1, "task": "organic_parts", "image": hashlib.sha256(image_b64.encode()).hexdigest()[:16]},
            [{"text": prompt}, {"inline_data": {"mime_type": "image/jpeg", "data": image_b64}}],
        )
        if str(raw.get("subject", "biology")).lower() != "biology":
            raise ReconstructionError(
                "TRELLIS and Blender Organic builders are only for biological diagrams; physics & chemistry use Manifold3D."
            )
        return raw

    async def generate(
        self,
        image_b64: str,
        method: Literal["trellis", "blender_organic"],
        current_spec: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        prepared = await asyncio.to_thread(prepare_image, image_b64)
        base_spec = await self._ensure_parts(prepared, current_spec)
        stem_hash = hashlib.sha256(prepared.encode("utf-8")).hexdigest()[:8]

        if method == "trellis":
            raw_glb = await asyncio.to_thread(_run_trellis_sync, prepared)
            stem = f"trellis_{stem_hash}"
            out_glb = settings.blender_output_dir / f"{stem}.glb"
            out_blend = settings.blender_output_dir / f"{stem}.blend"
            parts = _enrich_part_spatial_hints(base_spec.get("parts", []))

            with tempfile.TemporaryDirectory(prefix="p2l-seg-", ignore_cleanup_errors=True) as tmp:
                tmp_path = Path(tmp)
                in_glb = tmp_path / "trellis_raw.glb"
                meta_json = tmp_path / "parts_meta.json"
                in_glb.write_bytes(raw_glb)
                meta_json.write_text(json.dumps({"parts": parts}, allow_nan=False), encoding="utf-8")
                await asyncio.to_thread(
                    _run_blender_script_sync,
                    settings.blender_segment_script,
                    ["--input", str(in_glb), "--meta", str(meta_json), "--output", str(out_glb), "--blend", str(out_blend)],
                    out_glb,
                )

            out_spec = {
                "template": "generic",
                "subject": "biology",
                "title": base_spec.get("title") or "Biological 3D Model (TRELLIS 2.0)",
                "concept": base_spec.get("concept") or "TRELLIS 2.0 3D mesh segmented in Blender 5.3",
                "summary": base_spec.get("summary") or "Textured 3D biological model generated via Microsoft TRELLIS 2.0 and segmented into labelled anatomical parts in Blender 5.3.",
                "intro": base_spec.get("intro") or "Explore the TRELLIS 2.0 3D structure and click any segmented region to inspect it.",
                "parts": parts,
                "params": base_spec.get("params") or DEFAULT_ORGANIC_PARAMS,
                "equations": base_spec.get("equations") or [],
                "readouts": base_spec.get("readouts") or [],
                "modelUrl": f"/models/{stem}.glb",
                "source": "ai",
            }
            return {
                "mode": "generic",
                "spec": out_spec,
                "note": "Generated with Microsoft TRELLIS 2.0 and segmented into labelled anatomical regions in Blender 5.3.",
                "meta": {"builder": "trellis2+blender", "blenderBlend": f"/models/{stem}.blend"},
            }

        # method == "blender_organic"
        plan_prompt = (
            "Create a high-detail Blender 5.3 organic cutaway 3D anatomy JSON plan matching this biological diagram. "
            f"Known parts: {json.dumps(base_spec.get('parts', []))[:3500]}. "
            "Use glTF Y-up coordinates inside [-1.8, 1.8]. Set shape from [ellipsoid, sphere, lens, disc, ring, cone, tube, nerve, vessel]. "
            "For hollow organs (eye sclera/choroid/retina, heart chambers, kidney cortex, lungs, cell membrane), set cutaway=true on outer layers so internal structures remain clearly visible; use translucent glass opacity (0.35-0.45) for cornea/lens/aqueous humor and smooth NURBS curve_points for optic nerve, trachea, bronchi, aorta, vena cava, or ureters. "
            "Return JSON matching OrganicAnatomyPlan."
        )
        raw_plan, meta = await self.gemini.json(
            "reconstruct",
            {"v": 1, "task": "blender_organic", "image": stem_hash},
            [{"text": plan_prompt}, {"inline_data": {"mime_type": "image/jpeg", "data": prepared}}],
            schema=_organic_response_schema(),
        )
        plan = OrganicAnatomyPlan.model_validate(raw_plan)
        stem = f"organic_{stem_hash}"
        out_glb = settings.blender_output_dir / f"{stem}.glb"
        out_blend = settings.blender_output_dir / f"{stem}.blend"

        with tempfile.TemporaryDirectory(prefix="p2l-org-", ignore_cleanup_errors=True) as tmp:
            plan_json = Path(tmp) / "organic_plan.json"
            plan_json.write_text(json.dumps(plan.model_dump(), allow_nan=False), encoding="utf-8")
            await asyncio.to_thread(
                _run_blender_script_sync,
                settings.blender_organic_script,
                ["--plan", str(plan_json), "--output", str(out_glb), "--blend", str(out_blend)],
                out_glb,
            )

        out_parts = [
            {
                "id": p.id,
                "name": p.name,
                "short": p.short or p.name,
                "narration": p.narration or p.name,
                "bbox": p.bbox,
                "color": p.color,
                "kind": "glass" if p.opacity < 0.72 else "solid",
                "opacity": p.opacity,
            }
            for p in plan.parts
        ]
        out_spec = {
            "template": "generic",
            "subject": "biology",
            "title": plan.title,
            "concept": plan.concept,
            "summary": plan.summary or base_spec.get("summary") or plan.concept,
            "intro": plan.intro or base_spec.get("intro") or "Inspect the cutaway anatomical layers built with Blender 5.3.",
            "parts": out_parts,
            "params": base_spec.get("params") or DEFAULT_ORGANIC_PARAMS,
            "equations": plan.equations or base_spec.get("equations") or [],
            "readouts": base_spec.get("readouts") or [],
            "modelUrl": f"/models/{stem}.glb",
            "source": "ai",
        }
        return {
            "mode": "generic",
            "spec": out_spec,
            "note": "Generated using Blender 5.3 Organic Cutaway Builder (Subsurf, Solidify & Bezier anatomical meshes).",
            "meta": {**meta, "builder": "blender_organic", "blenderBlend": f"/models/{stem}.blend"},
        }
