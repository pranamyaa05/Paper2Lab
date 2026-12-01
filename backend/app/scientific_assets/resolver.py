"""Upload-time resolver: matches uploaded diagrams to verified NIH 3D, Curated Open Anatomy, or PubChem assets before CAD synthesis."""
from __future__ import annotations

import json
import logging
import math
import re
from typing import Any

from .anatomy import ORGANS, SYSTEM_ORGANS, canonical, compatible, context, recognized_context, term, words
from .contracts import BiologicalContext, ScientificAsset
from .nih_provider import NIHScientificAssetProvider
from .pubchem import PubChemProvider, render_nodes
from .providers import DiscoveryRequired
from .registry import ROOT
from .store import ScientificAssetStore

log = logging.getLogger("paper2lab.scientific_assets.resolver")

# Only true curated / non-simplified local models (or cells without NIH organ substitutes) skip NIH search first;
# organs with NIH-approved high-detail assets (brain, heart, kidney, lung) prefer real NIH GLBs over simplified fallbacks.
CATALOG_NON_SIMPLIFIED_TOPICS: list[tuple[tuple[str, ...], str]] = [
    (("plant cell", "chloroplast", "cell wall", "central vacuole"), "plant_cell_v1"),
    (("animal cell", "mitochondria", "golgi", "lysosome"), "animal_cell_v1"),
    (("heart", "cardiac", "atrium", "ventricle", "aortic valve", "mitral valve"), "nih-hra-heart-male-v2"),
]

SIMPLIFIED_FALLBACK_TOPICS: list[tuple[tuple[str, ...], str]] = [
    (("brain", "cerebrum", "cerebellum", "brainstem", "frontal lobe", "parietal lobe", "occipital lobe", "temporal lobe"), "educational-brain-v1"),
    (("lung", "lungs", "bronchus", "bronchi", "trachea", "pulmonary", "respiratory"), "educational-lung-v1"),
    (("kidney", "renal", "ureter", "nephron"), "educational-kidney-v1"),
]

MOLECULE_ALIASES = {
    "water molecule": "water",
    "h2o": "water",
    "water": "water",
    "carbon dioxide": "carbon dioxide",
    "co2": "carbon dioxide",
    "methane": "methane",
    "ch4": "methane",
    "ammonia": "ammonia",
    "nh3": "ammonia",
    "ethanol": "ethanol",
    "benzene": "benzene",
    "caffeine": "caffeine",
    "aspirin": "aspirin",
    "glucose": "glucose",
}


def _bond_transform(a: list[float], b: list[float]) -> tuple[list[float], list[float], float]:
    dx, dy, dz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
    length = max(0.05, math.sqrt(dx * dx + dy * dy + dz * dz))
    mid = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2, (a[2] + b[2]) / 2]
    # Rotate +Y cylinder to (dx, dy, dz) via Euler XYZ approximation using Spherical angles
    ny = max(-1.0, min(1.0, dy / length))
    rx = math.acos(ny)
    rz = math.atan2(-dx, math.sqrt(dx * dx + dz * dz)) if abs(dx) + abs(dz) > 1e-6 else 0.0
    ry = math.atan2(dx, dz) if abs(dx) + abs(dz) > 1e-6 else 0.0
    # Compute quaternion from (0,1,0) -> (dx,dy,dz)/length then Euler XYZ cleanly
    ux, uy, uz = dx / length, dy / length, dz / length
    if uy > 0.9999:
        return mid, [0.0, 0.0, 0.0], length
    if uy < -0.9999:
        return mid, [math.pi, 0.0, 0.0], length
    # Axis = (0,1,0) x u = (uz, 0, -ux), angle = acos(uy)
    ax, az = uz, -ux
    alen = math.hypot(ax, az) or 1.0
    ax, az = ax / alen, az / alen
    half = math.acos(max(-1.0, min(1.0, uy))) / 2.0
    s, w = math.sin(half), math.cos(half)
    qx, qy, qz = ax * s, 0.0, az * s
    # Quaternion -> intrinsic XYZ Euler
    sinr = 2 * (w * qx + qy * qz)
    cosr = 1 - 2 * (qx * qx + qy * qy)
    ex = math.atan2(sinr, cosr)
    sinp = max(-1.0, min(1.0, 2 * (w * qy - qz * qx)))
    ey = math.asin(sinp)
    siny = 2 * (w * qz + qx * qy)
    cosy = 1 - 2 * (qy * qy + qz * qz)
    ez = math.atan2(siny, cosy)
    return mid, [round(ex, 4), round(ey, 4), round(ez, 4)], length


def _nodes_to_primitives(nodes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    scene: list[dict[str, Any]] = []
    for n in nodes:
        if len(scene) >= 80:
            break
        if n.get("kind") == "sphere" and n.get("position"):
            d = round(float(n.get("radius", 0.28)) * 2, 4)
            scene.append({
                "id": n["id"],
                "part": n["id"],
                "shape": "sphere",
                "position": [round(float(v), 4) for v in n["position"]],
                "size": [d, d, d],
                "rotation": [0, 0, 0],
                "color": n.get("color", "#60a5fa"),
                "opacity": 1.0,
            })
        elif n.get("kind") == "cylinder" and n.get("a") and n.get("b"):
            pos, rot, length = _bond_transform(n["a"], n["b"])
            d = round(float(n.get("radius", 0.055)) * 2, 4)
            scene.append({
                "id": n["id"],
                "part": str(n["id"]).split("_")[0],
                "shape": "cylinder",
                "position": [round(float(v), 4) for v in pos],
                "size": [d, round(length, 4), d],
                "rotation": rot,
                "color": n.get("color", "#b2babc"),
                "opacity": 0.95,
            })
    return scene


def _extract_bbox(raw_bbox: Any) -> list[float] | None:
    if isinstance(raw_bbox, list) and len(raw_bbox) == 4:
        return [float(x) for x in raw_bbox]
    if isinstance(raw_bbox, dict) and {"x", "y", "width", "height"} <= raw_bbox.keys():
        return [float(raw_bbox["x"]), float(raw_bbox["y"]), float(raw_bbox["width"]), float(raw_bbox["height"])]
    return None


def _match_bbox(part_label: str, part_id: str, vision_parts: list[dict[str, Any]]) -> list[float] | None:
    target = canonical(part_label) or canonical(part_id)
    if not target:
        return None
    for vp in vision_parts:
        bbox = _extract_bbox(vp.get("bbox"))
        if bbox is None:
            continue
        cand = canonical(f"{vp.get('name', '')} {vp.get('id', '')}")
        if not cand:
            continue
        if cand == target or target in cand or cand in target:
            return bbox
        # Map cerebral lobes to cerebrum halves when an atlas groups hemispheres
        if "cerebral hemisphere" in target and any(lobe in cand for lobe in ("cerebrum", "frontal", "parietal", "temporal", "occipital")):
            return bbox
    return None


def _build_asset_lab_response(
    asset: ScientificAsset,
    vision_raw: dict[str, Any],
    origin_note: str,
) -> dict[str, Any]:
    vision_parts = vision_raw.get("parts") or []
    parts_out: list[dict[str, Any]] = []

    if asset.educational_groups:
        for group in asset.educational_groups[:20]:
            bbox = _match_bbox(group.label, group.id, vision_parts)
            entry: dict[str, Any] = {
                "id": group.id,
                "name": group.label,
                "short": group.label[:40],
                "narration": group.explanation or f"Verified anatomical region: {group.label}.",
                "kind": "solid",
                "members": list(group.members),
            }
            if bbox is not None:
                entry["bbox"] = bbox
            parts_out.append(entry)
    elif len(asset.components) <= 6 and vision_parts:
        primary_meshes = [c.mesh_id for c in asset.components if c.mesh_id and c.mesh_id != "ScientificModelRoot"]
        seen_vp: set[str] = set()
        for idx, vp in enumerate(vision_parts[:16]):
            vname = str(vp.get("name") or "").strip()
            raw_id = str(vp.get("id") or f"part_{idx}").strip()
            if not vname or raw_id in seen_vp:
                continue
            seen_vp.add(raw_id)
            entry = {
                "id": raw_id,
                "name": vname,
                "short": str(vp.get("short") or vname)[:40],
                "narration": str(vp.get("narration") or f"Verified NIH anatomical structure: {vname}."),
                "kind": "solid",
                "members": primary_meshes,
            }
            bbox_coords = _extract_bbox(vp.get("bbox"))
            if bbox_coords is not None:
                entry["bbox"] = bbox_coords
            parts_out.append(entry)
    else:
        for comp in asset.components[:24]:
            bbox = _match_bbox(comp.label, comp.id, vision_parts)
            entry = {
                "id": comp.mesh_id or comp.id,
                "name": comp.label,
                "short": comp.label[:40],
                "narration": comp.explanation or f"Verified anatomical component: {comp.label}.",
                "kind": "solid",
            }
            if bbox is not None:
                entry["bbox"] = bbox
            parts_out.append(entry)

    # Map any remaining diagram lobes/structures onto existing part groups without creating duplicates.
    seen_ids = {p["id"] for p in parts_out}
    for vp in vision_parts:
        vname = str(vp.get("name") or "").strip()
        if not vname:
            continue
        cname = vname.lower()
        target_mesh = None
        for key_words, pref in (
            (("frontal",), "edu_frontal"),
            (("parietal",), "edu_parietal"),
            (("temporal",), "edu_temporal"),
            (("occipital",), "edu_occipital"),
            (("cerebrum", "cortex"), "edu_cerebrum"),
            (("cerebellum",), "edu_cerebellum"),
            (("brainstem", "pons", "medulla"), "edu_brainstem"),
        ):
            if any(k in cname for k in key_words) and pref in seen_ids:
                target_mesh = pref
                break
        if target_mesh is None and any(k in cname for k in ("frontal", "parietal", "temporal", "occipital", "cerebrum", "cortex")):
            target_mesh = next((p["id"] for p in parts_out if "cerebrum" in p["id"].lower()), None)
        if target_mesh and target_mesh in seen_ids:
            parent = next(p for p in parts_out if p["id"] == target_mesh)
            if vname.lower() not in parent["name"].lower() and vname.lower() not in parent["narration"].lower():
                parent["narration"] = f"{parent['narration']} Includes the {vname}."
            if "bbox" not in parent:
                bbox_coords = _extract_bbox(vp.get("bbox"))
                if bbox_coords is not None:
                    parent["bbox"] = bbox_coords

    scene: list[dict[str, Any]] | None = None
    model_url: str | None = asset.asset_url
    if asset.format == "molecular_json" and asset.molecular_data:
        scene = _nodes_to_primitives(render_nodes(asset))
        model_url = None

    equations = [str(e) for e in (vision_raw.get("equations") or [])[:3]]
    if asset.molecular_data:
        if asset.molecular_data.get("formula"):
            equations = [f"Formula: {asset.molecular_data['formula']}", *equations][:3]

    spec: dict[str, Any] = {
        "template": "generic",
        "subject": asset.subject,
        "title": str(vision_raw.get("title") or asset.title),
        "concept": str(vision_raw.get("concept") or f"{asset.source} · Verified Open 3D Reference"),
        "summary": str(vision_raw.get("summary") or f"Verified 3D structure from {asset.source}. Select parts to inspect them."),
        "intro": str(vision_raw.get("intro") or f"Here is the verified 3D model for {asset.title}, sourced from {asset.source}."),
        "params": [],
        "parts": parts_out or [{"id": "whole_organ", "name": asset.title, "short": asset.source, "narration": asset.source}],
        "equations": equations,
        "confidence": vision_raw.get("confidence", 0.9),
        "attribution": asset.license.attribution,
        "sourceUrl": asset.source_url,
        "licenseName": asset.license.identifier,
    }
    if model_url:
        spec["modelUrl"] = model_url
    if scene:
        spec["scene"] = scene

    return {
        "mode": "generic",
        "spec": spec,
        "validation": {
            "ok": True,
            "errors": [],
            "warnings": asset.assumptions[:3],
            "repairs": [origin_note],
        },
        "note": origin_note,
        "meta": {"builder": "scientific_assets", "assetId": asset.id, "source": asset.source},
    }


def _select_preferred_nih_file(files: list[dict[str, Any]]) -> dict[str, Any] | None:
    eligible = [
        f
        for f in files
        if 0 < f.get("size", 0) <= 32 * 1024 * 1024
        and not any(bad in str(f.get("name", "")).lower() for bad in ("stand", "base", "mount", "pedestal"))
    ]
    if not eligible:
        eligible = [f for f in files if 0 < f.get("size", 0) <= 32 * 1024 * 1024]
    if not eligible:
        return None
    eligible.sort(
        key=lambda f: (
            "viewer" not in str(f.get("name", "")).lower(),
            "nih3d" not in str(f.get("name", "")).lower(),
            f.get("size", 0),
        )
    )
    return eligible[0]


def _preferred_nih_order(
    matched_system: str,
    matched_organ: str,
    corpus_words: str,
) -> tuple[str, list[str]]:
    """Determine target organ/system key and ordered NIH entry IDs respecting system vs single-organ scope."""
    # Respiratory: full airway/lungs diagram prefers 13408 (trachea + bronchi + lungs) & 21148 over 20974 (no trachea)
    if matched_system == "respiratory_system" or matched_organ == "lung":
        is_parenchyma_only = any(
            k in corpus_words for k in ("single lung", "left lung only", "right lung only", "pulmonary lobe only")
        ) and not any(k in corpus_words for k in ("trachea", "bronchi", "bronchus", "respiratory"))
        return (
            "lung" if is_parenchyma_only else "respiratory_system",
            ["20974", "13408"] if is_parenchyma_only else ["13408", "21148", "20974"],
        )

    # Kidney / Excretory: bilateral kidneys + ureters/vessels prefer 23373; single split kidney cross-section prefers 21002
    if matched_system == "excretory_system" or matched_organ == "kidney":
        is_single_coronal = any(
            k in corpus_words for k in ("renal pyramid", "renal cortex", "renal medulla", "renal papilla", "nephron", "single kidney")
        ) and not any(
            k in corpus_words for k in ("both kidneys", "excretory", "urinary", "ureter", "ureters", "aorta", "vena cava")
        )
        return (
            "kidney" if is_single_coronal else "excretory_system",
            ["21002", "23373"] if is_single_coronal else ["23373", "21002"],
        )

    # Circulatory system (heart + lungs + great vessels) vs isolated heart
    if matched_system == "circulatory_system":
        return ("circulatory_system", ["23212"])

    if matched_organ == "brain":
        return ("brain", ["20960"])

    return (matched_organ, [])


def resolve_upload_to_repository(vision_raw: dict[str, Any], store: ScientificAssetStore) -> dict[str, Any] | None:
    """Match an uploaded diagram against curated Open Anatomy, NIH 3D, or PubChem assets."""
    title = str(vision_raw.get("title") or "")
    subject = str(vision_raw.get("subject") or "").lower()
    concept = str(vision_raw.get("concept") or "")
    part_names_text = " ".join(
        f"{p.get('id', '')} {p.get('name', '')}"
        for p in (vision_raw.get("parts") or [])
        if isinstance(p, dict)
    )
    title_concept_words = words(f"{title} {concept}")
    corpus_words = words(f"{title} {concept} {part_names_text}")

    # 1. Check PubChem molecular conformers only for actual molecular diagrams (never multi-part lab apparatus).
    apparatus_hints = ("apparatus", "beaker", "flask", "tube", "burner", "trough", "electrolysis", "titration", "steam", "circuit")
    is_apparatus = any(w in corpus_words for w in apparatus_hints)
    if (subject == "chemistry" or "molecule" in title_concept_words) and not is_apparatus:
        for phrase, query in MOLECULE_ALIASES.items():
            if re.search(r"\b" + re.escape(phrase) + r"\b", title_concept_words):
                try:
                    asset, hit = PubChemProvider(store.assets).retrieve(query)
                    return _build_asset_lab_response(
                        asset,
                        vision_raw,
                        f"Matched verified PubChem 3D conformer for {asset.title} ({'cached' if hit else 'retrieved'}).",
                    )
                except Exception as exc:
                    log.info("PubChem lookup skipped for %r: %s", query, exc)

    # 2. Detect full organ system vs single organ and prioritize real NIH 3D GLBs BEFORE simplified fallbacks
    title_system = term(title_concept_words, SYSTEM_ORGANS)
    corpus_system = term(corpus_words, SYSTEM_ORGANS)
    matched_system = title_system or corpus_system
    title_organ = term(title_concept_words, ORGANS)
    matched_organ = title_organ or (term(corpus_words, ORGANS) if subject == "biology" else "")
    is_bio = subject == "biology" or bool(title_organ) or bool(title_system)
    if not is_bio:
        return None

    # Plant / Animal cells & isolated HRA heart match directly unless circulatory_system with lungs/vessels is indicated
    for keywords, asset_id in CATALOG_NON_SIMPLIFIED_TOPICS:
        if asset_id == "nih-hra-heart-male-v2" and matched_system == "circulatory_system":
            continue
        if any(re.search(r"\b" + re.escape(kw) + r"\b", corpus_words) for kw in keywords):
            asset = store.assets.get(asset_id)
            if asset and asset.asset_url:
                return _build_asset_lab_response(
                    asset,
                    vision_raw,
                    f"Matched verified NIH / open 3D anatomy asset ({asset.title} · {asset.source}).",
                )

    target_scope, preferred_nih_ids = _preferred_nih_order(matched_system, matched_organ, corpus_words)

    if target_scope or matched_organ:
        provider = NIHScientificAssetProvider(store.assets, store)
        all_bio = [
            a
            for a in store.assets.search(subject="biology")
            if a.visualization_kind != "simplified_procedural" and a.format == "glb" and a.asset_url
        ]

        # 2a. Check already-cached NIH 3D entries matching the EXACT preferred system/bilateral ID order first
        for eid in preferred_nih_ids:
            cached_exact = next((a for a in all_bio if a.id.startswith(f"nih-{eid}-")), None)
            if cached_exact:
                return _build_asset_lab_response(
                    cached_exact,
                    vision_raw,
                    f"Loaded verified NIH 3D anatomy model ({cached_exact.title} · entry {eid}).",
                )

        # 2b. Retrieve directly from approved NIH entry IDs in exact priority order (skips stand GLBs)
        hints_path = ROOT / "public/scientific/nih-approved-entries.json"
        candidate_eids = list(preferred_nih_ids)
        if hints_path.is_file():
            try:
                hints = json.loads(hints_path.read_text(encoding="utf-8")).get("entries", [])
                for h in hints:
                    if h.get("organ") in {target_scope, matched_organ} and h["id"] not in candidate_eids:
                        candidate_eids.append(h["id"])
            except Exception as exc:
                log.info("Could not read NIH approved hints: %s", exc)

        for eid in candidate_eids:
            try:
                entry = provider.describe(eid)
                if not entry.get("license", {}).get("redistribution"):
                    continue
                chosen_file = _select_preferred_nih_file(entry.get("files", []))
                if chosen_file:
                    asset = provider.retrieve_asset(entry, chosen_file["id"])
                    if asset.asset_url:
                        return _build_asset_lab_response(
                            asset,
                            vision_raw,
                            f"Retrieved verified NIH 3D public anatomy ({asset.title} · entry {eid}).",
                        )
            except Exception as exc:
                log.info("Approved NIH retrieval failed for %s (%s): %s", target_scope, eid, exc)

        # 2c. Any compatible non-simplified cached biology asset matching organ
        organ_key = "kidney" if target_scope == "excretory_system" else "lung" if target_scope == "respiratory_system" else matched_organ
        real_matches = [a for a in all_bio if a.biology and a.biology.organ == organ_key]
        if real_matches:
            real_matches.sort(key=lambda a: (len(a.educational_groups), len(a.components)), reverse=True)
            chosen = real_matches[0]
            return _build_asset_lab_response(
                chosen,
                vision_raw,
                f"Loaded verified NIH 3D anatomy model ({chosen.title} · {chosen.source}).",
            )

        # 2d. Live NIH 3D public discovery using improved system/organ search wording
        ctx = BiologicalContext(
            organ=target_scope or matched_organ,
            species="human" if "mouse" not in corpus_words and "rat" not in corpus_words else "",
            evidence="VisionAgent identified organ/system from uploaded diagram",
        )
        try:
            discovery = provider.discover_assets(ctx)
            for candidate in discovery.get("candidates", []):
                if not candidate.get("compatible_metadata"):
                    continue
                chosen_file = _select_preferred_nih_file(candidate.get("files", []))
                if not chosen_file:
                    continue
                try:
                    asset = provider.retrieve_asset(candidate, chosen_file["id"])
                    if asset.asset_url:
                        return _build_asset_lab_response(
                            asset,
                            vision_raw,
                            f"Retrieved verified NIH 3D public submission ({asset.title}) for {ctx.organ}.",
                        )
                except Exception as exc:
                    log.info("NIH candidate download skipped (%s): %s", candidate.get("id"), exc)
        except (DiscoveryRequired, Exception) as exc:
            log.info("Live NIH discovery returned no direct downloadable GLB for %s: %s", ctx.organ, exc)

    # 3. Simplified educational anatomy ONLY when organ actually matches (never map e.g. 'eye' to 'brain')
    for keywords, asset_id in SIMPLIFIED_FALLBACK_TOPICS:
        if any(re.search(r"\b" + re.escape(kw) + r"\b", title_concept_words) for kw in keywords):
            asset = store.assets.get(asset_id)
            if asset and asset.asset_url:
                return _build_asset_lab_response(
                    asset,
                    vision_raw,
                    f"Matched offline educational anatomy fallback ({asset.title} · {asset.source}).",
                )

    return None
