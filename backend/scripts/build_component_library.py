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


def build(id, entry):
    if id == "test-tube":
        return test_tube()
    if id == "beaker":
        return cadkit.vessel(.38, .94, .047)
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
