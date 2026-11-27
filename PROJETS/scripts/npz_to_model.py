# -*- coding: utf-8 -*-
"""
npz_to_model.py - Transfère le mouvement d'un squelette nettoyé (.npz) sur un modèle riggé existant (Mixamo : .fbx ou .blend).
À lancer AVEC BLENDER, sans fenêtre (ou via make_model.py) :

  blender.exe --background --python npz_to_model.py -- NOM_clean.npz --model Y_Bot.fbx [--out X.blend] [--fbx] [--glb]

Options : --person N | --lift M (relève la scène, recale le sol) | --no-scale (garde la taille du danseur pour la
          translation : par défaut, translation mise à l'échelle de la taille du modèle) | --out | --fbx | --glb

Os pilotés : Hips, Spine, Spine1, Spine2, Neck, Head, Shoulder/Arm/ForeArm/Hand, UpLeg/Leg/Foot/ToeBase (G et D),
préfixe éventuel (mixamorig:) détecté automatiquement. Doigts, HeadTop_End, Toe_End : au repos.
Membres : direction de chaque os = celle du danseur (taille du MODÈLE conservée). Tronc/cou/tête : posture naturelle du
modèle + écart de la capture. Le .blend contient le modèle, son maillage et l'animation (action « <nom>_Action »).
"""
import os, sys
import numpy as np
import bpy
from mathutils import Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rigmotion as rm

# os de queue : la tête de l'os enfant désigné ; Mixamo
TAIL = {"Hips": "Spine", "Spine": "Spine1", "Spine1": "Spine2", "Spine2": "Neck", "Neck": "Head", "Head": "HeadTop_End"}
for _S in ("Left", "Right"):
    TAIL.update({_S + "Shoulder": _S + "Arm", _S + "Arm": _S + "ForeArm", _S + "ForeArm": _S + "Hand", _S + "Hand": _S + "HandMiddle1",
                 _S + "UpLeg": _S + "Leg", _S + "Leg": _S + "Foot", _S + "Foot": _S + "ToeBase", _S + "ToeBase": _S + "Toe_End"})


def parse():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    a = dict(npz=None, model=None, out=None, person=0, lift=0.0, scale=True, fbx=False, glb=False, name=None)
    i = 0
    while i < len(argv):
        k = argv[i]
        if k in ("--model", "--out", "--name"):
            a[k[2:]] = argv[i + 1]; i += 2
        elif k == "--person":
            a["person"] = int(argv[i + 1]); i += 2
        elif k == "--lift":
            a["lift"] = float(argv[i + 1]); i += 2
        elif k == "--no-scale":
            a["scale"] = False; i += 1
        elif k in ("--fbx", "--glb"):
            a[k[2:]] = True; i += 1
        else:
            a["npz"] = k; i += 1
    if not a["npz"] or not a["model"]:
        raise SystemExit("Usage : ... -- fichier_clean.npz --model MODELE.fbx|.blend [--out X.blend] [--fbx] [--glb]")
    return a


def np3(m):
    return np.array([[m[i][j] for j in range(3)] for i in range(3)], float)


def main():
    a = parse()
    stem = os.path.splitext(os.path.basename(a["npz"]))[0].replace("_clean", "")
    mstem = os.path.splitext(os.path.basename(a["model"]))[0]
    here = os.path.dirname(os.path.abspath(__file__))
    out = os.path.abspath(a["out"] or os.path.join(here, "..", "exports", "blend", f"{stem}_{mstem}.blend"))
    os.makedirs(os.path.dirname(out), exist_ok=True)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    ext = os.path.splitext(a["model"])[1].lower()
    if ext == ".fbx":
        bpy.ops.import_scene.fbx(filepath=os.path.abspath(a["model"]))
    elif ext == ".blend":
        bpy.ops.wm.open_mainfile(filepath=os.path.abspath(a["model"]))
    else:
        raise SystemExit("Modèle .fbx ou .blend attendu")
    scene = bpy.context.scene

    arm = next((o for o in bpy.data.objects if o.type == "ARMATURE" and any(b.name.endswith("Hips") for b in o.data.bones)), None)
    if arm is None:
        raise SystemExit("Aucune armature avec un os « Hips » : modèle non Mixamo (voir l'étape 3 : correspondance personnalisée)")
    pref = next(b.name for b in arm.data.bones if b.name.endswith("Hips"))[:-4]
    bones = arm.data.bones
    missing = [n for n in list(rm.NAMES) + list(TAIL.values()) if pref + n not in bones]
    if missing:
        raise SystemExit(f"Os absents du modèle : {sorted(set(missing))}")

    MW = np.array(arm.matrix_world)
    W = MW[:3, :3]
    sc = float(np.linalg.norm(W[:, 0]))
    Wrot = W / sc
    MWinv = np.array(arm.matrix_world.inverted())
    to_world = lambda p: (MW @ np.append(p, 1.0))[:3]
    to_arm = lambda p: (MWinv @ np.append(p, 1.0))[:3]
    head_arm = lambda n: np.array(bones[pref + n].head_local)
    ends_arm = {n: (head_arm(n), head_arm(TAIL[n])) for n in rm.NAMES}
    ends_world = {n: (to_world(h), to_world(t)) for n, (h, t) in ends_arm.items()}
    rest_rot = {n: np3(bones[pref + n].matrix_local.to_3x3()) for n in rm.NAMES}
    hips_w = ends_world["Hips"][0]
    print(f"Modèle : {mstem} | armature « {arm.name} » échelle objet {sc:.3g} | Hips à {hips_w[2]:.2f} m | tête à {to_world(head_arm('HeadTop_End'))[2]:.2f} m | préfixe « {pref} »")

    J, t, fps, good, info = rm.prepare(a["npz"], a["person"])
    J[..., 2] += a["lift"]
    T = len(J)
    res = rm.retarget(J, ends_world, rest_rot, W=Wrot, fps=fps)
    Lm = np.linalg.norm(ends_world["LeftUpLeg"][0] - ends_world["LeftLeg"][0]) + np.linalg.norm(ends_world["LeftLeg"][0] - ends_world["LeftFoot"][0])
    Ld = res["lengths"]["thigh"] + res["lengths"]["shin"]
    s = Lm / Ld if a["scale"] else 1.0
    print(f"{T} trames, {fps:.0f} fps | jambe modèle {Lm:.2f} m, danseur {Ld:.2f} m -> échelle de translation {s:.2f}")

    pelvis = rm.skeleton_points(J)["pelvis"]
    p_world = pelvis * s
    root = pref + "Hips"
    Rroot = rest_rot["Hips"]
    loc = np.array([(to_arm(p) - head_arm("Hips")) @ Rroot for p in p_world])

    # animation : on remplace toute animation existante du modèle
    arm.animation_data_clear()
    scene.render.fps = int(round(fps))
    scene.frame_start, scene.frame_end = 1, T
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode="POSE")
    for n in rm.NAMES:
        arm.pose.bones[pref + n].rotation_mode = "QUATERNION"
    for i in range(T):
        for n in rm.NAMES:
            pb = arm.pose.bones[pref + n]
            pb.rotation_quaternion = res["quats"][n][i]
            pb.keyframe_insert("rotation_quaternion", frame=i + 1)
        arm.pose.bones[root].location = Vector(loc[i])
        arm.pose.bones[root].keyframe_insert("location", frame=i + 1)
    bpy.ops.object.mode_set(mode="OBJECT")
    if arm.animation_data and arm.animation_data.action:
        arm.animation_data.action.name = f"{stem}_Action"

    # contrôle 1 : Blender rejoue-t-il la pose calculée ? (directions des os en repère monde)
    fk = rm.model_fk_dirs(res, {n: (np.asarray(h), np.asarray(tt)) for n, (h, tt) in ends_arm.items()}, rest_rot)
    worst = 0.0
    for fr in sorted({0, T // 3, 2 * T // 3, T - 1}):
        scene.frame_set(fr + 1)
        bpy.context.view_layer.update()
        for n in rm.LIMB_CHECK:
            h, tl = np.array(arm.pose.bones[pref + n].head), np.array(arm.pose.bones[pref + TAIL[n]].head)
            d = Wrot @ (tl - h); d /= np.linalg.norm(d)
            e = Wrot @ fk[n][fr]
            worst = max(worst, np.degrees(np.arccos(np.clip(d @ e, -1, 1))))
    print(f"VERIF Blender vs numpy : écart max {worst:.2f}° -> {'OK' if worst < 0.5 else 'ÉCART ANORMAL (conventions Blender à revoir)'}")
    # contrôle 2 : fidélité au danseur (directions cibles)
    ang = lambda x, y: np.degrees(np.arccos(np.clip(np.sum(x * y, -1), -1, 1)))
    e = np.concatenate([ang(fk[n] @ Wrot.T, res["dirs"][n]) for n in rm.LIMB_CHECK])      # fk est dans l'espace armature : -> monde
    print(f"Fidélité aux directions du danseur (membres) : médiane {np.median(e):.1f}°, 95 % < {np.percentile(e, 95):.0f}°")
    scene.frame_set(1)

    bpy.ops.wm.save_as_mainfile(filepath=out)
    print("Fichier .blend :", out)
    base = os.path.splitext(out)[0]
    for ext2, op in (("fbx", "fbx"), ("glb", "gltf")):
        if not a[ext2]:
            continue
        d = os.path.join(os.path.dirname(out), "..", ext2)
        os.makedirs(d, exist_ok=True)
        fp = os.path.abspath(os.path.join(d, os.path.basename(base) + "." + ext2))
        try:
            if ext2 == "fbx":
                bpy.ops.export_scene.fbx(filepath=fp, object_types={"ARMATURE", "MESH"}, add_leaf_bones=False, bake_anim=True)
            else:
                bpy.ops.export_scene.gltf(filepath=fp, export_format="GLB", export_animations=True)
            print(f"Export {ext2.upper()} :", fp)
        except Exception as ex:
            print(f"Export {ext2.upper()} impossible : {ex}")


main()
