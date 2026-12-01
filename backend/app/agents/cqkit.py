"""Bounded CadQuery operations loaded only by the isolated CAD worker."""
import cadquery as cq
import numpy as np


def cq_block(width, height, depth):
    return cq.Workplane("XY").box(width, height, depth).val()


def cq_round(radius, height):
    return cq.Solid.makeCylinder(radius, height, (0, -height / 2, 0), (0, 1, 0))


def cq_bore(body, radius, depth, face="top", x=0, z=0):
    """Cut a vertical hole from the selected Y face, in the declared local frame."""
    if face not in {"top", "bottom"} or min(radius, depth) <= 0:
        raise ValueError("A bore needs positive dimensions and a top or bottom face")
    bounds = body.BoundingBox()
    start = bounds.ymax if face == "top" else bounds.ymin
    direction = -1 if face == "top" else 1
    tool = cq.Solid.makeCylinder(radius, depth + .001, (x, start - direction * .001, z), (0, direction, 0))
    return body.cut(tool)


def cq_revolve(profile):
    """Revolve an ordered [radius, y] cross-section around local +Y."""
    if not 3 <= len(profile) <= 32 or any(len(point) != 2 or point[0] < 0 for point in profile):
        raise ValueError("A revolved profile needs 3 to 32 points with nonnegative radii")
    points = [tuple(point) for point in profile]
    return cq.Workplane("XY").polyline(points).close().revolve(360, (0, 0), (0, 1)).val()


def cq_translate(body, x, y, z):
    return body.translate((x, y, z))


def cq_join(a, b):
    return a.fuse(b)


def cq_cut(a, b):
    return a.cut(b)


NAMESPACE = {function.__name__: function for function in (
    cq_block, cq_round, cq_bore, cq_revolve, cq_translate, cq_join, cq_cut,
)}


def is_brep(body):
    return isinstance(body, cq.Shape)


def tessellate(body):
    if not body.isValid() or body.Volume() <= 0:
        raise ValueError("CadQuery returned an invalid or empty B-rep")
    vertices, faces = body.tessellate(.001, .12)
    # OCCT emits separate vertices for adjacent faces. Weld their shared edges
    # before the downstream solid validator tests watertightness.
    positions, inverse = np.unique(np.round([v.toTuple() for v in vertices], 7),
                                   axis=0, return_inverse=True)
    triangles = inverse[np.asarray(faces, dtype=np.int64)]
    return positions, triangles
