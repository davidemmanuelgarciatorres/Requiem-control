"""Genera STL, STEP y GLB en exports/. Uso: python cad/build.py"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import numpy as np
import optics
import trimesh
from build123d import Compound, export_step, export_stl
from model import assemble

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "exports"
DENSITY = 1.24e-3  # g/mm³, PLA


def mesh_of(shape, tol=0.08, ang=0.35) -> trimesh.Trimesh:
    verts, faces = shape.tessellate(tol, ang)
    m = trimesh.Trimesh([(v.X, v.Y, v.Z) for v in verts], faces, process=False)
    m.merge_vertices()
    # A los ejes de glTF (Y arriba, −Z al frente) y a metros.
    m.vertices = np.column_stack([m.vertices[:, 0], m.vertices[:, 2], -m.vertices[:, 1]]) / 1000
    return m


def main() -> None:
    (ROOT / "data" / "optics.json").write_text(json.dumps(optics.compute(), ensure_ascii=False, indent=2) + "\n")
    for d in ("stl", "step", "glb"):
        (OUT / d).mkdir(parents=True, exist_ok=True)
    scene = trimesh.Scene()
    report, all_solids = {}, []
    for piece in assemble():
        shape = piece.shape
        bb = shape.bounding_box()
        info = {"caja_mm": [round(v, 2) for v in (bb.size.X, bb.size.Y, bb.size.Z)],
                "centro_mm": [round(v, 2) for v in tuple(bb.center())], "imprimible": piece.printable}
        if piece.printable:
            solids = shape.solids()
            info["solidos"] = len(solids)
            info["volumen_mm3"] = round(shape.volume, 1)
            info["masa_pla_g"] = round(shape.volume * DENSITY, 2)
            # Sin rotar ni mover: las coordenadas coinciden con el STEP. El laminador la apoya en la cama.
            export_stl(shape, str(OUT / "stl" / f"{piece.id}.stl"), tolerance=0.02, angular_tolerance=0.15)
            export_step(shape, str(OUT / "step" / f"{piece.id}.step"))
        groups: dict[str, list] = {}
        for mat, s in piece.solids:
            groups.setdefault(mat, []).append(mesh_of(s))
            s.label = f"{piece.id}__{mat}"
            all_solids.append(s)
        for mat, meshes in groups.items():
            name = f"{piece.id}__{mat}"
            scene.add_geometry(trimesh.util.concatenate(meshes), node_name=name, geom_name=name)
        report[piece.id] = info
        print(f"{piece.id:20s} {info['caja_mm']}  {info.get('masa_pla_g', '')} {info.get('solidos', '')}")
    export_step(Compound(children=[Compound(s.solids(), label=s.label) for s in all_solids], label="EURELIO_VISION_V1"),
                str(OUT / "step" / "eurelio-vision-v1-ensamble.step"))
    (OUT / "glb" / "eurelio-vision-v1.glb").write_bytes(scene.export(file_type="glb"))
    (ROOT / "data" / "geometry.json").write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n")
    print("masa impresa (g):", round(sum(v.get("masa_pla_g", 0) for v in report.values()), 1))


if __name__ == "__main__":
    main()
