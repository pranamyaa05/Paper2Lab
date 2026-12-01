"""Trusted, reusable local GLB bodies for the assembly engines."""
import io
import json
import logging
import re
import struct
from functools import lru_cache
from pathlib import Path

from ..core.generation_trace import record
from .asset_processing import read_glb

LIBRARY = Path(__file__).resolve().parents[2] / "scientific_assets" / "components"
log = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def catalog():
    try:
        return json.loads((LIBRARY / "manifest.json").read_text(encoding="utf-8"))["assets"]
    except (OSError, ValueError, KeyError):
        log.warning("Paper2Lab component library manifest is unavailable")
        return {}


def normalized(name):
    return re.sub(r"[^a-z0-9]+", " ", name.casefold()).strip()


def family(name):
    text = normalized(name)
    text = re.sub(r"^\d+(?: \d+)?\s*(?:[kmun]?(?:v|a|f|h|ohms?)|volts?)?\s+", "", text)
    text = re.sub(r"\s+\d+$", "", text)
    return next((id for id, entry in catalog().items() if text in entry["aliases"]), None)


def match_component(name, kind, features=()):
    """Use an exact family match and let custom geometry take the CAD path."""
    if re.search(r"\b(broken|custom|cross.section|cutaway|branch|bent|u.shaped)\b", name, re.I):
        return None
    named = family(name)
    typed = family(kind)
    if named and typed and named != typed:
        return None
    asset_id = named or typed
    compatible = set(catalog().get(asset_id, {}).get("compatibleFeatures", []))
    if features and (not isinstance(features, (list, tuple)) or any(
        not isinstance(feature, str) or normalized(feature) not in compatible for feature in features
    )):
        return None
    return asset_id


@lru_cache(maxsize=32)
def load_component(asset_id):
    """Decode and validate a shipped asset before it becomes a Manifold body."""
    import numpy as np
    import trimesh
    from manifold3d import Error, Manifold, Mesh

    entry = catalog().get(asset_id)
    if entry is None or not re.fullmatch(r"[a-z0-9-]+", asset_id):
        return None
    try:
        path = LIBRARY / f"{asset_id}.glb"
        if path.stat().st_size > 300_000:
            raise ValueError("component asset exceeds size budget")
        data = path.read_bytes()
        doc, _ = read_glb(data)
        if len(doc.get("meshes", [])) != 1 or any("uri" in resource for resource in (*doc.get("buffers", []), *doc.get("images", []))):
            raise ValueError("expected one self-contained component mesh")
        mesh = trimesh.load(io.BytesIO(data), file_type="glb", force="mesh", process=False)
        if not np.isfinite(mesh.vertices).all() or not mesh.is_watertight or len(mesh.faces) > 30_000:
            raise ValueError("component mesh is open, nonfinite or too detailed")
        part = Manifold(Mesh(vert_properties=mesh.vertices.astype(np.float32), tri_verts=mesh.faces.astype(np.uint32)))
        if part.is_empty() or part.status() != Error.NoError or part.volume() <= 1e-6:
            raise ValueError("component mesh has no valid closed volume")
        return part
    except (OSError, ValueError, TypeError, KeyError, IndexError, struct.error) as exc:
        log.warning("Component asset %s unavailable (%s)", asset_id, type(exc).__name__)
        return None


def use_asset(asset_id, **fields):
    record("component_library_hit", asset=asset_id, engine="manifold3d", **fields)


def ground_symbol():
    from . import cadkit

    bars = [cadkit.box(w, .037, .06, at=(0, y, 0)) for y, w in ((-.22, .34), (-.29, .24), (-.36, .12))]
    return cadkit.union(cadkit.tube([(0, 0, 0), (0, -.22, 0)], .025), *bars)


def fit_component(asset_id, size):
    from numpy import asarray

    body = load_component(asset_id)
    if body is None:
        return None
    if catalog()[asset_id].get("terminalSpacing"):
        axis = max(range(3), key=size.__getitem__)
        if axis != 1:
            body = body.rotate((0, 0, -90) if axis == 0 else (90, 0, 0))
    low, high = asarray(body.bounding_box()).reshape(2, 3)
    return body.translate(tuple(-(low + high) / 2)).scale(tuple(asarray(size) / (high - low)))


def between_terminals(asset_id, a, b, *, radius=None):
    """Retarget a two-terminal GLB while preserving the declared contact points."""
    import numpy as np
    from trimesh.geometry import align_vectors

    entry = catalog().get(asset_id, {})
    spacing = entry.get("terminalSpacing")
    if not spacing:
        return None
    body = load_component(asset_id)
    if body is None:
        return None
    direction = np.subtract(b, a)
    length = np.linalg.norm(direction)
    if length < .01:
        return None
    width = radius / entry["profileRadius"] if radius else 1.
    transform = align_vectors([0, 1, 0], direction / length)
    transform[:3, 3] = (np.asarray(a) + b) / 2
    return body.scale((width, length / spacing, width)).transform(transform[:3, :].tolist())
