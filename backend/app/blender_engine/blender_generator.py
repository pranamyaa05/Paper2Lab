# -*- coding: utf-8 -*-
"""Paper2Lab - blender_generator.py  (v0.1.0)

Turns a declarative JSON specification into a clean, glTF/R3F-friendly 3D model.

SECURITY MODEL: the spec is DATA ONLY. It is validated against a strict schema and can only
select geometry from the controlled builder registry below. Nothing in the spec is ever
evaluated, imported or executed, and output file names never come from the spec.

Headless usage:
  blender -b --factory-startup --python-exit-code 1 --python blender_generator.py -- \
          --spec dc_motor_spec.json --outdir ./out [--name dc_motor] [--render]
  ... -- --list-builders          (print builder catalogue as JSON)
  ... -- --spec x.json --validate-only

Adding a new builder (chemistry / biology / ...): write a function returning MeshData and
decorate it with @register_builder("my_type", "chemistry.bonds", {param schema}).
It is then available to every spec; no other code changes are needed.

Axis convention for axis-aware builders: angle 0 is +Y and 90 deg is +Z for axis X
(cyclic for other axes), measured right-handed about the axis.
"""
import argparse
import hashlib
import json
import math
import os
import re
import struct
import sys
import time

try:
    import bpy
    import bmesh
    from mathutils import Euler, Vector
except ImportError:  # validation / catalogue work outside Blender
    bpy = bmesh = None

GENERATOR_NAME = "paper2lab-blender-generator"
GENERATOR_VERSION = "0.1.0"
SCHEMA_VERSION = "1.0"
LIMITS = {"max_spec_bytes": 2000000, "max_components": 400, "max_labels": 60,
          "max_materials": 60, "max_total_vertices": 500000}
ID_RE = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,62}$")
CTRL_RE = re.compile(r"[\x00-\x1f\x7f]")
HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
DOMAINS = ["physics", "chemistry", "biology", "math", "other"]
ROLES = ["root", "stationary", "rotating", "dynamic", "decor"]


class SpecError(Exception):
    def __init__(self, errors):
        self.errors = list(errors)
        Exception.__init__(self, "; ".join(self.errors))


def log(msg):
    print("[P2L] " + str(msg))
    sys.stdout.flush()


# ============================================================================
# 1. Vector math + MeshData (pure python, no bpy)
# ============================================================================
def v_add(a, b): return (a[0] + b[0], a[1] + b[1], a[2] + b[2])
def v_sub(a, b): return (a[0] - b[0], a[1] - b[1], a[2] - b[2])
def v_mul(a, s): return (a[0] * s, a[1] * s, a[2] * s)
def v_dot(a, b): return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
def v_cross(a, b): return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])
def v_len(a): return math.sqrt(v_dot(a, a))


def v_norm(a):
    l = v_len(a)
    if l < 1e-12:
        raise SpecError(["geometry: degenerate (zero-length) direction"])
    return (a[0] / l, a[1] / l, a[2] / l)


class MeshData(object):
    def __init__(self):
        self.verts = []
        self.faces = []

    def vert(self, co):
        self.verts.append((float(co[0]), float(co[1]), float(co[2])))
        return len(self.verts) - 1

    def face(self, idx):
        idx = tuple(idx)
        if len(set(idx)) >= 3:
            self.faces.append(idx)

    def merge(self, other):
        off = len(self.verts)
        self.verts.extend(other.verts)
        self.faces.extend(tuple(i + off for i in f) for f in other.faces)

    def translate(self, d):
        self.verts = [v_add(v, d) for v in self.verts]


def axis_map(axis, u, v, w):
    """(u,v) = plane coords, w = along the axis. Cyclic so handedness is preserved."""
    if axis == "X": return (w, u, v)
    if axis == "Y": return (v, w, u)
    return (u, v, w)


# ============================================================================
# 2. Validation helpers
# ============================================================================
def _err(errors, path, msg):
    errors.append("%s: %s" % (path, msg))


def check_unknown(obj, allowed, path, errors):
    for k in obj:
        if k not in allowed:
            _err(errors, path, "unknown key '%s' (allowed: %s)" % (k, ", ".join(sorted(allowed))))


def is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def val_float(v, path, errors, lo=None, hi=None):
    if not is_num(v):
        _err(errors, path, "must be a finite number"); return None
    if (lo is not None and v < lo) or (hi is not None and v > hi):
        _err(errors, path, "must be within [%s, %s]" % (lo, hi)); return None
    return float(v)


def val_int(v, path, errors, lo=None, hi=None):
    if isinstance(v, bool) or not isinstance(v, int):
        _err(errors, path, "must be an integer"); return None
    if (lo is not None and v < lo) or (hi is not None and v > hi):
        _err(errors, path, "must be within [%s, %s]" % (lo, hi)); return None
    return v


def val_bool(v, path, errors):
    if not isinstance(v, bool):
        _err(errors, path, "must be true or false"); return None
    return v


def val_vec3(v, path, errors, lo=None, hi=None):
    if not isinstance(v, (list, tuple)) or len(v) != 3:
        _err(errors, path, "must be an array of 3 numbers"); return None
    out = [val_float(x, "%s[%d]" % (path, i), errors, lo, hi) for i, x in enumerate(v)]
    return None if any(x is None for x in out) else out


def val_enum(v, choices, path, errors):
    if v not in choices:
        _err(errors, path, "must be one of %s" % list(choices)); return None
    return v


def val_text(v, path, errors, maxlen=120, allow_empty=False):
    if not isinstance(v, str) or (not allow_empty and not v.strip()) or len(v) > maxlen or CTRL_RE.search(v):
        _err(errors, path, "must be a printable string (max %d chars)" % maxlen); return None
    return v


def val_id(v, path, errors):
    if not isinstance(v, str) or not ID_RE.match(v):
        _err(errors, path, "must match ^[a-z][a-z0-9_]{0,63}$"); return None
    return v


def val_name(v, path, errors):
    if not isinstance(v, str) or not NAME_RE.match(v):
        _err(errors, path, "must match ^[A-Za-z][A-Za-z0-9_]{0,62}$"); return None
    return v


def val_color(v, path, errors):
    if isinstance(v, str) and HEX_RE.match(v):
        return [int(v[i:i + 2], 16) / 255.0 for i in (1, 3, 5)]
    if isinstance(v, (list, tuple)) and len(v) == 3:
        out = [val_float(x, path, errors, 0.0, 1.0) for x in v]
        return None if any(x is None for x in out) else out
    _err(errors, path, "must be '#RRGGBB' or [r,g,b] in 0..1 (sRGB)"); return None


def val_json(v, path, errors, depth=0):
    if depth > 8:
        _err(errors, path, "nesting too deep"); return None
    if v is None or isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        if not math.isfinite(v):
            _err(errors, path, "non-finite number"); return None
        return v
    if isinstance(v, str):
        if len(v) > 2000:
            _err(errors, path, "string too long"); return None
        return v
    if isinstance(v, list):
        if len(v) > 256:
            _err(errors, path, "array too long"); return None
        return [val_json(x, "%s[%d]" % (path, i), errors, depth + 1) for i, x in enumerate(v)]
    if isinstance(v, dict):
        if len(v) > 128:
            _err(errors, path, "object too large"); return None
        out = {}
        for k, x in v.items():
            if not isinstance(k, str) or len(k) > 64:
                _err(errors, path, "bad key"); continue
            out[k] = val_json(x, path + "." + k, errors, depth + 1)
        return out
    _err(errors, path, "unsupported JSON type"); return None


def srgb_to_linear(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


# ============================================================================
# 3. Builder registry
# ============================================================================
BUILDERS = {}


def P(kind, default=None, lo=None, hi=None, choices=None, required=False, doc=""):
    return {"kind": kind, "default": default, "lo": lo, "hi": hi, "choices": choices, "required": required, "doc": doc}


def register_builder(name, pack, params, kind="mesh", check=None, doc=""):
    def deco(fn):
        BUILDERS[name] = {"fn": fn, "pack": pack, "params": params, "kind": kind, "check": check, "doc": doc}
        return fn
    return deco


def describe_builders():
    cat = {}
    for name, b in sorted(BUILDERS.items()):
        cat[name] = {"pack": b["pack"], "kind": b["kind"], "doc": b["doc"],
                     "params": {k: {kk: vv for kk, vv in d.items() if vv is not None and vv != "" and kk != "doc"}
                                for k, d in b["params"].items()}}
    return cat


def coerce_param(pdef, value, path, errors):
    k = pdef["kind"]
    if k == "float": return val_float(value, path, errors, pdef["lo"], pdef["hi"])
    if k == "angle": return val_float(value, path, errors, -3600.0, 3600.0)
    if k == "int": return val_int(value, path, errors, pdef["lo"], pdef["hi"])
    if k == "bool": return val_bool(value, path, errors)
    if k == "enum": return val_enum(value, pdef["choices"], path, errors)
    if k == "vec3": return val_vec3(value, path, errors, pdef["lo"], pdef["hi"])
    if k == "json": return val_json(value, path, errors)
    _err(errors, path, "internal: unknown param kind"); return None


def validate_builder_params(gtype, raw, path, errors):
    reg = BUILDERS[gtype]
    schema = reg["params"]
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        _err(errors, path, "params must be an object"); return {}
    for k in raw:
        if k not in schema:
            _err(errors, path + "." + k, "unknown parameter for '%s' (allowed: %s)" % (gtype, ", ".join(sorted(schema))))
    out = {}
    for name, pdef in schema.items():
        if name in raw:
            val = coerce_param(pdef, raw[name], path + "." + name, errors)
            if val is not None:
                out[name] = val
        elif pdef["required"]:
            _err(errors, path + "." + name, "required parameter")
        else:
            out[name] = pdef["default"]
    if reg["check"] and not errors:
        for m in reg["check"](out):
            _err(errors, path, m)
    return out


def seg(p, ctx):
    return int(p.get("segments") or ctx["segments"])


# ---------------------------------------------------------------- geometry kernels
def make_frustum(r0, r1, length, n, axis, caps=True):
    md = MeshData()
    h = length / 2.0
    ang = [2.0 * math.pi * k / n for k in range(n)]
    ring0 = [md.vert(axis_map(axis, r0 * math.cos(a), r0 * math.sin(a), -h)) for a in ang] if r0 > 0 else None
    ring1 = [md.vert(axis_map(axis, r1 * math.cos(a), r1 * math.sin(a), h)) for a in ang] if r1 > 0 else None
    if ring0 and ring1:
        for k in range(n):
            j = (k + 1) % n
            md.face((ring0[k], ring0[j], ring1[j], ring1[k]))
    elif ring0:
        apex = md.vert(axis_map(axis, 0, 0, h))
        for k in range(n):
            md.face((ring0[k], ring0[(k + 1) % n], apex))
    elif ring1:
        apex = md.vert(axis_map(axis, 0, 0, -h))
        for k in range(n):
            md.face((ring1[(k + 1) % n], ring1[k], apex))
    if caps:
        if ring0: md.face(tuple(reversed(ring0)))
        if ring1: md.face(tuple(ring1))
    return md


def make_annular_sector(r_in, r_out, length, a0, a1, per360, axis):
    span = a1 - a0
    full = span >= 359.999
    n = max(2, int(math.ceil(abs(span) / 360.0 * per360)))
    count = n if full else n + 1
    angs = [math.radians(a0 + span * i / n) for i in range(count)]
    md = MeshData()
    xs = (-length / 2.0, length / 2.0)
    O = [[md.vert(axis_map(axis, r_out * math.cos(a), r_out * math.sin(a), x)) for a in angs] for x in xs]
    I = [[md.vert(axis_map(axis, r_in * math.cos(a), r_in * math.sin(a), x)) for a in angs] for x in xs]
    for i in range(n):
        j = (i + 1) % count if full else i + 1
        md.face((O[0][i], O[0][j], O[1][j], O[1][i]))
        md.face((I[0][i], I[1][i], I[1][j], I[0][j]))
        md.face((O[0][i], I[0][i], I[0][j], O[0][j]))
        md.face((O[1][i], O[1][j], I[1][j], I[1][i]))
    if not full:
        md.face((O[0][0], O[1][0], I[1][0], I[0][0]))
        md.face((O[0][n], I[0][n], I[1][n], O[1][n]))
    return md


def sweep_circle(path, radius, sides, ref=(0.0, 0.0, 1.0), cap=True):
    md = MeshData()
    n = len(path)
    rings = []
    for i in range(n):
        if i == 0: t = v_sub(path[1], path[0])
        elif i == n - 1: t = v_sub(path[i], path[i - 1])
        else: t = v_sub(path[i + 1], path[i - 1])
        t = v_norm(t)
        nv = v_sub(ref, v_mul(t, v_dot(ref, t)))
        if v_len(nv) < 1e-6:
            alt = (1.0, 0.0, 0.0) if abs(t[0]) < 0.9 else (0.0, 1.0, 0.0)
            nv = v_sub(alt, v_mul(t, v_dot(alt, t)))
        nv = v_norm(nv)
        bv = v_cross(t, nv)
        ring = []
        for k in range(sides):
            a = 2.0 * math.pi * k / sides
            off = v_add(v_mul(nv, radius * math.cos(a)), v_mul(bv, radius * math.sin(a)))
            ring.append(md.vert(v_add(path[i], off)))
        rings.append(ring)
    for i in range(n - 1):
        for k in range(sides):
            j = (k + 1) % sides
            md.face((rings[i][k], rings[i][j], rings[i + 1][j], rings[i + 1][k]))
    if cap:
        md.face(tuple(reversed(rings[0])))
        md.face(tuple(rings[-1]))
    return md


def coil_path(L, W, N, pitch, rc, arc_steps=6):
    """Continuous winding: starts at near-end side A, ends at near-end side B, spiral rise along Z."""
    hl, hw = L / 2.0, W / 2.0
    corners = [(hl, hw), (-hl, hw), (-hl, -hw), (hl, -hw)]
    seq = corners * N
    pts = [seq[0]]
    for i in range(1, len(seq) - 1):
        q, a, b = seq[i], seq[i - 1], seq[i + 1]
        e1 = math.hypot(q[0] - a[0], q[1] - a[1]); e2 = math.hypot(b[0] - q[0], b[1] - q[1])
        d1 = ((q[0] - a[0]) / e1, (q[1] - a[1]) / e1); d2 = ((b[0] - q[0]) / e2, (b[1] - q[1]) / e2)
        r = min(rc, 0.45 * e1, 0.45 * e2)
        if r < 1e-6:
            pts.append(q); continue
        c = (q[0] - d1[0] * r + d2[0] * r, q[1] - d1[1] * r + d2[1] * r)
        for t in range(arc_steps + 1):
            th = (math.pi / 2.0) * t / arc_steps
            pts.append((c[0] - d2[0] * r * math.cos(th) + d1[0] * r * math.sin(th),
                        c[1] - d2[1] * r * math.cos(th) + d1[1] * r * math.sin(th)))
    pts.append(seq[-1])
    cum = [0.0]
    for i in range(1, len(pts)):
        cum.append(cum[-1] + math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]))
    S = cum[-1]
    rise = pitch * N
    return [(x, y, (c / S - 0.5) * rise) for (x, y), c in zip(pts, cum)]


# ---------------------------------------------------------------- core pack
@register_builder("empty", "core", {
    "display": P("enum", "PLAIN_AXES", choices=["PLAIN_AXES", "ARROWS", "SINGLE_ARROW", "CIRCLE", "CUBE", "SPHERE"]),
    "size": P("float", 0.1, 0.001, 100.0)}, kind="empty",
    doc="Transform-only node: group, pivot or anchor. No mesh.")
def build_empty(p, ctx):
    return None


@register_builder("box", "core", {"size": P("vec3", required=True, lo=0.0001, hi=100.0)},
                  doc="Axis-aligned box centred on its origin.")
def build_box(p, ctx):
    sx, sy, sz = [s / 2.0 for s in p["size"]]
    md = MeshData()
    v = [md.vert((x, y, z)) for x in (-sx, sx) for y in (-sy, sy) for z in (-sz, sz)]
    for f in ((0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)):
        md.face([v[i] for i in f])
    return md


@register_builder("cylinder", "core", {
    "radius": P("float", required=True, lo=0.0001, hi=100.0), "length": P("float", required=True, lo=0.0001, hi=100.0),
    "axis": P("enum", "Z", choices=["X", "Y", "Z"]), "segments": P("int", 0, 0, 128), "caps": P("bool", True)},
    doc="Solid cylinder centred on its origin.")
def build_cylinder(p, ctx):
    return make_frustum(p["radius"], p["radius"], p["length"], seg(p, ctx), p["axis"], p["caps"])


@register_builder("cone", "core", {
    "radius_bottom": P("float", required=True, lo=0.0, hi=100.0), "radius_top": P("float", 0.0, 0.0, 100.0),
    "length": P("float", required=True, lo=0.0001, hi=100.0), "axis": P("enum", "Z", choices=["X", "Y", "Z"]),
    "segments": P("int", 0, 0, 128)},
    check=lambda p: [] if (p["radius_bottom"] > 0 or p["radius_top"] > 0) else ["at least one radius must be > 0"],
    doc="Cone / frustum centred on its origin.")
def build_cone(p, ctx):
    return make_frustum(p["radius_bottom"], p["radius_top"], p["length"], seg(p, ctx), p["axis"], True)


@register_builder("sphere", "core", {
    "radius": P("float", required=True, lo=0.0001, hi=100.0), "segments": P("int", 0, 0, 128), "rings": P("int", 0, 0, 64)},
    doc="UV sphere (atoms, cells, bobs...).")
def build_sphere(p, ctx):
    n = seg(p, ctx)
    rings = p.get("rings") or max(4, n // 2)
    r = p["radius"]
    md = MeshData()
    top = md.vert((0, 0, r)); bot = md.vert((0, 0, -r))
    bands = []
    for i in range(1, rings):
        phi = math.pi * i / rings
        bands.append([md.vert((r * math.sin(phi) * math.cos(2 * math.pi * k / n),
                               r * math.sin(phi) * math.sin(2 * math.pi * k / n), r * math.cos(phi))) for k in range(n)])
    for k in range(n):
        j = (k + 1) % n
        md.face((top, bands[0][k], bands[0][j]))
        md.face((bot, bands[-1][j], bands[-1][k]))
        for b in range(len(bands) - 1):
            md.face((bands[b][k], bands[b + 1][k], bands[b + 1][j], bands[b][j]))
    return md


@register_builder("rod", "core", {
    "start": P("vec3", required=True, lo=-100.0, hi=100.0), "end": P("vec3", required=True, lo=-100.0, hi=100.0),
    "radius": P("float", required=True, lo=0.0001, hi=10.0), "segments": P("int", 0, 0, 64)},
    check=lambda p: [] if v_len(v_sub(tuple(p["end"]), tuple(p["start"]))) > 1e-6 else ["start and end must differ"],
    doc="Cylinder between two points (bonds, wires, leader lines).")
def build_rod(p, ctx):
    sides = max(6, min(seg(p, ctx) // 3, 24))
    return sweep_circle([tuple(p["start"]), tuple(p["end"])], p["radius"], sides)


def _check_swept_tube(p):
    path = p.get("path")
    if not isinstance(path, list) or not 2 <= len(path) <= 128:
        return ["path must contain 2..128 points"]
    try:
        pts = [tuple(val_vec3(x, "path", [], -100.0, 100.0)) for x in path]
    except Exception:
        return ["path must contain finite 3-number points"]
    if any(v_len(v_sub(b, a)) < 1e-6 for a, b in zip(pts, pts[1:])):
        return ["adjacent path points must differ"]
    return []


@register_builder("swept_tube", "biology.networks", {
    "path": P("json", required=True), "radius": P("float", required=True, lo=0.0001, hi=10.0),
    "sides": P("int", 12, 6, 48), "cap": P("bool", True)},
    check=_check_swept_tube,
    doc="Smooth closed tubular mesh along a sampled 3D centerline; useful for vessels, axons, ducts and fibers.")
def build_swept_tube(p, ctx):
    path = [tuple(float(n) for n in point) for point in p["path"]]
    return sweep_circle(path, p["radius"], p["sides"], cap=p["cap"])


# ---------------------------------------------------------------- physics.electromagnetism pack
def _check_sector(p):
    m = []
    if p["r_in"] >= p["r_out"]: m.append("r_in must be < r_out")
    if p["angle_end_deg"] <= p["angle_start_deg"]: m.append("angle_end_deg must be > angle_start_deg")
    if p["angle_end_deg"] - p["angle_start_deg"] > 360.0: m.append("angular span must be <= 360")
    return m


@register_builder("annular_sector", "physics.electromagnetism", {
    "r_in": P("float", required=True, lo=0.0001, hi=100.0), "r_out": P("float", required=True, lo=0.0001, hi=100.0),
    "length": P("float", required=True, lo=0.0001, hi=100.0),
    "angle_start_deg": P("angle", 0.0), "angle_end_deg": P("angle", 360.0),
    "axis": P("enum", "X", choices=["X", "Y", "Z"]), "segments": P("int", 0, 0, 128)}, check=_check_sector,
    doc="Curved solid between two radii over an angular range (pole pieces, commutator segments, sleeves).")
def build_annular_sector(p, ctx):
    return make_annular_sector(p["r_in"], p["r_out"], p["length"], p["angle_start_deg"], p["angle_end_deg"], seg(p, ctx), p["axis"])


def _check_coil(p):
    m = []
    if p["wire_radius"] * 4 > min(p["length"], p["width"]): m.append("wire_radius too large for coil size")
    if p["corner_radius"] * 2 > min(p["length"], p["width"]): m.append("corner_radius too large")
    return m


@register_builder("rect_coil", "physics.electromagnetism", {
    "length": P("float", required=True, lo=0.01, hi=50.0), "width": P("float", required=True, lo=0.01, hi=50.0),
    "wire_radius": P("float", 0.02, 0.0005, 5.0), "turns": P("int", 3, 1, 12), "turn_pitch": P("float", 0.05, 0.0, 5.0),
    "corner_radius": P("float", 0.05, 0.0, 25.0), "leads": P("bool", True), "lead_x": P("float", 0.0, -50.0, 50.0),
    "lead_radius": P("float", 0.18, 0.001, 50.0), "lead_angle_deg": P("angle", 330.0), "segments": P("int", 0, 0, 128)},
    check=_check_coil,
    doc="Continuous rectangular winding (long side along X, width along Y, spiral rise along Z) with two lead wires to a commutator ring.")
def build_rect_coil(p, ctx):
    sides = max(8, min(seg(p, ctx) // 3, 16))
    path = coil_path(p["length"], p["width"], p["turns"], p["turn_pitch"], p["corner_radius"])
    md = sweep_circle(path, p["wire_radius"], sides)
    if p["leads"]:
        lx = p["lead_x"] or (p["length"] / 2.0 + 0.08)
        R = p["lead_radius"]
        phi = math.radians(p["lead_angle_deg"])
        end_a = (lx, R * math.cos(phi), R * math.sin(phi))
        end_b = (lx, R * math.cos(phi + math.pi), R * math.sin(phi + math.pi))
        md.merge(sweep_circle([path[0], end_a], p["wire_radius"], sides))
        md.merge(sweep_circle([path[-1], end_b], p["wire_radius"], sides))
    return md


def _check_housing(p):
    m = []
    if p["wall"] >= p["outer_radius"]: m.append("wall must be < outer_radius")
    elif p["shaft_hole_radius"] >= p["outer_radius"] - p["wall"]: m.append("shaft_hole_radius must be < inner radius")
    if p["length"] <= 2 * p["cap_thickness"]: m.append("length must exceed 2*cap_thickness")
    if p["cutaway_span_deg"] > 340: m.append("cutaway_span_deg must be <= 340")
    return m


@register_builder("housing_shell", "physics.electromagnetism", {
    "length": P("float", required=True, lo=0.01, hi=100.0), "outer_radius": P("float", required=True, lo=0.01, hi=100.0),
    "wall": P("float", 0.05, 0.001, 50.0), "cap_thickness": P("float", 0.05, 0.0, 50.0),
    "shaft_hole_radius": P("float", 0.07, 0.001, 50.0), "cutaway_center_deg": P("angle", 180.0),
    "cutaway_span_deg": P("float", 0.0, 0.0, 340.0), "axis": P("enum", "X", choices=["X", "Y", "Z"]),
    "segments": P("int", 0, 0, 128)}, check=_check_housing,
    doc="Cylindrical casing with optional cutaway window and two end caps with shaft holes.")
def build_housing_shell(p, ctx):
    n = seg(p, ctx)
    L, ro, wall, t, ax = p["length"], p["outer_radius"], p["wall"], p["cap_thickness"], p["axis"]
    ri = ro - wall
    span = p["cutaway_span_deg"]
    if span > 0:
        a0 = p["cutaway_center_deg"] + span / 2.0
        a1 = p["cutaway_center_deg"] - span / 2.0 + 360.0
    else:
        a0, a1 = 0.0, 360.0
    md = make_annular_sector(ri, ro, L - 2 * t, a0, a1, n, ax)
    if t > 0:
        for s in (-1.0, 1.0):
            cap = make_annular_sector(p["shaft_hole_radius"], ro, t, 0.0, 360.0, n, ax)
            cap.translate(axis_map(ax, 0.0, 0.0, s * (L / 2.0 - t / 2.0)))
            md.merge(cap)
    return md


# ============================================================================
# 4. Spec validation  (returns normalised spec or raises SpecError)
# ============================================================================
TOP_KEYS = {"schema_version", "concept", "settings", "collections", "materials", "components", "labels",
            "animations", "cameras", "lighting", "environment", "metadata"}


def _toposort(items, errors, what):
    by_id = {i["id"]: i for i in items}
    order, state = [], {}

    def visit(i):
        s = state.get(i["id"])
        if s == 2: return
        if s == 1:
            _err(errors, what, "parent cycle involving '%s'" % i["id"]); return
        state[i["id"]] = 1
        if i.get("parent"): visit(by_id[i["parent"]])
        state[i["id"]] = 2
        order.append(i)
    for i in items:
        visit(i)
    return order


def _v_concept(c, errors):
    out = {}
    if not isinstance(c, dict):
        _err(errors, "concept", "required object"); return out
    check_unknown(c, {"id", "title", "domain", "summary", "learning_objectives", "source", "metadata"}, "concept", errors)
    out["id"] = val_id(c.get("id"), "concept.id", errors)
    out["title"] = val_text(c.get("title", c.get("id", "")), "concept.title", errors)
    out["domain"] = val_enum(c.get("domain", "physics"), DOMAINS, "concept.domain", errors)
    out["summary"] = val_text(c.get("summary", ""), "concept.summary", errors, 1000, True)
    lo = c.get("learning_objectives", [])
    out["learning_objectives"] = [val_text(x, "concept.learning_objectives[%d]" % i, errors, 300) for i, x in enumerate(lo)] if isinstance(lo, list) and len(lo) <= 12 else (_err(errors, "concept.learning_objectives", "list of <=12 strings") or [])
    out["source"] = val_json(c.get("source", {}), "concept.source", errors)
    out["metadata"] = val_json(c.get("metadata", {}), "concept.metadata", errors)
    return out


def _v_settings(s, errors):
    s = {} if s is None else s
    out = {"circle_segments": 48, "sharp_angle_deg": 35.0,
           "export": {"include_label_meshes": False, "include_cameras_lights": False, "animations": True},
           "render": {"width": 1280, "height": 720, "samples": 48}, "animation": {"fps": 30}}
    if not isinstance(s, dict):
        _err(errors, "settings", "must be an object"); return out
    check_unknown(s, {"circle_segments", "sharp_angle_deg", "export", "render", "animation"}, "settings", errors)
    if "circle_segments" in s: out["circle_segments"] = val_int(s["circle_segments"], "settings.circle_segments", errors, 8, 128)
    if "sharp_angle_deg" in s: out["sharp_angle_deg"] = val_float(s["sharp_angle_deg"], "settings.sharp_angle_deg", errors, 5.0, 90.0)
    for sect, keys in (("export", {"include_label_meshes": "b", "include_cameras_lights": "b", "animations": "b"}),
                       ("render", {"width": ("i", 64, 4096), "height": ("i", 64, 4096), "samples": ("i", 1, 512)}),
                       ("animation", {"fps": ("i", 1, 120)})):
        sub = s.get(sect, {})
        if not isinstance(sub, dict):
            _err(errors, "settings." + sect, "must be an object"); continue
        check_unknown(sub, set(keys), "settings." + sect, errors)
        for k, kind in keys.items():
            if k in sub:
                out[sect][k] = val_bool(sub[k], "settings.%s.%s" % (sect, k), errors) if kind == "b" else val_int(sub[k], "settings.%s.%s" % (sect, k), errors, kind[1], kind[2])
    return out


def _v_materials(items, errors):
    out, seen = [], set()
    if not isinstance(items, list) or len(items) > LIMITS["max_materials"]:
        _err(errors, "materials", "must be a list (max %d)" % LIMITS["max_materials"]); return out
    for i, m in enumerate(items):
        path = "materials[%d]" % i
        if not isinstance(m, dict):
            _err(errors, path, "must be an object"); continue
        check_unknown(m, {"id", "name", "base_color", "metallic", "roughness", "emission_color", "emission_strength"}, path, errors)
        mid = val_id(m.get("id"), path + ".id", errors)
        if mid in seen: _err(errors, path + ".id", "duplicate id")
        seen.add(mid)
        o = {"id": mid, "name": val_name(m.get("name"), path + ".name", errors),
             "base_color": val_color(m.get("base_color"), path + ".base_color", errors),
             "metallic": val_float(m.get("metallic", 0.0), path + ".metallic", errors, 0.0, 1.0),
             "roughness": val_float(m.get("roughness", 0.5), path + ".roughness", errors, 0.0, 1.0),
             "emission_color": val_color(m["emission_color"], path + ".emission_color", errors) if "emission_color" in m else None,
             "emission_strength": val_float(m.get("emission_strength", 0.0), path + ".emission_strength", errors, 0.0, 100.0)}
        out.append(o)
    return out


def _v_collections(items, concept, errors):
    if not items:
        items = [{"id": "main", "name": "Collection_" + str(concept.get("id"))}]
    out, ids = [], set()
    for i, c in enumerate(items):
        path = "collections[%d]" % i
        if not isinstance(c, dict):
            _err(errors, path, "must be an object"); continue
        check_unknown(c, {"id", "name", "parent"}, path, errors)
        cid = val_id(c.get("id"), path + ".id", errors)
        if cid in ids: _err(errors, path + ".id", "duplicate id")
        ids.add(cid)
        out.append({"id": cid, "name": val_name(c.get("name"), path + ".name", errors), "parent": c.get("parent")})
    for c in out:
        if c["parent"] is not None and c["parent"] not in ids:
            _err(errors, "collections", "unknown parent '%s'" % c["parent"]); c["parent"] = None
    return out if errors else _toposort(out, errors, "collections")


def _v_components(items, mat_ids, coll_ids, default_coll, errors):
    out, ids, names = [], set(), set()
    if not isinstance(items, list) or not items or len(items) > LIMITS["max_components"]:
        _err(errors, "components", "must be a non-empty list (max %d)" % LIMITS["max_components"]); return out
    keys = {"id", "name", "type", "role", "description", "geometry", "material", "collection", "parent", "position",
            "rotation_deg", "scale", "pivot_offset", "tags", "metadata"}
    for i, c in enumerate(items):
        path = "components[%d]" % i
        if not isinstance(c, dict):
            _err(errors, path, "must be an object"); continue
        check_unknown(c, keys, path, errors)
        cid = val_id(c.get("id"), path + ".id", errors)
        if cid in ids: _err(errors, path + ".id", "duplicate id '%s'" % cid)
        ids.add(cid)
        name = val_name(c.get("name"), path + ".name", errors)
        if name in names: _err(errors, path + ".name", "duplicate object name '%s'" % name)
        names.add(name)
        o = {"id": cid, "name": name, "type": val_id(c.get("type"), path + ".type", errors),
             "role": val_enum(c.get("role", "stationary"), ROLES, path + ".role", errors),
             "description": val_text(c.get("description", ""), path + ".description", errors, 400, True),
             "parent": c.get("parent"), "collection": c.get("collection", default_coll),
             "position": val_vec3(c.get("position", [0, 0, 0]), path + ".position", errors, -100.0, 100.0),
             "rotation_deg": val_vec3(c.get("rotation_deg", [0, 0, 0]), path + ".rotation_deg", errors, -3600.0, 3600.0),
             "scale": val_vec3(c.get("scale", [1, 1, 1]), path + ".scale", errors, 0.001, 1000.0),
             "pivot_offset": val_vec3(c.get("pivot_offset", [0, 0, 0]), path + ".pivot_offset", errors, -100.0, 100.0),
             "tags": [val_id(t, path + ".tags", errors) for t in c.get("tags", [])] if isinstance(c.get("tags", []), list) and len(c.get("tags", [])) <= 16 else (_err(errors, path + ".tags", "list of <=16 ids") or []),
             "metadata": val_json(c.get("metadata", {}), path + ".metadata", errors)}
        g = c.get("geometry")
        if not isinstance(g, dict):
            _err(errors, path + ".geometry", "required object {type, params}")
        else:
            check_unknown(g, {"type", "params"}, path + ".geometry", errors)
            gt = g.get("type")
            if gt not in BUILDERS:
                _err(errors, path + ".geometry.type", "unknown geometry type '%s' (allowed: %s)" % (gt, ", ".join(sorted(BUILDERS))))
            else:
                o["geometry"] = {"type": gt, "params": validate_builder_params(gt, g.get("params"), path + ".geometry.params", errors)}
                if BUILDERS[gt]["kind"] == "mesh":
                    if c.get("material") not in mat_ids: _err(errors, path + ".material", "must reference a defined material id")
                    o["material"] = c.get("material")
        if o["collection"] not in coll_ids: _err(errors, path + ".collection", "unknown collection id")
        out.append(o)
    for i, o in enumerate(out):
        if o["parent"] is not None and o["parent"] not in ids:
            _err(errors, "components[%d].parent" % i, "unknown parent id '%s'" % o["parent"]); o["parent"] = None
    return out if errors else _toposort(out, errors, "components")


def _v_labels(L, comp_ids, mat_ids, errors):
    out = {"enabled": False, "mesh": True, "text_size": 0.1, "extrude": 0.004, "line_radius": 0.004, "material": None,
           "line_material": None, "parent": None, "group_name": "Labels_Group", "items": []}
    if L is None: return out
    if not isinstance(L, dict):
        _err(errors, "labels", "must be an object"); return out
    check_unknown(L, {"enabled", "mesh", "text_size", "extrude", "line_radius", "material", "line_material", "parent", "group_name", "items"}, "labels", errors)
    out["enabled"] = val_bool(L.get("enabled", True), "labels.enabled", errors)
    out["mesh"] = val_bool(L.get("mesh", True), "labels.mesh", errors)
    out["text_size"] = val_float(L.get("text_size", 0.1), "labels.text_size", errors, 0.005, 5.0)
    out["extrude"] = val_float(L.get("extrude", 0.004), "labels.extrude", errors, 0.0, 1.0)
    out["line_radius"] = val_float(L.get("line_radius", 0.004), "labels.line_radius", errors, 0.0005, 1.0)
    out["group_name"] = val_name(L.get("group_name", "Labels_Group"), "labels.group_name", errors)
    for k in ("material", "line_material"):
        if L.get(k) is not None and L.get(k) not in mat_ids: _err(errors, "labels." + k, "unknown material id")
        out[k] = L.get(k)
    if L.get("parent") is not None and L.get("parent") not in comp_ids: _err(errors, "labels.parent", "unknown component id")
    out["parent"] = L.get("parent")
    items = L.get("items", [])
    if not isinstance(items, list) or len(items) > LIMITS["max_labels"]:
        _err(errors, "labels.items", "list (max %d)" % LIMITS["max_labels"]); return out
    seen = set()
    for i, it in enumerate(items):
        path = "labels.items[%d]" % i
        if not isinstance(it, dict):
            _err(errors, path, "must be an object"); continue
        check_unknown(it, {"id", "text", "target", "position", "target_point", "align"}, path, errors)
        lid = val_id(it.get("id"), path + ".id", errors)
        if lid in seen: _err(errors, path + ".id", "duplicate")
        seen.add(lid)
        if it.get("target") not in comp_ids: _err(errors, path + ".target", "unknown component id")
        out["items"].append({"id": lid, "text": val_text(it.get("text"), path + ".text", errors, 80), "target": it.get("target"),
                             "position": val_vec3(it.get("position"), path + ".position", errors, -100.0, 100.0),
                             "target_point": val_vec3(it["target_point"], path + ".target_point", errors, -100.0, 100.0) if it.get("target_point") is not None else None,
                             "align": val_enum(it.get("align", "CENTER"), ["LEFT", "CENTER", "RIGHT"], path + ".align", errors)})
    return out


def _v_animations(items, comp_ids, errors):
    out, seen = [], set()
    if items is None: return out
    if not isinstance(items, list) or len(items) > 32:
        _err(errors, "animations", "list (max 32)"); return out
    for i, a in enumerate(items):
        path = "animations[%d]" % i
        if not isinstance(a, dict):
            _err(errors, path, "must be an object"); continue
        check_unknown(a, {"id", "name", "type", "target", "axis", "direction", "rpm", "loop", "export_clip", "description", "metadata"}, path, errors)
        aid = val_id(a.get("id"), path + ".id", errors)
        if aid in seen: _err(errors, path + ".id", "duplicate")
        seen.add(aid)
        if a.get("target") not in comp_ids: _err(errors, path + ".target", "unknown component id")
        out.append({"id": aid, "name": val_name(a.get("name"), path + ".name", errors),
                    "type": val_enum(a.get("type", "rotation"), ["rotation"], path + ".type", errors),
                    "target": a.get("target"), "axis": val_enum(a.get("axis", "X"), ["X", "Y", "Z"], path + ".axis", errors),
                    "direction": val_enum(a.get("direction", 1), [1, -1], path + ".direction", errors),
                    "rpm": val_float(a.get("rpm", 20.0), path + ".rpm", errors, 0.1, 600.0),
                    "loop": val_bool(a.get("loop", True), path + ".loop", errors),
                    "export_clip": val_bool(a.get("export_clip", True), path + ".export_clip", errors),
                    "description": val_text(a.get("description", ""), path + ".description", errors, 400, True),
                    "metadata": val_json(a.get("metadata", {}), path + ".metadata", errors)})
    return out


def _v_cameras(items, errors):
    out = []
    for i, c in enumerate(items or []):
        path = "cameras[%d]" % i
        if not isinstance(c, dict):
            _err(errors, path, "must be an object"); continue
        check_unknown(c, {"id", "name", "type", "location", "target", "lens", "ortho_scale", "active"}, path, errors)
        out.append({"id": val_id(c.get("id"), path + ".id", errors), "name": val_name(c.get("name"), path + ".name", errors),
                    "type": val_enum(c.get("type", "PERSP"), ["PERSP", "ORTHO"], path + ".type", errors),
                    "location": val_vec3(c.get("location"), path + ".location", errors, -1000.0, 1000.0),
                    "target": val_vec3(c.get("target", [0, 0, 0]), path + ".target", errors, -1000.0, 1000.0),
                    "lens": val_float(c.get("lens", 50.0), path + ".lens", errors, 8.0, 300.0),
                    "ortho_scale": val_float(c.get("ortho_scale", 4.0), path + ".ortho_scale", errors, 0.01, 1000.0),
                    "active": val_bool(c.get("active", False), path + ".active", errors)})
    return out


def _v_lighting(items, errors):
    out = []
    for i, c in enumerate(items or []):
        path = "lighting[%d]" % i
        if not isinstance(c, dict):
            _err(errors, path, "must be an object"); continue
        check_unknown(c, {"id", "name", "type", "location", "target", "energy", "color", "size"}, path, errors)
        out.append({"id": val_id(c.get("id"), path + ".id", errors), "name": val_name(c.get("name"), path + ".name", errors),
                    "type": val_enum(c.get("type", "AREA"), ["AREA", "POINT", "SUN", "SPOT"], path + ".type", errors),
                    "location": val_vec3(c.get("location"), path + ".location", errors, -1000.0, 1000.0),
                    "target": val_vec3(c.get("target", [0, 0, 0]), path + ".target", errors, -1000.0, 1000.0),
                    "energy": val_float(c.get("energy", 500.0), path + ".energy", errors, 0.0, 1000000.0),
                    "color": val_color(c.get("color", "#FFFFFF"), path + ".color", errors),
                    "size": val_float(c.get("size", 2.0), path + ".size", errors, 0.0, 100.0)})
    return out


def _v_environment(e, errors):
    out = {"background_color": [0.85, 0.88, 0.92], "strength": 1.0,
           "floor": {"enabled": False, "z": 0.0, "size": 12.0, "color": [0.95, 0.96, 0.97], "roughness": 0.8}}
    if e is None: return out
    if not isinstance(e, dict):
        _err(errors, "environment", "must be an object"); return out
    check_unknown(e, {"background_color", "strength", "floor"}, "environment", errors)
    if "background_color" in e: out["background_color"] = val_color(e["background_color"], "environment.background_color", errors)
    if "strength" in e: out["strength"] = val_float(e["strength"], "environment.strength", errors, 0.0, 100.0)
    f = e.get("floor", {})
    if isinstance(f, dict):
        check_unknown(f, {"enabled", "z", "size", "color", "roughness"}, "environment.floor", errors)
        if "enabled" in f: out["floor"]["enabled"] = val_bool(f["enabled"], "environment.floor.enabled", errors)
        if "z" in f: out["floor"]["z"] = val_float(f["z"], "environment.floor.z", errors, -1000.0, 1000.0)
        if "size" in f: out["floor"]["size"] = val_float(f["size"], "environment.floor.size", errors, 0.1, 1000.0)
        if "color" in f: out["floor"]["color"] = val_color(f["color"], "environment.floor.color", errors)
        if "roughness" in f: out["floor"]["roughness"] = val_float(f["roughness"], "environment.floor.roughness", errors, 0.0, 1.0)
    else:
        _err(errors, "environment.floor", "must be an object")
    return out


def validate_spec(spec):
    errors = []
    if not isinstance(spec, dict):
        raise SpecError(["spec: must be a JSON object"])
    check_unknown(spec, TOP_KEYS, "spec", errors)
    ver = spec.get("schema_version", SCHEMA_VERSION)
    if not (isinstance(ver, str) and ver.split(".")[0] == SCHEMA_VERSION.split(".")[0]):
        _err(errors, "spec.schema_version", "unsupported (this generator supports %s.x)" % SCHEMA_VERSION.split(".")[0])
    out = {"schema_version": SCHEMA_VERSION}
    out["concept"] = _v_concept(spec.get("concept"), errors)
    out["settings"] = _v_settings(spec.get("settings"), errors)
    out["metadata"] = val_json(spec.get("metadata", {}), "metadata", errors)
    if errors: raise SpecError(errors)
    out["materials"] = _v_materials(spec.get("materials", []), errors)
    out["collections"] = _v_collections(spec.get("collections", []), out["concept"], errors)
    if errors: raise SpecError(errors)
    mat_ids = set(m["id"] for m in out["materials"])
    coll_ids = set(c["id"] for c in out["collections"])
    out["components"] = _v_components(spec.get("components"), mat_ids, coll_ids, out["collections"][0]["id"], errors)
    if errors: raise SpecError(errors)
    comp_ids = set(c["id"] for c in out["components"])
    out["labels"] = _v_labels(spec.get("labels"), comp_ids, mat_ids, errors)
    out["animations"] = _v_animations(spec.get("animations"), comp_ids, errors)
    out["cameras"] = _v_cameras(spec.get("cameras"), errors)
    out["lighting"] = _v_lighting(spec.get("lighting"), errors)
    out["environment"] = _v_environment(spec.get("environment"), errors)
    if errors: raise SpecError(errors)
    return out


# ============================================================================
# 5. Blender build pipeline
# ============================================================================
class Build(object):
    pass


def prepare_scene(mode, title):
    if mode == "factory_empty":
        bpy.ops.wm.read_factory_settings(use_empty=True)
        scene = bpy.context.scene
        scene.name = title
    elif mode == "new_scene":
        scene = bpy.data.scenes.new(title)
        try:
            bpy.context.window.scene = scene
        except Exception:
            pass
    else:
        scene = bpy.context.scene
    scene.unit_settings.system = 'METRIC'
    scene.unit_settings.scale_length = 1.0
    return scene


def _set_input(node, name, value):
    inp = node.inputs.get(name)
    if inp is not None:
        inp.default_value = value


def create_pbr_material(name, color_srgb, metallic, roughness, emission=None, emission_strength=0.0):
    mat = bpy.data.materials.new(name)
    try:
        mat.use_nodes = True
    except Exception:
        pass
    nt = mat.node_tree
    bsdf = next((n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED'), None)
    if bsdf is None:
        nt.nodes.clear()
        bsdf = nt.nodes.new('ShaderNodeBsdfPrincipled')
        outn = nt.nodes.new('ShaderNodeOutputMaterial')
        nt.links.new(bsdf.outputs["BSDF"], outn.inputs["Surface"])
    col = tuple(srgb_to_linear(c) for c in color_srgb) + (1.0,)
    _set_input(bsdf, "Base Color", col)
    _set_input(bsdf, "Metallic", metallic)
    _set_input(bsdf, "Roughness", roughness)
    if emission is not None and emission_strength > 0:
        _set_input(bsdf, "Emission Color", tuple(srgb_to_linear(c) for c in emission) + (1.0,))
        _set_input(bsdf, "Emission Strength", emission_strength)
    mat.diffuse_color = col
    mat.metallic = metallic
    mat.roughness = roughness
    return mat


def build_mesh_datablock(name, md, sharp_deg):
    bm = bmesh.new()
    verts = [bm.verts.new(v) for v in md.verts]
    bm.verts.ensure_lookup_table()
    for f in md.faces:
        try:
            bm.faces.new([verts[i] for i in f])
        except ValueError:
            pass
    bm.normal_update()
    bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
    loose = [v for v in bm.verts if not v.link_faces]
    if loose:
        bmesh.ops.delete(bm, geom=loose, context='VERTS')
    non_manifold = sum(1 for e in bm.edges if not e.is_manifold)
    volume = bm.calc_volume(signed=True)
    if volume < 0:
        bmesh.ops.reverse_faces(bm, faces=list(bm.faces))
        volume = -volume
    bm.normal_update()
    thr = math.radians(sharp_deg)
    sharp = [e for e in bm.edges if e.is_manifold and e.calc_face_angle(0.0) > thr]
    if sharp:
        bmesh.ops.split_edges(bm, edges=sharp)
    for f in bm.faces:
        f.smooth = True
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    mesh.calc_loop_triangles()
    return mesh, {"vertices": len(mesh.vertices), "triangles": len(mesh.loop_triangles),
                  "non_manifold_edges": non_manifold, "volume": round(volume, 6), "loose_vertices_removed": len(loose)}


def point_at(obj, target):
    d = Vector(target) - obj.location
    obj.rotation_euler = d.to_track_quat('-Z', 'Y').to_euler()


def build_collections(B):
    B.collections = {}
    for c in B.spec["collections"]:
        coll = bpy.data.collections.new(c["name"])
        parent = B.collections[c["parent"]] if c["parent"] else B.scene.collection
        parent.children.link(coll)
        B.collections[c["id"]] = coll


def build_materials(B):
    B.materials = {}
    for m in B.spec["materials"]:
        mat = create_pbr_material(m["name"], m["base_color"], m["metallic"], m["roughness"], m["emission_color"], m["emission_strength"])
        mat["p2l_material_id"] = m["id"]
        B.materials[m["id"]] = mat


def build_components(B):
    B.objects, B.metrics, B.comp = {}, {}, {}
    ctx = {"segments": B.spec["settings"]["circle_segments"]}
    total = 0
    for c in B.spec["components"]:
        g = c["geometry"]
        reg = BUILDERS[g["type"]]
        rot = Euler([math.radians(a) for a in c["rotation_deg"]], 'XYZ')
        sc = c["scale"]
        shift = Vector((0.0, 0.0, 0.0))
        if reg["kind"] == "empty":
            obj = bpy.data.objects.new(c["name"], None)
            obj.empty_display_type = g["params"]["display"]
            obj.empty_display_size = g["params"]["size"]
            metrics = {"vertices": 0, "triangles": 0, "non_manifold_edges": 0, "volume": 0.0, "loose_vertices_removed": 0}
        else:
            md = reg["fn"](g["params"], ctx)
            po = c["pivot_offset"]
            if any(abs(x) > 1e-12 for x in po):
                md.translate((-po[0], -po[1], -po[2]))
                shift = rot.to_matrix() @ Vector((po[0] * sc[0], po[1] * sc[1], po[2] * sc[2]))
            mesh, metrics = build_mesh_datablock(c["name"] + "_mesh", md, B.spec["settings"]["sharp_angle_deg"])
            total += metrics["vertices"]
            if total > LIMITS["max_total_vertices"]:
                raise SpecError(["resource limit: more than %d vertices" % LIMITS["max_total_vertices"]])
            mesh.materials.append(B.materials[c["material"]])
            obj = bpy.data.objects.new(c["name"], mesh)
        obj.rotation_mode = 'XYZ'
        obj.rotation_euler = rot
        obj.scale = sc
        obj.location = Vector(c["position"]) + shift
        B.collections[c["collection"]].objects.link(obj)
        if c["parent"]:
            obj.parent = B.objects[c["parent"]]
        obj["p2l_part_id"] = c["id"]
        obj["p2l_type"] = c["type"]
        obj["p2l_role"] = c["role"]
        obj["p2l_geometry"] = g["type"]
        obj["p2l_concept"] = B.spec["concept"]["id"]
        if c.get("material"): obj["p2l_material"] = c["material"]
        if c["metadata"]: obj["p2l_meta"] = json.dumps(c["metadata"], separators=(",", ":"))
        B.objects[c["id"]] = obj
        B.metrics[c["id"]] = metrics
        B.comp[c["id"]] = c
        B.export_objects.append(obj)
    bpy.context.view_layer.update()


def build_animations(B):
    B.anim_info = []
    fps = B.spec["settings"]["animation"]["fps"]
    B.scene.render.fps = fps
    frame_end = 1
    prefs = bpy.context.preferences.edit
    for a in B.spec["animations"]:
        obj = B.objects[a["target"]]
        idx = {"X": 0, "Y": 1, "Z": 2}[a["axis"]]
        frames = max(12, int(round(60.0 / a["rpm"] * fps)))
        divs = [d for d in range(4, min(frames, 36) + 1) if frames % d == 0]
        if divs:
            steps = max(divs)
        else:
            frames = int(math.ceil(frames / 12.0)) * 12
            steps = 12
        base = list(obj.rotation_euler)
        old = prefs.keyframe_new_interpolation_type
        prefs.keyframe_new_interpolation_type = 'LINEAR'
        try:
            for k in range(steps + 1):
                e = list(base)
                e[idx] = base[idx] + a["direction"] * 2.0 * math.pi * k / steps
                obj.rotation_euler = e
                obj.keyframe_insert(data_path="rotation_euler", index=idx, frame=int(round(frames * k / steps)))
        finally:
            prefs.keyframe_new_interpolation_type = old
            obj.rotation_euler = base
        obj.animation_data.action.name = a["name"]
        obj["p2l_rotation_axis"] = [1.0 if i == idx else 0.0 for i in range(3)]
        obj["p2l_rotation_sign"] = float(a["direction"])
        frame_end = max(frame_end, frames)
        B.anim_info.append({"spec": a, "frames": frames, "keyframe_steps": steps, "fps": fps})
    B.scene.frame_start = 0
    B.scene.frame_end = frame_end
    B.scene.frame_set(0)


def make_text_mesh(B, name, text, size, align, extrude):
    curve = bpy.data.curves.new(name + "_curve", 'FONT')
    curve.body = text
    curve.size = size
    curve.align_x = align
    curve.extrude = extrude
    tmp = bpy.data.objects.new(name + "_tmp", curve)
    B.scene.collection.objects.link(tmp)
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    mesh = bpy.data.meshes.new_from_object(tmp.evaluated_get(dg), depsgraph=dg)
    mesh.name = name + "_mesh"
    B.scene.collection.objects.unlink(tmp)
    bpy.data.objects.remove(tmp)
    bpy.data.curves.remove(curve)
    return mesh


def build_labels(B):
    B.label_info, B.label_mesh_objects = [], []
    L = B.spec["labels"]
    if not L["enabled"] or not L["items"]:
        return
    coll = B.collections.get("labels") or B.collections[B.spec["components"][0]["collection"]]
    parent = B.objects.get(L["parent"]) if L["parent"] else next((o for c, o in B.objects.items() if B.comp[c]["type"] == "root"), None)
    group = bpy.data.objects.new(L["group_name"], None)
    group.empty_display_type = 'PLAIN_AXES'
    group.empty_display_size = 0.1
    coll.objects.link(group)
    if parent: group.parent = parent
    group["p2l_part_id"] = "labels_group"; group["p2l_type"] = "label_group"; group["p2l_role"] = "decor"
    B.export_objects.append(group)
    B.labels_group = group
    cam = next((c for c in B.spec["cameras"] if c["active"]), B.spec["cameras"][0] if B.spec["cameras"] else None)
    ctx = {"segments": 24}
    for it in L["items"]:
        anchor = bpy.data.objects.new("LBL_" + it["id"], None)
        anchor.empty_display_type = 'SPHERE'
        anchor.empty_display_size = 0.02
        anchor.location = it["position"]
        coll.objects.link(anchor)
        anchor.parent = group
        anchor["p2l_part_id"] = "label_" + it["id"]; anchor["p2l_type"] = "label"; anchor["p2l_role"] = "decor"
        anchor["p2l_label_text"] = it["text"]; anchor["p2l_target_part_id"] = it["target"]
        B.export_objects.append(anchor)
        entry = {"id": it["id"], "object_name": anchor.name, "text": it["text"], "target_part_id": it["target"],
                 "position_blender": list(it["position"]), "target_point_blender": it["target_point"], "mesh_objects": []}
        if L["mesh"]:
            mesh = make_text_mesh(B, "LBLTXT_" + it["id"], it["text"], L["text_size"], it["align"], L["extrude"])
            if L["material"]: mesh.materials.append(B.materials[L["material"]])
            tobj = bpy.data.objects.new("LBLTXT_" + it["id"], mesh)
            yaw = 0.0
            if cam:
                dx, dy = cam["location"][0] - it["position"][0], cam["location"][1] - it["position"][1]
                yaw = math.atan2(dx, -dy)
            tobj.rotation_euler = (math.radians(90.0), 0.0, yaw)
            coll.objects.link(tobj)
            tobj.parent = anchor
            tobj["p2l_type"] = "label_text"
            B.label_mesh_objects.append(tobj); entry["mesh_objects"].append(tobj.name)
            if it["target_point"] is not None:
                md = build_rod({"start": list(it["position"]), "end": list(it["target_point"]), "radius": L["line_radius"], "segments": 0}, ctx)
                lmesh, _ = build_mesh_datablock("LBLLINE_" + it["id"] + "_mesh", md, 35.0)
                if L["line_material"]: lmesh.materials.append(B.materials[L["line_material"]])
                lobj = bpy.data.objects.new("LBLLINE_" + it["id"], lmesh)
                coll.objects.link(lobj)
                lobj.parent = group
                lobj["p2l_type"] = "label_leader"
                B.label_mesh_objects.append(lobj); entry["mesh_objects"].append(lobj.name)
        B.label_info.append(entry)
    bpy.context.view_layer.update()


def build_studio(B):
    spec = B.spec
    coll = B.collections.get("studio") or B.collections[spec["components"][0]["collection"]]
    B.studio = {"cameras": [], "lights": []}
    for c in spec["cameras"]:
        cd = bpy.data.cameras.new(c["name"])
        cd.type = c["type"]
        cd.lens = c["lens"]
        cd.ortho_scale = c["ortho_scale"]
        cd.clip_start = 0.05
        cd.clip_end = 200.0
        co = bpy.data.objects.new(c["name"], cd)
        co.location = c["location"]
        coll.objects.link(co)
        point_at(co, c["target"])
        B.studio["cameras"].append(co.name)
        if c["active"] or B.scene.camera is None:
            B.scene.camera = co
    for l in spec["lighting"]:
        ld = bpy.data.lights.new(l["name"], l["type"])
        ld.energy = l["energy"]
        ld.color = l["color"]
        if l["type"] == "AREA": ld.size = l["size"]
        elif l["type"] in ("POINT", "SPOT"): ld.shadow_soft_size = l["size"]
        lo = bpy.data.objects.new(l["name"], ld)
        lo.location = l["location"]
        coll.objects.link(lo)
        point_at(lo, l["target"])
        B.studio["lights"].append(lo.name)
    env = spec["environment"]
    world = bpy.data.worlds.new("Studio_World")
    try:
        world.use_nodes = True
    except Exception:
        pass
    nt = world.node_tree
    if nt is not None:
        bg = next((n for n in nt.nodes if n.type == 'BACKGROUND'), None)
        if bg is None:
            bg = nt.nodes.new('ShaderNodeBackground')
            outn = next((n for n in nt.nodes if n.type == 'OUTPUT_WORLD'), None) or nt.nodes.new('ShaderNodeOutputWorld')
            nt.links.new(bg.outputs["Background"], outn.inputs["Surface"])
        _set_input(bg, "Color", tuple(srgb_to_linear(c) for c in env["background_color"]) + (1.0,))
        _set_input(bg, "Strength", env["strength"])
    B.scene.world = world
    f = env["floor"]
    if f["enabled"]:
        md = build_box({"size": [f["size"], f["size"], 0.02]}, {})
        md.translate((0.0, 0.0, f["z"] - 0.01))
        mesh, _ = build_mesh_datablock("Studio_Floor_mesh", md, 35.0)
        mesh.materials.append(create_pbr_material("MAT_Studio_Floor", f["color"], 0.0, f["roughness"]))
        fo = bpy.data.objects.new("Studio_Floor", mesh)
        coll.objects.link(fo)
        B.studio["floor"] = fo.name
    vt = B.scene.view_settings
    for name in ("Khronos PBR Neutral", "AgX", "Standard"):
        try:
            vt.view_transform = name
            break
        except TypeError:
            continue
    r = B.scene.render
    r.resolution_x = B.spec["settings"]["render"]["width"]
    r.resolution_y = B.spec["settings"]["render"]["height"]
    r.resolution_percentage = 100
    r.image_settings.file_format = 'PNG'
    try:
        r.engine = 'BLENDER_EEVEE'
    except TypeError:
        pass
    try:
        B.scene.eevee.taa_render_samples = B.spec["settings"]["render"]["samples"]
    except Exception:
        pass


# ============================================================================
# 6. Export, GLB inspection, manifest
# ============================================================================
def export_glb(B, path):
    for o in list(bpy.context.view_layer.objects):
        o.select_set(False)
    objs = list(B.export_objects)
    if B.spec["settings"]["export"]["include_label_meshes"]:
        objs += B.label_mesh_objects
    cl = B.spec["settings"]["export"]["include_cameras_lights"]
    if cl:
        objs += [bpy.data.objects[n] for n in B.studio["cameras"] + B.studio["lights"]]
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]
    B.scene.frame_set(0)
    kw = {"filepath": path, "export_format": 'GLB', "use_selection": True, "export_apply": True, "export_extras": True,
          "export_yup": True, "export_cameras": cl, "export_lights": cl, "export_materials": 'EXPORT',
          "export_normals": True, "export_animations": bool(B.spec["settings"]["export"]["animations"] and B.spec["animations"]),
          "export_animation_mode": 'ACTIONS', "check_existing": False}
    allowed = set(bpy.ops.export_scene.gltf.get_rna_type().properties.keys())
    dropped = [k for k in kw if k not in allowed]
    if dropped:
        log("glTF exporter options not available in this Blender, skipped: %s" % dropped)
    bpy.ops.export_scene.gltf(**{k: v for k, v in kw.items() if k in allowed})
    B.exported = objs


def inspect_glb(path, expected):
    with open(path, "rb") as f:
        magic, ver, total = struct.unpack("<4sII", f.read(12))
        if magic != b"glTF":
            raise RuntimeError("exported file is not a GLB")
        clen, ctype = struct.unpack("<II", f.read(8))
        j = json.loads(f.read(clen).decode("utf-8"))
    nodes = j.get("nodes", [])
    parent_of = {}
    for i, n in enumerate(nodes):
        for ch in n.get("children", []):
            parent_of[ch] = i
    found = {n.get("name"): (nodes[parent_of[i]].get("name") if i in parent_of else None) for i, n in enumerate(nodes)}
    accessors = j.get("accessors", [])
    anims = []
    for a in j.get("animations", []):
        dur, chans = 0.0, []
        for ch in a.get("channels", []):
            acc = accessors[a["samplers"][ch["sampler"]]["input"]]
            if acc.get("max"): dur = max(dur, acc["max"][0])
            chans.append({"node": nodes[ch["target"]["node"]].get("name"), "path": ch["target"]["path"]})
        anims.append({"name": a.get("name"), "duration_s": round(dur, 4), "channels": chans})
    return {"glb_version": ver, "size_bytes": os.path.getsize(path), "node_count": len(nodes),
            "mesh_count": len(j.get("meshes", [])), "material_count": len(j.get("materials", [])),
            "camera_count": len(j.get("cameras", [])), "light_nodes": len(j.get("extensions", {}).get("KHR_lights_punctual", {}).get("lights", [])),
            "nodes_with_extras": sum(1 for n in nodes if "extras" in n),
            "missing_nodes": sorted(k for k in expected if k not in found),
            "wrong_parent": sorted(k for k, p in expected.items() if k in found and found[k] != p),
            "animations": anims}


def to_gltf(p):
    return [p[0], p[2], -p[1]]


def _r(v, nd=6):
    return [round(float(x), nd) + 0.0 for x in v]


def _bbox(points_blender):
    if not points_blender: return None
    def mm(pts):
        mn = [min(p[i] for p in pts) for i in range(3)]
        mx = [max(p[i] for p in pts) for i in range(3)]
        return {"min": _r(mn), "max": _r(mx), "center": _r([(a + b) / 2 for a, b in zip(mn, mx)]), "size": _r([b - a for a, b in zip(mn, mx)])}
    return {"blender": mm(points_blender), "gltf": mm([to_gltf(p) for p in points_blender])}


def _world_corners(obj):
    if obj.type != 'MESH': return []
    return [tuple(obj.matrix_world @ Vector(c)) for c in obj.bound_box]


def _descendant_corners(obj):
    pts = _world_corners(obj)
    for ch in obj.children:
        pts += _descendant_corners(ch)
    return pts


def build_manifest(B, files, glb, validation):
    spec = B.spec
    comps = []
    anim_targets = {a["spec"]["target"]: a for a in B.anim_info}
    children = {}
    for c in spec["components"]:
        children.setdefault(c["parent"], []).append(c["id"])
    B.scene.frame_set(0)
    bpy.context.view_layer.update()
    for c in spec["components"]:
        obj = B.objects[c["id"]]
        mw = obj.matrix_world
        pw = tuple(mw.translation)
        local_pts = [tuple(Vector(p)) for p in obj.bound_box] if obj.type == 'MESH' else []
        pivot = {"object_origin_is_pivot": True, "local_origin_offset_from_geometry_authoring": list(c["pivot_offset"]),
                 "world_position_blender": _r(pw), "world_position_gltf": _r(to_gltf(pw)),
                 "position_in_parent_blender": _r(obj.location)}
        entry = {"id": c["id"], "object_name": obj.name, "gltf_node_name": obj.name, "component_type": c["type"],
                 "geometry_type": c["geometry"]["type"], "geometry_params": c["geometry"]["params"], "role": c["role"],
                 "description": c["description"], "material": c.get("material"),
                 "collection": next((k for k, v in B.collections.items() if obj.name in v.objects), None),
                 "parent_id": c["parent"], "parent_object": B.objects[c["parent"]].name if c["parent"] else None,
                 "children_ids": children.get(c["id"], []),
                 "transform_in_parent": {"position": _r(obj.location), "rotation_euler_deg": _r([math.degrees(a) for a in obj.rotation_euler]), "scale": _r(obj.scale)},
                 "pivot": pivot,
                 "bounding_box": {"local_object_space_blender": _bbox(local_pts), "world_blender_and_gltf": _bbox(_world_corners(obj)),
                                  "world_including_descendants": _bbox(_descendant_corners(obj))},
                 "mesh_stats": B.metrics[c["id"]], "tags": c["tags"], "metadata": c["metadata"], "exported_to_glb": True}
        if c["id"] in anim_targets:
            a = anim_targets[c["id"]]["spec"]
            ax = {"X": (1.0, 0.0, 0.0), "Y": (0.0, 1.0, 0.0), "Z": (0.0, 0.0, 1.0)}[a["axis"]]
            wax = (mw.to_3x3() @ Vector(ax)).normalized()
            pivot["is_animation_pivot"] = True
            pivot["rotation_axis_local"] = list(ax)
            pivot["rotation_axis_world_blender"] = _r(wax)
            pivot["rotation_axis_world_gltf"] = _r(to_gltf(wax))
        comps.append(entry)
    cmap = {c["id"]: c for c in comps}

    def tree(cid):
        return {"id": cid, "object_name": cmap[cid]["object_name"], "children": [tree(x) for x in cmap[cid]["children_ids"]]}
    hierarchy = [tree(cid) for cid in children.get(None, [])]
    anims = []
    for ai in B.anim_info:
        a = ai["spec"]
        tgt = B.objects[a["target"]]
        dur = ai["frames"] / float(ai["fps"])
        axis_l = {"X": [1, 0, 0], "Y": [0, 1, 0], "Z": [0, 0, 1]}[a["axis"]]
        anims.append({"id": a["id"], "clip_name": a["name"], "type": a["type"], "target_part_id": a["target"], "target_object": tgt.name,
                      "axis_local": axis_l, "axis_world_gltf": cmap[a["target"]]["pivot"]["rotation_axis_world_gltf"],
                      "pivot_world_gltf": cmap[a["target"]]["pivot"]["world_position_gltf"],
                      "direction": a["direction"], "requested_rpm": a["rpm"], "actual_rpm": round(60.0 / dur, 4),
                      "angular_velocity_rad_s": round(a["direction"] * 2 * math.pi / dur, 6), "loop": a["loop"],
                      "duration_s": round(dur, 4), "fps": ai["fps"], "frame_start": 0, "frame_end": ai["frames"],
                      "keyframes_per_revolution": ai["keyframe_steps"], "interpolation": "LINEAR", "clip_exported_to_glb": a["export_clip"],
                      "r3f": {"node": tgt.name, "property": "rotation." + a["axis"].lower(), "unit": "radians", "sign": a["direction"],
                              "note": "Rotation about this local axis is identical in Blender and glTF (X stays X; Blender Z-up -> glTF Y-up)."},
                      "description": a["description"], "metadata": a["metadata"]})
    mats = [{"id": m["id"], "name": B.materials[m["id"]].name, "base_color_srgb": _r(m["base_color"]), "metallic": m["metallic"], "roughness": m["roughness"]} for m in spec["materials"]]
    cols = [{"id": c["id"], "name": B.collections[c["id"]].name, "parent": c["parent"], "objects": [o.name for o in B.collections[c["id"]].objects]} for c in spec["collections"]]
    return {"manifest_version": "1.0",
            "generator": {"name": GENERATOR_NAME, "version": GENERATOR_VERSION, "blender_version": bpy.app.version_string, "created_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())},
            "concept": spec["concept"],
            "coordinate_system": {"blender": "right-handed, Z-up, units = metres", "gltf": "right-handed, Y-up; (x,y,z)_blender -> (x,z,-y)_gltf",
                                  "front_view": "Blender -Y == glTF +Z (default R3F camera looks at the front)", "shaft_axis": "X in both"},
            "files": files, "root_ids": children.get(None, []), "components": comps, "hierarchy": hierarchy, "collections": cols, "materials": mats,
            "labels": B.label_info, "animations": anims, "studio": B.studio, "glb": glb, "validation": validation,
            "stats": {"component_count": len(comps), "total_vertices": sum(c["mesh_stats"]["vertices"] for c in comps), "total_triangles": sum(c["mesh_stats"]["triangles"] for c in comps)},
            "metadata": spec["metadata"]}


def render_preview(B, path):
    B.scene.render.filepath = path
    B.scene.render.image_settings.file_format = 'PNG'
    bpy.ops.render.render(write_still=True)
    return os.path.exists(path)


# ============================================================================
# 7. Public API + CLI
# ============================================================================
def generate(spec, outdir, name=None, render=False, scene_mode="factory_empty"):
    if bpy is None:
        raise RuntimeError("generate() must run inside Blender")
    t0 = time.time()
    spec = validate_spec(spec)
    name = name or spec["concept"]["id"]
    if not NAME_RE.match(name):
        raise SpecError(["name: invalid file stem '%s'" % name])
    outdir = os.path.abspath(outdir)
    os.makedirs(outdir, exist_ok=True)
    P_ = {k: os.path.join(outdir, name + e) for k, e in (("glb", ".glb"), ("blend", ".blend"), ("manifest", "_manifest.json"), ("preview", "_preview.png"))}
    B = Build()
    B.spec = spec
    B.export_objects = []
    B.scene = prepare_scene(scene_mode, spec["concept"]["title"])
    build_collections(B); build_materials(B); build_components(B); build_animations(B)
    build_studio(B); build_labels(B)
    export_glb(B, P_["glb"])
    expected = {}
    for o in B.exported:
        expected[o.name] = o.parent.name if (o.parent is not None and o.parent in B.exported) else None
    glb = inspect_glb(P_["glb"], expected)
    glb["sha256"] = hashlib.sha256(open(P_["glb"], "rb").read()).hexdigest()
    mets = B.metrics
    validation = {"all_meshes_closed_manifold": all(m["non_manifold_edges"] == 0 for m in mets.values()),
                  "all_volumes_positive": all(m["volume"] >= 0 for m in mets.values()),
                  "glb_missing_nodes": glb["missing_nodes"], "glb_wrong_parent": glb["wrong_parent"],
                  "glb_animation_clips": [a["name"] for a in glb["animations"]], "glb_camera_count": glb["camera_count"],
                  "ok": (not glb["missing_nodes"]) and (not glb["wrong_parent"]) and all(m["non_manifold_edges"] == 0 for m in mets.values())}
    files = {"glb": os.path.basename(P_["glb"]), "blend": os.path.basename(P_["blend"]), "manifest": os.path.basename(P_["manifest"]), "preview": None}
    B.scene.frame_set(0)
    bpy.ops.wm.save_as_mainfile(filepath=P_["blend"], compress=False, check_existing=False)
    manifest = build_manifest(B, files, glb, validation)
    def dump():
        with open(P_["manifest"], "w", encoding="utf-8", newline="\n") as f:
            json.dump(manifest, f, indent=2)
    dump()
    if render:
        try:
            if render_preview(B, P_["preview"]):
                manifest["files"]["preview"] = os.path.basename(P_["preview"])
                dump()
        except Exception as e:
            log("preview render failed: %s" % e)
    log("done in %.1fs: %d components, %d verts" % (time.time() - t0, manifest["stats"]["component_count"], manifest["stats"]["total_vertices"]))
    return manifest


def generate_from_file(spec_path, outdir, **kw):
    if os.path.getsize(spec_path) > LIMITS["max_spec_bytes"]:
        raise SpecError(["spec file larger than %d bytes" % LIMITS["max_spec_bytes"]])
    with open(spec_path, "r", encoding="utf-8") as f:
        spec = json.load(f)
    return generate(spec, outdir, **kw)


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    ap = argparse.ArgumentParser(prog="blender_generator.py")
    ap.add_argument("--spec"); ap.add_argument("--outdir", default="."); ap.add_argument("--name")
    ap.add_argument("--render", action="store_true"); ap.add_argument("--validate-only", action="store_true")
    ap.add_argument("--list-builders", action="store_true")
    a = ap.parse_args(argv)
    try:
        if a.list_builders:
            print(json.dumps(describe_builders(), indent=2)); return 0
        if not a.spec:
            ap.error("--spec is required")
        if os.path.getsize(a.spec) > LIMITS["max_spec_bytes"]:
            raise SpecError(["spec file too large"])
        with open(a.spec, "r", encoding="utf-8") as f:
            spec = json.load(f)
        if a.validate_only:
            validate_spec(spec); log("spec is valid"); return 0
        m = generate(spec, a.outdir, name=a.name, render=a.render)
        print("[P2L] RESULT " + json.dumps({"ok": m["validation"]["ok"], "files": m["files"], "stats": m["stats"]}))
        return 0 if m["validation"]["ok"] else 3
    except SpecError as e:
        for msg in e.errors:
            print("[P2L][ERROR] " + msg)
        return 2
    except Exception:
        import traceback
        traceback.print_exc()
        print("[P2L][ERROR] unexpected failure")
        return 1


if __name__ == "__main__":
    code = main()
    if code:
        sys.exit(code)
