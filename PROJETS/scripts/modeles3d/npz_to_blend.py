# -*- coding: utf-8 -*-
"""
npz_to_blend.py - Crée dans Blender un personnage riggé (armature + mannequin skinné) animé par un squelette nettoyé.
À lancer AVEC BLENDER, sans fenêtre (ou via make_blend.py) :

  "C:\\Program Files\\Blender Foundation\\Blender 5.0\\blender.exe" --background --python npz_to_blend.py -- ^
        ..\\captures\\npx\\skeleton_3d_NOM_mediapipe_clean.npz --out ..\\exports\\blend\\NOM.blend [--fbx] [--glb]

Options : --person N (index, défaut 0) | --prefix mixamorig: (noms d'os Mixamo ; '' = sans préfixe) | --name NOM
          --camera-height H (remplace la hauteur du .npz) | --lift M (relève toute la scène de M mètres, pour recaler le sol)

Le mannequin est coloré : gauche bleu, droite orange, axe gris ; un nez indique vers où il regarde (face caméra au début).
En fin de run, la pose Blender est comparée à la pose calculée en numpy : « VERIF » doit afficher OK.
"""
import os, sys, math
import numpy as np
import bpy
from mathutils import Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rigmotion as rm


def parse():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    a = dict(npz=None, out=None, person=0, prefix="mixamorig:", name=None, height=None, lift=0.0, fbx=False, glb=False)
    i = 0
    while i < len(argv):
        k = argv[i]
        if k in ("--out", "--prefix", "--name"):
            a[k[2:]] = argv[i + 1]; i += 2
        elif k in ("--person",):
            a["person"] = int(argv[i + 1]); i += 2
        elif k in ("--camera-height", "--lift"):
            a["height" if k == "--camera-height" else "lift"] = float(argv[i + 1]); i += 2
        elif k in ("--fbx", "--glb"):
            a[k[2:]] = True; i += 1
        else:
            a["npz"] = k; i += 1
    if not a["npz"]:
        raise SystemExit("Usage : ... -- fichier_clean.npz [--out X.blend] [--fbx] [--glb]")
    return a


# ------------------------------------------------------------------------------ mannequin
def tube(V, F, p0, p1, prof, hint, n=10):
    """Tube elliptique de p0 à p1. prof = [(f, rx, ry)] ; rx le long de l'axe perpendiculaire à hint, ry l'autre. Renvoie les indices de sommets."""
    p0, p1, hint = np.asarray(p0, float), np.asarray(p1, float), np.asarray(hint, float)
    d = (p1 - p0) / max(np.linalg.norm(p1 - p0), 1e-9)
    a = hint - (hint @ d) * d
    if np.linalg.norm(a) < 1e-6:
        a = np.cross(d, [1.0, 0, 0] if abs(d[0]) < .9 else [0, 1.0, 0])
    a /= np.linalg.norm(a)
    b = np.cross(d, a)
    base, idx = len(V), []
    for f, rx, ry in prof:
        c = p0 + f * (p1 - p0)
        for k in range(n):
            th = 2 * math.pi * k / n
            V.append(tuple(c + a * rx * math.cos(th) + b * ry * math.sin(th)))
    for r in range(len(prof) - 1):
        for k in range(n):
            k2 = (k + 1) % n
            F.append((base + r * n + k, base + r * n + k2, base + (r + 1) * n + k2, base + (r + 1) * n + k))
    F.append(tuple(base + k for k in reversed(range(n))))
    F.append(tuple(base + (len(prof) - 1) * n + k for k in range(n)))
    return list(range(base, len(V)))


def mannequin_parts(R, L):
    """Pour chaque os : liste de (p0, p1, profil, hint). R = points de repos (T-pose, face à -Y)."""
    X, Y, Z = np.array([1.0, 0, 0]), np.array([0, 1.0, 0]), np.array([0, 0, 1.0])
    pt = {k: v[0] for k, v in R.items() if not k.startswith("_")}
    hw, sw = L["hipW"], L["shW"]
    parts = {
        "Hips": [(pt["pelvis"] - 0.05 * Z, pt["sp1"], [(0, hw * .7, .085), (.5, hw * .8, .095), (1, hw * .75, .09)], X)],
        "Spine": [(pt["sp1"], pt["sp2"], [(0, hw * .75, .09), (1, sw * .42, .095)], X)],
        "Spine1": [(pt["sp2"], pt["sp3"], [(0, sw * .42, .095), (1, sw * .48, .10)], X)],
        "Spine2": [(pt["sp3"], pt["shC"], [(0, sw * .48, .10), (1, sw * .5, .085)], X)],
        "Neck": [(pt["shC"], pt["neckTop"], [(0, .05, .05), (1, .042, .042)], X)],
        "Head": [(pt["neckTop"], pt["headTop"], [(0, .03, .035), (.18, .072, .08), (.5, .082, .10), (.85, .072, .085), (1, .03, .035)], X),
                 (pt["neckTop"] + .5 * (pt["headTop"] - pt["neckTop"]) - .09 * Y, pt["neckTop"] + .5 * (pt["headTop"] - pt["neckTop"]) - .17 * Y,
                  [(0, .025, .025), (1, .004, .004)], X)],
    }
    for S in ("L", "R"):
        N = "Left" if S == "L" else "Right"
        parts[N + "Shoulder"] = [(pt["shC"], pt[S + "sh"], [(0, .04, .04), (1, .042, .042)], Y)]
        parts[N + "Arm"] = [(pt[S + "sh"], pt[S + "el"], [(0, .046, .046), (1, .036, .036)], Y)]
        parts[N + "ForeArm"] = [(pt[S + "el"], pt[S + "wr"], [(0, .036, .036), (1, .027, .027)], Y)]
        parts[N + "Hand"] = [(pt[S + "wr"], pt[S + "hand"], [(0, .02, .04), (1, .012, .035)], Z)]
        parts[N + "UpLeg"] = [(pt[S + "hip"], pt[S + "knee"], [(0, .078, .078), (1, .055, .055)], Y)]
        parts[N + "Leg"] = [(pt[S + "knee"], pt[S + "ank"], [(0, .055, .055), (1, .04, .04)], Y)]
        parts[N + "Foot"] = [(pt[S + "ank"], pt[S + "ball"], [(0, .04, .04), (1, .042, .022)], Z)]
        parts[N + "ToeBase"] = [(pt[S + "ball"], pt[S + "toe"], [(0, .042, .022), (1, .03, .012)], Z)]
    return parts


def mat(name, col):
    m = bpy.data.materials.new(name)
    m.diffuse_color = col
    return m


# ------------------------------------------------------------------------------ construction
def main():
    a = parse()
    stem = os.path.splitext(os.path.basename(a["npz"]))[0].replace("_clean", "")
    out = a["out"] or os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "exports", "blend", stem + ".blend")
    out = os.path.abspath(out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    name = a["name"] or stem
    pref = a["prefix"]

    J, t, fps, good, info = rm.prepare(a["npz"], a["person"], a["height"])
    J[..., 2] += a["lift"]
    T = len(J)
    print(f"{T} trames, {fps:.0f} fps, personne {info['person_id']}, caméra à {info['camera_height']:.2f} m, "
          f"{int(good.sum())} trames valides ; pieds (5e centile) à {info['feet_p5'] + a['lift']:+.2f} m du sol")

    P = rm.skeleton_points(J)
    L = rm.measure_lengths(P, np.ones(T, bool))
    R0 = rm.rest_points(L)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.unit_settings.system, scene.unit_settings.scale_length = "METRIC", 1.0
    scene.render.fps = int(round(fps))
    scene.frame_start, scene.frame_end = 1, T

    # armature
    adata = bpy.data.armatures.new(name + "_Armature")
    arm = bpy.data.objects.new(name + "_Rig", adata)
    scene.collection.objects.link(arm)
    bpy.context.view_layer.objects.active = arm
    arm.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    for n, par, h, tl in rm.BONES:
        eb = adata.edit_bones.new(pref + n)
        eb.head, eb.tail, eb.roll = Vector(R0[h][0]), Vector(R0[tl][0]), 0.0
        if par:
            eb.parent = adata.edit_bones[pref + par]
    bpy.ops.object.mode_set(mode="OBJECT")
    adata.display_type = "OCTAHEDRAL"
    arm.show_in_front = True

    # pose : on lit les matrices de repos réelles de Blender
    rest_rot = {n: np.array(adata.bones[pref + n].matrix_local.to_3x3()) for n in rm.NAMES}
    pose = rm.compute_pose(J, rest_rot=rest_rot)
    err = rm.pose_error(pose)
    print("Écart numpy os/positions cibles (cm, RMS) : torse/membres %.1f | mains-pieds %.1f" % (
        max(v for k, v in err.items() if not k.endswith(("Hand", "Foot", "ToeBase"))),
        max(v for k, v in err.items() if k.endswith(("Hand", "Foot", "ToeBase")))))

    # mannequin
    V, F, groups, mats = [], [], {}, []
    for bone, plist in mannequin_parts(R0, L).items():
        ids = []
        for p0, p1, prof, hint in plist:
            n_before = len(F)
            ids += tube(V, F, p0, p1, prof, hint)
            mats += [1 if bone.startswith("Left") else 2 if bone.startswith("Right") else 0] * (len(F) - n_before)
        groups[pref + bone] = ids
    me = bpy.data.meshes.new(name + "_Mannequin")
    me.from_pydata(V, [], F)
    me.update()
    for m in (mat("Axe", (.62, .62, .62, 1)), mat("Gauche", (.15, .45, .95, 1)), mat("Droite", (.95, .5, .1, 1))):
        me.materials.append(m)
    for p, mi in zip(me.polygons, mats):
        p.material_index = mi
    mesh = bpy.data.objects.new(name + "_Mannequin", me)
    scene.collection.objects.link(mesh)
    for g, ids in groups.items():
        mesh.vertex_groups.new(name=g).add(ids, 1.0, "REPLACE")
    mesh.parent = arm
    mod = mesh.modifiers.new("Armature", "ARMATURE")
    mod.object = arm
    for poly in me.polygons:
        poly.use_smooth = True

    # animation
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode="POSE")
    for n in rm.NAMES:
        arm.pose.bones[pref + n].rotation_mode = "QUATERNION"
    root = arm.pose.bones[pref + rm.NAMES[0]]
    for i in range(T):
        for n in rm.NAMES:
            pb = arm.pose.bones[pref + n]
            pb.rotation_quaternion = pose["quats"][n][i]
            pb.keyframe_insert("rotation_quaternion", frame=i + 1)
        root.location = Vector(pose["loc"][i])
        root.keyframe_insert("location", frame=i + 1)
    bpy.ops.object.mode_set(mode="OBJECT")
    if arm.animation_data and arm.animation_data.action:
        arm.animation_data.action.name = name + "_Action"

    # contrôle : Blender rejoue-t-il la pose numpy ?
    head, tail = rm.forward_kinematics(pose)
    worst = 0.0
    for fr in sorted({0, T // 2, T - 1}):
        scene.frame_set(fr + 1)
        bpy.context.view_layer.update()
        for n in rm.NAMES:
            pb = arm.pose.bones[pref + n]
            worst = max(worst, (np.array(pb.head) - head[n][fr]).__abs__().max(), (np.array(pb.tail) - tail[n][fr]).__abs__().max())
    print(f"VERIF Blender vs numpy : écart max {100 * worst:.2f} cm -> {'OK' if worst < 0.005 else 'ÉCART ANORMAL (conventions Blender à revoir)'}")
    scene.frame_set(1)

    bpy.ops.wm.save_as_mainfile(filepath=out)
    print("Fichier .blend :", out)
    base = os.path.splitext(out)[0]
    for ext, op in (("fbx", "fbx"), ("glb", "gltf")):
        if not a[ext]:
            continue
        d = os.path.join(os.path.dirname(os.path.abspath(out)), "..", ext)
        os.makedirs(d, exist_ok=True)
        fp = os.path.abspath(os.path.join(d, os.path.basename(base) + "." + ext))
        try:
            if ext == "fbx":
                bpy.ops.export_scene.fbx(filepath=fp, object_types={"ARMATURE", "MESH"}, add_leaf_bones=False, bake_anim=True)
            else:
                bpy.ops.export_scene.gltf(filepath=fp, export_format="GLB", export_animations=True)
            print(f"Export {ext.upper()} :", fp)
        except Exception as e:
            print(f"Export {ext.upper()} impossible : {e}")


main()
