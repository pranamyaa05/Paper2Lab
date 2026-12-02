"""Build the reusable component GLBs with Manifold3D.

From backend: python -m scripts.build_component_library
"""
import trimesh

from app.agents import cadkit
from app.agents.component_library import LIBRARY, catalog, ground_symbol
from app.agents.scientific_assembly import component_body


def test_tube():
    body = cadkit.union(cadkit.cylinder(.205, .99, at=(0, .105, 0)), cadkit.sphere(.410, at=(0, -.39, 0)),
                        cadkit.torus(.193, .025, at=(0, .58, 0)))
    cavity = cadkit.union(cadkit.cylinder(.168, 1.14, at=(0, .20, 0)), cadkit.sphere(.336, at=(0, -.37, 0)))
    return cadkit.subtract(body, cavity)


def conical_flask():
    outer = cadkit.lathe([(0, -1), (.69, -1), (.78, -.93), (.75, -.8),
                         (.235, .43), (.235, .89), (.265, .93), (.265, 1), (0, 1)])
    inner = cadkit.lathe([(0, -.92), (.65, -.92), (.705, -.88), (.69, -.79),
                         (.185, .45), (.185, 1.09), (0, 1.09)])
    return cadkit.subtract(outer, inner)


def tripod():
    import math

    ring = cadkit.torus(.43, .045, at=(0, .485, 0))
    legs = []
    for turn in (0., 2 * math.pi / 3, 4 * math.pi / 3):
        x, z = math.cos(turn), math.sin(turn)
        legs.append(cadkit.tube([(.43 * x, .485, .43 * z), (.63 * x, -.55, .63 * z)], .045))
    return cadkit.union(ring, *legs)


def gauze():
    rods = []
    for index in range(13):
        position = -.48 + .08 * index
        rods.append(cadkit.tube([(-.5, 0, position), (.5, 0, position)], .009))
        rods.append(cadkit.tube([(position, 0, -.5), (position, 0, .5)], .009))
    return cadkit.union(*rods)


def build(id, entry):
    if id == "test-tube":
        return test_tube()
    if id == "beaker":
        return cadkit.vessel(.38, .94, .047)
    if id == "conical-flask":
        return conical_flask()
    if id == "lab-tripod":
        return tripod()
    if id == "wire-gauze":
        return gauze()
    if id == "ground":
        return ground_symbol()
    length = entry["terminalSpacing"]
    if id == "wire":
        return cadkit.tube([(0, -length / 2, 0), (0, length / 2, 0)], entry["profileRadius"])
    return component_body(id, length)


def main():
    for id, entry in catalog().items():
        body = build(id, entry)
        data = body.to_mesh()
        mesh = trimesh.Trimesh(vertices=data.vert_properties[:, :3], faces=data.tri_verts, process=False)
        if not mesh.is_watertight or body.volume() <= 0:
            raise ValueError(f"{id} failed volume validation")
        color = list(bytes.fromhex(entry["color"][1:]))
        mesh.visual = trimesh.visual.TextureVisuals(material=trimesh.visual.material.PBRMaterial(
            baseColorFactor=[*color, 87 if entry.get("cavity") else 255], roughnessFactor=.35,
            alphaMode="BLEND" if entry.get("cavity") else "OPAQUE",
        ))
        scene = trimesh.Scene()
        scene.add_geometry(mesh, node_name=id, geom_name=id)
        target = LIBRARY / f"{id}.glb"
        target.write_bytes(trimesh.exchange.gltf.export_glb(scene, include_normals=False))
        print(id, len(mesh.faces), target.stat().st_size)


if __name__ == "__main__":
    main()
