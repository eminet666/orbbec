# -*- coding: utf-8 -*-
r"""cloud_scene_bpy.py - S'EXÉCUTE DANS BLENDER (lancé par cloud_builder.py ; ne pas lancer avec Python).

    blender --background --python cloud_scene_bpy.py -- <prep.npz> [--fbx sortie.fbx] [--blend sortie.blend]

Construit un objet par trame (cubes / sphères fusionnés) sous un empty « OrbbecCloud », puis anime l'échelle de
chaque objet : 1 pendant sa propre durée, 0 le reste du temps. Les clés tombent sur des images entières : après
échantillonnage par l'exporteur FBX (bake_anim_step = 1) les valeurs sont exactement 0 ou 1, quelle que soit
l'interpolation. Repère Blender : Z haut ; le sujet regarde vers -Y (même conversion que l'import glTF).
Compatible Blender 5.0 : aucun accès à action.fcurves (supprimé), seulement keyframe_insert().
"""
import argparse
import sys

import bpy
import numpy as np

# axes : valeurs par défaut de Blender (Y haut, -Z devant dans le fichier FBX) ; l'échelle varie selon le logiciel cible
FBX_TARGETS = {
    "generic": "FBX_SCALE_NONE",
    "touchdesigner": "FBX_SCALE_NONE",
    "unity": "FBX_SCALE_ALL",
    "unreal": "FBX_SCALE_UNITS",
}


def parse():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("prep")
    ap.add_argument("--fbx", default=None)
    ap.add_argument("--blend", default=None)
    return ap.parse_args(argv)


def gltf_to_blender(v):
    """(x, y, z) glTF (Y haut) -> Blender (x, -z, y) : rotation de +90° autour de X, sans miroir."""
    out = np.empty_like(v)
    out[..., 0], out[..., 1], out[..., 2] = v[..., 0], -v[..., 2], v[..., 1]
    return out


def make_material(tint, has_color):
    mat = bpy.data.materials.new("Cloud")
    mat.diffuse_color = (tint[0], tint[1], tint[2], 1.0)
    try:                                                    # 5.0 : use_nodes est obsolète mais inoffensif
        mat.use_nodes = True
    except Exception:
        pass
    try:
        nt = mat.node_tree
        bsdf = nt.nodes.get("Principled BSDF")
        if bsdf is not None:
            bsdf.inputs["Base Color"].default_value = (tint[0], tint[1], tint[2], 1.0)
            if has_color:                                   # affiche les couleurs par sommet dans Blender
                vc = nt.nodes.new("ShaderNodeVertexColor")
                vc.layer_name = "Col"
                nt.links.new(vc.outputs["Color"], bsdf.inputs["Base Color"])
    except Exception as exc:
        print(f"Avertissement : matériau simplifié ({exc}).")
    return mat


def main():
    a = parse()
    d = np.load(a.prep, allow_pickle=False)
    pts, counts, frame_no, dur = d["pts"], d["counts"], d["frame_no"], d["dur_frames"]
    rgba, tv, tf = d["rgba"], d["tv"], d["tf"]
    size, tint, fps, target = float(d["size"]), d["tint"], int(d["fps"]), str(d["target"])
    has_color = len(rgba) > 0
    nv, nf = len(tv), len(tf)
    offs = np.concatenate([[0], np.cumsum(counts)])

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.fps, scene.render.fps_base = fps, 1.0
    last_visible = int((frame_no + dur).max()) - 1
    scene.frame_start, scene.frame_end = 1, max(1, last_visible)

    root = bpy.data.objects.new("OrbbecCloud", None)
    scene.collection.objects.link(root)
    mat = make_material(tint, has_color)

    for n in range(len(counts)):
        p = pts[offs[n]:offs[n + 1]]
        verts = gltf_to_blender((p[:, None, :] + tv[None, :, :] * size).reshape(-1, 3)).astype(np.float32)
        faces = (tf[None, :, :] + (np.arange(len(p)) * nv)[:, None, None]).reshape(-1, 3)
        name = f"Frame_{n:04d}"
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata(verts.tolist(), [], faces.tolist())
        mesh.update()
        if has_color:
            col = np.repeat(rgba[offs[n]:offs[n + 1]], nv, axis=0).astype(np.float32) / 255.0
            attr = mesh.color_attributes.new(name="Col", type="FLOAT_COLOR", domain="POINT")
            attr.data.foreach_set("color", col.ravel())
        mesh.materials.append(mat)
        obj = bpy.data.objects.new(name, mesh)
        obj.parent = root
        scene.collection.objects.link(obj)

        s, e = int(frame_no[n]), int(frame_no[n] + dur[n])          # visible sur les images [s, e[
        keys = ([(s - 1, 0.0)] if s > 1 else []) + [(s, 1.0)] + ([(e - 1, 1.0)] if e - 1 > s else []) \
            + ([(e, 0.0)] if e <= scene.frame_end else [])
        for frame, value in keys:
            obj.scale = (value, value, value)
            obj.keyframe_insert(data_path="scale", frame=frame)
        if (n + 1) % 100 == 0:
            print(f"  trame {n + 1}/{len(counts)}", flush=True)

    scene.frame_set(1)
    print(f"Scène : {len(counts)} objets, images 1 à {scene.frame_end} à {fps} i/s, {nv * len(pts)} sommets")

    if a.blend:
        bpy.ops.wm.save_as_mainfile(filepath=a.blend)
        print(f"Export .blend terminé -> {a.blend}")
    if a.fbx:
        bpy.ops.export_scene.fbx(
            filepath=a.fbx, object_types={"EMPTY", "MESH"}, use_selection=False,
            axis_forward="-Z", axis_up="Y", apply_scale_options=FBX_TARGETS.get(target, "FBX_SCALE_NONE"),
            colors_type="LINEAR", mesh_smooth_type="OFF", use_mesh_modifiers=False, add_leaf_bones=False,
            bake_anim=True, bake_anim_use_all_actions=False, bake_anim_use_nla_strips=False,
            bake_anim_force_startend_keying=True, bake_anim_step=1.0, bake_anim_simplify_factor=0.0)
        print(f"Export .fbx terminé -> {a.fbx}")


main()
