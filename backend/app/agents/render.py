"""CPU-only preview renderer: GLB bytes -> PNG of a front (textbook) view and a three-quarter view, side by side.

A painter's-algorithm rasteriser on numpy and OpenCV, so it needs no GPU or windowing system. It exists so the
model can look at its own result and say what is wrong before the student sees it.
"""
from __future__ import annotations

import io

import cv2
import numpy as np
import trimesh

LIGHT = np.array([0.35, 0.6, 0.72])
LIGHT /= np.linalg.norm(LIGHT)


def _load(glb: bytes):
    scene = trimesh.load(io.BytesIO(glb), file_type="glb")
    items = []
    for node in scene.graph.nodes_geometry:
        transform, name = scene.graph[node]
        mesh = scene.geometry[name].copy()
        mesh.apply_transform(transform)
        material = getattr(mesh.visual, "material", None)
        factor = getattr(material, "baseColorFactor", None)
        rgba = np.array(factor if factor is not None else [200, 200, 200, 255], dtype=float)
        items.append((str(node), np.asarray(mesh.vertices), np.asarray(mesh.faces), rgba[:3] / 255.0, float(rgba[3]) / 255.0))
    return items


def _rotation(yaw: float, pitch: float) -> np.ndarray:
    cy, sy, cp, sp = np.cos(yaw), np.sin(yaw), np.cos(pitch), np.sin(pitch)
    ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
    rx = np.array([[1, 0, 0], [0, cp, -sp], [0, sp, cp]])
    return rx @ ry


def _view(items, yaw: float, pitch: float, size: tuple[int, int], label: str) -> np.ndarray:
    w, h = size
    rot = _rotation(yaw, pitch)
    allv = np.vstack([v for _, v, _, _, _ in items]) @ rot.T
    lo, hi = allv.min(0), allv.max(0)
    scale = 0.9 * min(w / max(hi[0] - lo[0], 1e-6), h / max(hi[1] - lo[1], 1e-6))
    centre = (lo + hi) / 2
    tris = []
    for name, verts, faces, color, alpha in items:
        v = (verts @ rot.T - centre)
        screen = np.c_[w / 2 + v[:, 0] * scale, h / 2 - v[:, 1] * scale]
        tri3, tri2 = v[faces], screen[faces]
        normal = np.cross(tri3[:, 1] - tri3[:, 0], tri3[:, 2] - tri3[:, 0])
        norm = np.linalg.norm(normal, axis=1, keepdims=True)
        normal = normal / np.maximum(norm, 1e-12)
        shade = 0.35 + 0.65 * np.abs(normal @ (rot @ LIGHT * 0 + LIGHT))
        depth = tri3[:, :, 2].mean(1)
        for i in range(len(faces)):
            tris.append((depth[i], tri2[i], color * shade[i], alpha))
    tris.sort(key=lambda t: t[0])  # far (small z) first; the camera looks down -z so larger z is nearer
    canvas = np.full((h, w, 3), 245, np.uint8)
    for _, pts, rgb, alpha in tris:
        poly = np.round(pts).astype(np.int32)
        colour = tuple(int(c * 255) for c in rgb[::-1])
        if alpha >= 0.98:
            cv2.fillConvexPoly(canvas, poly, colour, cv2.LINE_AA)
        else:
            x0, y0 = np.maximum(poly.min(0) - 1, 0)
            x1, y1 = np.minimum(poly.max(0) + 2, [w, h])
            if x1 <= x0 or y1 <= y0:
                continue
            roi = canvas[y0:y1, x0:x1].copy()
            cv2.fillConvexPoly(roi, poly - [x0, y0], colour, cv2.LINE_AA)
            canvas[y0:y1, x0:x1] = cv2.addWeighted(roi, alpha, canvas[y0:y1, x0:x1], 1 - alpha, 0)
    cv2.putText(canvas, label, (8, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (60, 60, 60), 1, cv2.LINE_AA)
    return canvas


def render_png(glb: bytes, size: tuple[int, int] = (480, 380)) -> bytes:
    items = _load(glb)
    if not items:
        raise ValueError("nothing to render")
    front = _view(items, 0.0, 0.0, size, "front (textbook view)")
    angled = _view(items, np.radians(-35), np.radians(22), size, "three-quarter view")
    ok, encoded = cv2.imencode(".png", np.hstack([front, angled]))
    if not ok:
        raise ValueError("could not encode the render")
    return encoded.tobytes()
