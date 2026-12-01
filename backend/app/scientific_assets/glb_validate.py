"""Strict self-contained glTF binary (GLB) validator for downloaded 3D assets."""
from __future__ import annotations

import io
import json
import struct
from .errors import PipelineError

try:
    from PIL import Image
except ImportError:  # pragma: no cover
    Image = None


def validate_glb(data: bytes) -> dict:
    if len(data) < 20 or len(data) > 32 * 1024 * 1024 or data[:4] != b"glTF":
        raise PipelineError("INVALID_GLB", "Provider did not return a bounded GLB file.")
    magic, version, length = struct.unpack_from("<III", data)
    if version != 2 or length != len(data):
        raise PipelineError("INVALID_GLB", "Invalid GLB version or length.")
    count, kind = struct.unpack_from("<II", data, 12)
    if kind != 0x4E4F534A or 20 + count > len(data):
        raise PipelineError("INVALID_GLB", "Missing GLB JSON chunk.")
    try:
        document = json.loads(data[20 : 20 + count])
    except (UnicodeDecodeError, ValueError) as error:
        raise PipelineError("INVALID_GLB", "Invalid GLB document.") from error
    if document.get("asset", {}).get("version") != "2.0" or not document.get("meshes"):
        raise PipelineError("INVALID_GLB", "GLB has no renderable mesh.")
    if (
        len(document.get("meshes", [])) > 300
        or len(document.get("images", [])) > 32
        or sum(a.get("count", 0) for a in document.get("accessors", [])) > 3000000
    ):
        raise PipelineError("GLB_BUDGET", "Generated asset exceeds the browser geometry budget.")
    if sum(b.get("byteLength", 0) for b in document.get("buffers", [])) > 64 * 1024 * 1024:
        raise PipelineError("GLB_BUDGET", "Generated buffer budget exceeded.")
    if set(document.get("extensionsRequired", [])) & {
        "KHR_draco_mesh_compression",
        "EXT_meshopt_compression",
    }:
        raise PipelineError(
            "UNSUPPORTED_COMPRESSION",
            "This viewer requires a self-contained GLB without an external compression decoder.",
        )
    if len(document.get("nodes", [])) > 500:
        raise PipelineError("GLB_BUDGET", "Generated node budget exceeded.")
    for accessor in document.get("accessors", []):
        if not isinstance(accessor.get("count"), int) or accessor["count"] < 0:
            raise PipelineError("INVALID_GLB", "Invalid accessor count.")
    for mesh in document["meshes"]:
        if not mesh.get("primitives"):
            raise PipelineError("INVALID_GLB", "A mesh contains no primitives.")
        for primitive in mesh["primitives"]:
            position = primitive.get("attributes", {}).get("POSITION")
            if (
                not isinstance(position, int)
                or position < 0
                or position >= len(document.get("accessors", []))
                or document["accessors"][position].get("count", 0) < 1
            ):
                raise PipelineError("INVALID_GLB", "A primitive contains no valid vertex positions.")
    children = {i: node.get("children", []) for i, node in enumerate(document.get("nodes", []))}
    for node in children:
        visited: set[int] = set()
        pending = [(node, frozenset())]
        while pending:
            current, ancestors = pending.pop()
            if current not in children or current in ancestors:
                raise PipelineError("INVALID_GLB", "Invalid or cyclic scene hierarchy.")
            if current in visited:
                continue
            visited.add(current)
            pending.extend((child, ancestors | {current}) for child in children[current])
    for entry in document.get("buffers", []) + document.get("images", []):
        if entry.get("uri"):
            raise PipelineError(
                "EXTERNAL_GLB_REFERENCE",
                "GLB must be self-contained; external and embedded URI references are not accepted.",
            )
    binary_offset = 28 + count
    pixels = 0
    for entry in document.get("images", []):
        if "bufferView" not in entry:
            raise PipelineError("INVALID_GLB", "An image has no bounded buffer view.")
        view = document.get("bufferViews", [])[entry["bufferView"]]
        start = binary_offset + view.get("byteOffset", 0)
        end = start + view["byteLength"]
        if view.get("buffer", 0) != 0 or start < binary_offset or end < start or end > len(data):
            raise PipelineError("INVALID_GLB", "Image buffer is outside the GLB.")
        if Image is not None:
            with Image.open(io.BytesIO(data[start:end])) as image:
                if max(image.size) > 4096:
                    raise PipelineError("GLB_BUDGET", "Generated textures exceed 4096 pixels per side.")
                pixels += image.width * image.height
                image.verify()
    if pixels > 32 * 1024 * 1024:
        raise PipelineError("GLB_BUDGET", "Generated texture memory budget exceeded.")
    return document
