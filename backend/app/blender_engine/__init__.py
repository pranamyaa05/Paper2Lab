"""Paper2Lab Blender Engine.

Bridges Paper2Lab's diagram analysis (both generic and semantic) to declarative
Blender generator specs and invokes Blender headlessly to generate .glb, .blend,
and manifest assets.
"""
from __future__ import annotations

from .paper2lab_adapter import AdapterError, generate_glb, to_blender_spec, write_blender_spec
from .postprocess import postprocess_with_blender
from .semantic_builder import BuildError, generate_demo_asset
from .semantic_builder import to_blender_spec as semantic_to_blender_spec
from .vision_contract import build_prompt as build_semantic_prompt
from .vision_contract import validate_analysis

__all__ = [
    "AdapterError",
    "BuildError",
    "generate_glb",
    "postprocess_with_blender",
    "to_blender_spec",
    "write_blender_spec",
    "generate_demo_asset",
    "semantic_to_blender_spec",
    "build_semantic_prompt",
    "validate_analysis",
]
