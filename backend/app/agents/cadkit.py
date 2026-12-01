"""Geometry toolkit that AI-written build() code runs against (see sandbox.py).

Everything is in teaching units, Y up, +Z toward the student. Every function returns a closed solid
(a manifold3d Manifold), so the result is watertight by construction. Only manifold3d, numpy and math
are imported here: this file is loaded by the sandbox subprocess.
"""
from __future__ import annotations

import math

import numpy as np
from manifold3d import CrossSection, Manifold, OpType

SEG = 40
Vec = tuple


def _axis_rot(axis: str):
    """Rotation (degrees) that turns a solid built along +Z so that it lies along the given axis."""
    return {
        "z": (0, 0, 0),
        "-z": (180, 0, 0),
        "y": (-90, 0, 0),
        "-y": (90, 0, 0),
        "x": (0, 90, 0),
        "-x": (0, -90, 0),
    }[axis]


def _place(s: Manifold, axis: str, at) -> Manifold:
    return s.rotate(_axis_rot(axis)).translate(tuple(float(v) for v in at))


# ---------------------------------------------------------------- transforms and booleans
def move(s: Manifold, x: float = 0, y: float = 0, z: float = 0) -> Manifold:
    return s.translate((x, y, z))


def rotate(s: Manifold, rx: float = 0, ry: float = 0, rz: float = 0) -> Manifold:
    """Rotate by degrees about x, then y, then z."""
    return s.rotate((rx, ry, rz))


def scale(s: Manifold, sx: float = 1, sy: float | None = None, sz: float | None = None) -> Manifold:
    return s.scale((sx, sx if sy is None else sy, sx if sz is None else sz))


def union(*items) -> Manifold:
    flat = [i for g in items for i in (g if isinstance(g, (list, tuple)) else [g])]
    return Manifold.batch_boolean(flat, OpType.Add)


def subtract(a: Manifold, *cut) -> Manifold:
    flat = [i for g in cut for i in (g if isinstance(g, (list, tuple)) else [g])]
    return Manifold.batch_boolean([a, *flat], OpType.Subtract)


def intersect(a: Manifold, b: Manifold) -> Manifold:
    return a ^ b


def hull(*items) -> Manifold:
    """Convex envelope of solids: blends shapes into smooth, rounded forms."""
    flat = [i for g in items for i in (g if isinstance(g, (list, tuple)) else [g])]
    return Manifold.batch_hull(flat)


def mirror_x(s: Manifold) -> Manifold:
    """The solid plus its mirror image across the x = 0 plane (bilateral symmetry)."""
    return union(s, s.mirror((1, 0, 0)))


# ---------------------------------------------------------------- primitives
def ellipsoid(sx: float, sy: float, sz: float, at=(0, 0, 0)) -> Manifold:
    """Ellipsoid with FULL widths sx, sy, sz, centred at `at`."""
    return Manifold.sphere(0.5, SEG).scale((sx, sy, sz)).translate(tuple(at))


def sphere(d: float, at=(0, 0, 0)) -> Manifold:
    return ellipsoid(d, d, d, at)


def box(sx: float, sy: float, sz: float, at=(0, 0, 0)) -> Manifold:
    return Manifold.cube((sx, sy, sz), center=True).translate(tuple(at))


def rounded_box(sx: float, sy: float, sz: float, r: float, at=(0, 0, 0)) -> Manifold:
    r = max(0.01, min(r, sx / 2 - 1e-3, sy / 2 - 1e-3, sz / 2 - 1e-3))
    pts = [Manifold.sphere(r, 16).translate((a * (sx / 2 - r), b * (sy / 2 - r), c * (sz / 2 - r)))
           for a in (-1, 1) for b in (-1, 1) for c in (-1, 1)]
    return Manifold.batch_hull(pts).translate(tuple(at))


def cylinder(r: float, h: float, axis: str = "y", at=(0, 0, 0), r2: float | None = None) -> Manifold:
    """Cylinder (or cone/frustum when r2 is given) of height h along axis, centred at `at`. r is the radius at the negative end."""
    return _place(Manifold.cylinder(h, r, r if r2 is None else r2, SEG, center=True), axis, at)


def capsule(r: float, length: float, axis: str = "y", at=(0, 0, 0)) -> Manifold:
    """Rounded rod; length is the total length including both rounded ends."""
    half = max(0.0, length / 2 - r)
    body = Manifold.batch_hull([Manifold.sphere(r, 24).translate((0, 0, -half)), Manifold.sphere(r, 24).translate((0, 0, half))])
    return _place(body, axis, at)


def torus(R: float, r: float, axis: str = "y", at=(0, 0, 0)) -> Manifold:
    """Ring with major radius R and tube radius r, lying around the given axis."""
    ring = Manifold.revolve(CrossSection.circle(r, 20).translate((R, 0)), SEG)
    return _place(ring, axis, at)


def lathe(profile, axis: str = "y", at=(0, 0, 0)) -> Manifold:
    """Solid of revolution. profile = [(radius, height), ...] outline in order (radius >= 0); it is closed automatically.
    A bottle, a flask, a vase or a wheel hub is a short list of points."""
    pts = np.asarray([(max(0.0, float(r)), float(h)) for r, h in profile], dtype=np.float64)
    cs = CrossSection([pts if _area(pts) >= 0 else pts[::-1].copy()])
    return _place(Manifold.revolve(cs, SEG), axis, at)


def _area(p: np.ndarray) -> float:
    return 0.5 * float(np.sum(p[:, 0] * np.roll(p[:, 1], -1) - np.roll(p[:, 0], -1) * p[:, 1]))


def extrude_polygon(points, depth: float, at=(0, 0, 0)) -> Manifold:
    """2D outline [(x, y), ...] extruded along z, centred on `at`. Good for flat plates, wings, blades, arrows."""
    pts = np.asarray(points, dtype=np.float64)
    cs = CrossSection([pts if _area(pts) >= 0 else pts[::-1].copy()])
    return Manifold.extrude(cs, depth).translate((at[0], at[1], at[2] - depth / 2))


def _smooth_sections(sections, per: int = 4):
    """Catmull-Rom interpolation between the given sections, so a few sections give a rounded, not faceted, body."""
    rows = [[float(v) for v in s] + [0.0] * (5 - len(s)) for s in sections]
    if len(rows) < 3:
        return rows
    pts = np.array([rows[0]] + rows + [rows[-1]])
    out = []
    for i in range(1, len(pts) - 2):
        p0, p1, p2, p3 = pts[i - 1], pts[i], pts[i + 1], pts[i + 2]
        for t in np.linspace(0, 1, per, endpoint=False):
            out.append(0.5 * ((2 * p1) + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t ** 2 + (-p0 + 3 * p1 - 3 * p2 + p3) * t ** 3))
    out.append(pts[-2])
    return [list(r) for r in out]


def loft(sections, at=(0, 0, 0)) -> Manifold:
    """Smooth organic body from elliptical cross-sections stacked along Y: sections = [(y, width_x, depth_z), ...]
    (full widths, in increasing y). A heart chamber, a leaf, a bulb, a fish body is a few sections. Optional 4th/5th
    values (x_offset, z_offset) shift each section sideways."""
    discs = []
    for s in _smooth_sections(sections):
        y, wx, wz = float(s[0]), max(0.02, float(s[1])), max(0.02, float(s[2]))
        ox, oz = (float(s[3]) if len(s) > 3 else 0.0), (float(s[4]) if len(s) > 4 else 0.0)
        discs.append(Manifold.cylinder(0.02, 0.5, 0.5, SEG, center=True).rotate((90, 0, 0)).scale((wx, 1, wz)).translate((ox, y, oz)))
    parts = [Manifold.batch_hull([a, b]) for a, b in zip(discs, discs[1:])]
    return Manifold.batch_boolean(parts, OpType.Add).translate(tuple(at))


def tube(points, r, at=(0, 0, 0)) -> Manifold:
    """Round pipe through 3D points. r is one radius or a list with one radius per point (taper)."""
    pts = [np.asarray(p, dtype=np.float64) for p in points]
    radii = [float(r)] * len(pts) if np.isscalar(r) else [float(v) for v in r]
    segs = []
    for (a, ra), (b, rb) in zip(zip(pts, radii), zip(pts[1:], radii[1:])):
        segs.append(Manifold.batch_hull([Manifold.sphere(max(0.01, ra), 16).translate(tuple(a)),
                                          Manifold.sphere(max(0.01, rb), 16).translate(tuple(b))]))
    return Manifold.batch_boolean(segs, OpType.Add).translate(tuple(at))


def curve(p0, p1, p2, p3, n: int = 12):
    """Points along a cubic Bezier curve, to feed into tube()."""
    t = np.linspace(0, 1, n)[:, None]
    p0, p1, p2, p3 = (np.asarray(p, dtype=np.float64) for p in (p0, p1, p2, p3))
    return ((1 - t) ** 3 * p0 + 3 * (1 - t) ** 2 * t * p1 + 3 * (1 - t) * t ** 2 * p2 + t ** 3 * p3).tolist()


def helix(radius: float, pitch: float, turns: float, r: float, axis: str = "y", at=(0, 0, 0)) -> Manifold:
    """Coil spring or wire winding of tube radius r."""
    n = max(8, int(turns * 16))
    ang = np.linspace(0, turns * 2 * math.pi, n)
    pts = [(radius * math.cos(a), pitch * a / (2 * math.pi) - pitch * turns / 2, radius * math.sin(a)) for a in ang]
    return tube(pts, r).translate(tuple(at))


# ---------------------------------------------------------------- composite science parts
def test_tube(r: float, h: float, wall: float = 0.05, axis: str = "y", at=(0, 0, 0)) -> Manifold:
    """Hollow glass test tube or boiling tube with a smooth rounded U-shaped closed dome at -axis and curved open rim at +axis (use axis='-y' for inverted over water, axis='x' for horizontal)."""
    w = max(0.02, min(wall, r * 0.45))
    ri = max(0.015, r - w)
    hh = max(h / 2.0, r + w + 0.05)
    y_bot = -hh + r
    y_in_bot = -hh + w + ri
    profile: list[tuple[float, float]] = [(0.0, -hh)]
    for i in range(1, 9):
        a = (i / 8.0) * (math.pi / 2.0)
        profile.append((r * math.sin(a), y_bot + r * (1.0 - math.cos(a)) - r))
    # Smooth curved top rim lip
    profile.append((r, hh - w * 0.5))
    profile.append((r - w * 0.25, hh))
    profile.append((ri + w * 0.25, hh))
    profile.append((ri, hh - w * 0.5))
    profile.append((ri, y_in_bot))
    for i in range(1, 9):
        a = (i / 8.0) * (math.pi / 2.0)
        profile.append((ri * math.cos(a), y_in_bot - ri * math.sin(a)))
    profile.append((0.0, y_in_bot - ri))
    return _place_y(lathe(profile), axis, at)


def vessel(r: float, h: float, wall: float = 0.06, axis: str = "y", at=(0, 0, 0), open_top: bool = True, rounded: bool | None = None) -> Manifold:
    """Hollow glass container (beaker, trough, or rounded test/boiling tube) with one closed end and one open mouth along +axis (use '-y' for inverted open-bottom test tube, 'x' for horizontal open +x, '-x' for open -x)."""
    use_round = (open_top and h >= 2.5 * r) if rounded is None else rounded
    if use_round and open_top:
        return test_tube(r, h, wall=wall, axis=axis, at=at)
    outer = cylinder(r, h)
    inner = cylinder(max(0.01, r - wall), h, at=(0, wall, 0)) if open_top else cylinder(max(0.01, r - wall), h - 2 * wall)
    return _place_y(subtract(outer, inner), axis, at)


def liquid(r: float, h: float, fill: float = 0.7, wall: float = 0.06, axis: str = "y", at=(0, 0, 0)) -> Manifold:
    """Liquid that fills a vessel(r, h, wall) to `fill` (0..1) of its height. Use the same r, h, wall, axis, at as the vessel."""
    lh = max(0.02, (h - wall) * fill)
    return _place_y(cylinder(max(0.01, r - wall - 0.005), lh, at=(0, -h / 2 + wall + lh / 2, 0)), axis, at)


def flame(r: float = 0.14, h: float = 0.45, at=(0, 0, 0)) -> Manifold:
    """Sculpted teardrop Bunsen/spirit burner flame centred at `at` (base sits at at.y - h/2)."""
    pts = [
        (-h * 0.5, 0.02, 0.02),
        (-h * 0.25, r * 1.9, r * 1.9),
        (h * 0.05, r * 1.35, r * 1.35),
        (h * 0.35, r * 0.55, r * 0.55),
        (h * 0.5, 0.015, 0.015),
    ]
    return loft(pts, at=at)


def _place_y(s: Manifold, axis: str, at) -> Manifold:
    """Re-orient a solid built along Y to another axis, then move it."""
    rot = {
        "y": (0, 0, 0),
        "-y": (180, 0, 0),
        "z": (90, 0, 0),
        "-z": (-90, 0, 0),
        "x": (0, 0, -90),
        "-x": (0, 0, 90),
    }[axis]
    return s.rotate(rot).translate(tuple(float(v) for v in at))


def array_polar(s: Manifold, n: int, axis: str = "y") -> Manifold:
    """n copies of s spread evenly around an axis through the origin (gear teeth, petals, spokes)."""
    step = 360.0 / n
    rot = {"x": (1, 0, 0), "y": (0, 1, 0), "z": (0, 0, 1)}[axis]
    return union([s.rotate(tuple(step * i * c for c in rot)) for i in range(int(n))])


def array_linear(s: Manifold, n: int, dx: float = 0, dy: float = 0, dz: float = 0) -> Manifold:
    return union([s.translate((dx * i, dy * i, dz * i)) for i in range(int(n))])


NAMESPACE = {name: obj for name, obj in globals().items()
             if name in {"move", "rotate", "scale", "union", "subtract", "intersect", "hull", "mirror_x", "ellipsoid", "sphere", "box",
                         "rounded_box", "cylinder", "capsule", "torus", "lathe", "extrude_polygon", "loft", "tube", "curve", "helix",
                         "test_tube", "vessel", "liquid", "flame", "array_polar", "array_linear"}}

DOC = """Toolkit (all functions return solids; Y is up, +Z toward the student; sizes are teaching units, whole scene within x +/-2.5, y +/-1.8, z +/-1.5):
  ellipsoid(sx, sy, sz, at=(x,y,z))   FULL widths.            sphere(d, at)            box(sx, sy, sz, at)
  rounded_box(sx, sy, sz, r, at)      cylinder(r, h, axis='y', at, r2=None)  r2 makes a cone/frustum     capsule(r, length, axis, at)
  torus(R, r, axis, at)               lathe([(radius, height), ...], axis, at)  solid of revolution: bottle, flask, wheel hub, vase
  loft([(y, width_x, depth_z), ...], at)   smooth organic body from stacked elliptical sections: heart chamber, leaf, bulb, organ
  extrude_polygon([(x,y), ...], depth, at)  flat outline pushed through z: plates, blades, wings, arrows
  tube([(x,y,z), ...], r_or_list, at)  round pipe through 3D points (radius may taper); curve(p0,p1,p2,p3,n) gives Bezier points for tube
  helix(radius, pitch, turns, r, axis, at)   spring or coil
  test_tube(r, h, wall=0.05, axis, at)  smooth rounded U-bottom glass test/boiling tube (curved closed dome at -axis, open rim at +axis; use axis='x' for horizontal left->right, axis='-y' for inverted over water)
  vessel(r, h, wall=0.06, axis, at)    HOLLOW glass tube/beaker/trough (automatically uses rounded U-bottom when tall); NEVER orient diagram tubes along 'z'
  liquid(r, h, fill=0.7, wall, axis, at)  liquid inside a vessel(r,h,wall,axis,at)
  flame(r=0.14, h=0.45, at)          teardrop burner flame seated right on top of burner nozzle (at.y = nozzle_top_y + h/2)
  union(a, b, ...)  subtract(a, b, ...)  intersect(a, b)  hull(a, b, ...)  move(s,x,y,z)  rotate(s,rx,ry,rz in degrees)  scale(s,sx,sy,sz)
  mirror_x(s) adds the mirror image across x=0;  array_polar(s, n, axis)  array_linear(s, n, dx, dy, dz)
  np (numpy) and math are available. No imports."""
