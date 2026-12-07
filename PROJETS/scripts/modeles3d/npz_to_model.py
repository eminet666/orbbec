# -*- coding: utf-8 -*-
"""
npz_to_model.py - Transfère le mouvement d'un squelette nettoyé (.npz) sur un modèle riggé existant (Mixamo : .fbx ou .blend).
À lancer AVEC BLENDER, sans fenêtre (ou via make_model.py) :

  blender.exe --background --python npz_to_model.py -- NOM_clean.npz --model Y_Bot.fbx [--out X.blend] [--fbx] [--glb]

Options : --pitch DEG|auto, --leg-pitch DEG|auto (redresse l'inclinaison avant-arrière du haut du corps / des jambes) | --hand-scale K | --foot-scale K (échelle des mains / pieds du modèle) | --person N | --lift M (relève la scène, recale le sol) | --no-scale (garde la taille du danseur pour la
          translation : par défaut, translation mise à l'échelle de la taille du modèle) | --out | --fbx | --glb

Profils : Mixamo, metarig Rigify (hips/spine/chest...) et rig Rigify GÉNÉRÉ (os DEF-*, voir rigify_def.py).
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
import rigify_def as rd

# ---------------------------------------------------------------------------------------------- profils d'os
# Pour chaque os de rigmotion.NAMES : nom de l'os du modèle (None = le modèle n'a pas cet os) et ce qui définit sa queue :
# ("head", os) = tête de l'os désigné ; ("tail", os) = queue de l'os lui-même.
def mixamo_profile(pref):
    tail = {"Hips": "Spine", "Spine": "Spine1", "Spine1": "Spine2", "Spine2": "Neck", "Neck": "Head", "Head": "HeadTop_End"}
    for S in ("Left", "Right"):
        tail.update({S + "Shoulder": S + "Arm", S + "Arm": S + "ForeArm", S + "ForeArm": S + "Hand", S + "Hand": S + "HandMiddle1",
                     S + "UpLeg": S + "Leg", S + "Leg": S + "Foot", S + "Foot": S + "ToeBase", S + "ToeBase": S + "Toe_End"})
    return {n: (pref + n, ("head", pref + tail[n])) for n in rm.NAMES}


def rigify_profile():
    """Metarig Rigify (hips, spine, chest, neck, head, shoulder/upper_arm/forearm/hand.L, thigh/shin/foot/toe.L) : pas de Spine1."""
    P = {"Hips": ("hips", ("head", "spine")), "Spine": ("spine", ("head", "chest")), "Spine1": (None, None),
         "Spine2": ("chest", ("head", "neck")), "Neck": ("neck", ("head", "head")), "Head": ("head", ("tail", "head"))}
    for S, sf in (("Left", "L"), ("Right", "R")):
        P.update({S + "Shoulder": (f"shoulder.{sf}", ("head", f"upper_arm.{sf}")), S + "Arm": (f"upper_arm.{sf}", ("head", f"forearm.{sf}")),
                  S + "ForeArm": (f"forearm.{sf}", ("head", f"hand.{sf}")), S + "Hand": (f"hand.{sf}", ("head", f"f_middle.01.{sf}")),
                  S + "UpLeg": (f"thigh.{sf}", ("head", f"shin.{sf}")), S + "Leg": (f"shin.{sf}", ("head", f"foot.{sf}")),
                  S + "Foot": (f"foot.{sf}", ("head", f"toe.{sf}")), S + "ToeBase": (f"toe.{sf}", ("tail", f"toe.{sf}"))})
    return P


def detect_profile(bones, wanted):
    names = {b.name for b in bones}
    if wanted in ("mixamo", "auto") and any(n.endswith("Hips") for n in names) and any(n.endswith("LeftArm") for n in names):
        return "mixamo", mixamo_profile(next(n for n in names if n.endswith("Hips"))[:-4])
    if wanted in ("rigify", "auto") and {"hips", "thigh.L", "upper_arm.L", "head"} <= names:
        return "rigify", rigify_profile()
    if wanted in ("rigify_def", "auto") and rd.matches(names):
        return "rigify_def", rd.profile()
    raise SystemExit("Modèle non reconnu (ni Mixamo ni Rigify). Os présents : " + ", ".join(sorted(names)[:60]) + " ... -> voir l'étape « correspondance personnalisée »")


def parse():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    a = dict(npz=None, model=None, out=None, person=0, lift=0.0, scale=True, fbx=False, glb=False, name=None, profile="auto", bind=False, hand=1.0, foot=1.0, pitch=None, leg_pitch=None)
    i = 0
    while i < len(argv):
        k = argv[i]
        if k in ("--model", "--out", "--name", "--profile"):
            a[k[2:]] = argv[i + 1]; i += 2
        elif k == "--person":
            a["person"] = int(argv[i + 1]); i += 2
        elif k in ("--pitch", "--leg-pitch"):
            a["pitch" if k == "--pitch" else "leg_pitch"] = argv[i + 1]; i += 2
        elif k in ("--hand-scale", "--foot-scale"):
            a["hand" if k == "--hand-scale" else "foot"] = float(argv[i + 1]); i += 2
        elif k == "--lift":
            a["lift"] = float(argv[i + 1]); i += 2
        elif k == "--no-scale":
            a["scale"] = False; i += 1
        elif k in ("--fbx", "--glb", "--bind"):
            a[k[2:]] = True; i += 1
        else:
            a["npz"] = k; i += 1
    if not a["npz"] or not a["model"]:
        raise SystemExit("Usage : ... -- fichier_clean.npz --model MODELE.fbx|.blend [--out X.blend] [--fbx] [--glb]")
    return a


def binding_state(o, arm, bone_names):
    """État d'un maillage vis-à-vis de l'armature : (libellé, ok). Sans poids = accessoire rigide (lunettes...) : il doit suivre un os par parenté."""
    mods = [m for m in o.modifiers if m.type == "ARMATURE" and m.object == arm]
    cov = len({g.name for g in o.vertex_groups} & bone_names)
    if mods and cov:
        return "lié à l'armature", True
    if not o.vertex_groups:
        top = o
        while top.parent is not None and top.parent is not arm:
            top = top.parent
        if top.parent is arm and top.parent_type == "BONE" and top.parent_bone in bone_names:
            return f"accessoire rigide fixé à l'os {top.parent_bone} (suit le mouvement, non déformé)", True
        if top.parent is arm:
            return "accessoire enfant de l'objet armature, PAS d'un os : ne suivra pas le mouvement des os", False
        return "NON LIÉ : objet libre, ne suivra pas l'animation", False
    return "NON LIÉ (modificateur Armature absent ou aucun groupe de sommets nommé comme un os)", False


def np3(m):
    return np.array([[m[i][j] for j in range(3)] for i in range(3)], float)


def main():
    a = parse()
    stem = os.path.splitext(os.path.basename(a["npz"]))[0].replace("_clean", "")
    mstem = os.path.splitext(os.path.basename(a["model"]))[0]
    here = os.path.dirname(os.path.abspath(__file__))
    out = os.path.abspath(a["out"] or os.path.join(here, "..", "..", "exports", "blend", f"{stem}_{mstem}.blend"))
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

    arms = [o for o in bpy.data.objects if o.type == "ARMATURE"]
    if not arms:
        raise SystemExit("Aucune armature dans ce fichier")
    arm = prof = pname = None
    for o in arms:
        try:
            pname, prof = detect_profile(o.data.bones, a["profile"])
            arm = o
            break
        except SystemExit as ex:
            err = str(ex)
    if arm is None:
        raise SystemExit(err)
    if pname == "rigify_def":      # rig Rigify généré : on ne garde que les os DEF-* (hiérarchie propre, sans contraintes)
        rd.simplify(arm)
        rd.clean_scene(arm)
    bones = arm.data.bones
    missing = sorted({v for n, (bn, tl) in prof.items() if bn for v in (bn, tl[1] if tl else None) if v and v not in bones})
    if missing:
        raise SystemExit(f"Os absents du modèle : {missing}")
    present = [n for n in rm.NAMES if prof[n][0]]
    skipped = [n for n in rm.NAMES if not prof[n][0]]

    MW = np.array(arm.matrix_world)
    W = MW[:3, :3]
    sc = float(np.linalg.norm(W[:, 0]))
    Wrot = W / sc
    MWinv = np.array(arm.matrix_world.inverted())
    to_world = lambda p: (MW @ np.append(p, 1.0))[:3]
    to_arm = lambda p: (MWinv @ np.append(p, 1.0))[:3]

    def tail_arm(n):
        kind, bn = prof[n][1]
        return np.array(bones[bn].head_local) if kind == "head" else np.array(bones[bn].tail_local)
    head_arm = lambda n: np.array(bones[prof[n][0]].head_local)
    ends_arm = {n: (head_arm(n), tail_arm(n)) for n in present}
    ends_world = {n: (to_world(h), to_world(t)) for n, (h, t) in ends_arm.items()}
    rest_rot = {n: np3(bones[prof[n][0]].matrix_local.to_3x3()) for n in present}
    hips_w = ends_world["Hips"][0]
    top = max(to_world(np.array(b.tail_local))[2] for b in bones)
    print(f"Modèle : {mstem} | profil {pname} | armature « {arm.name} » échelle objet {sc:.3g} | Hips à {hips_w[2]:.2f} m | os le plus haut à {top:.2f} m"
          + (f" | os absents (ignorés) : {', '.join(skipped)}" if skipped else ""))
    # bilan du maillage : est-il lié à l'armature ?
    bone_names = {b.name for b in bones}
    for o in bpy.data.objects:
        if o.type != "MESH":
            continue
        cov = len({g.name for g in o.vertex_groups} & bone_names)
        state, _ = binding_state(o, arm, bone_names)
        print(f"  maillage « {o.name} » : {len(o.data.vertices)} sommets, {cov}/{len(o.vertex_groups)} groupes = os -> {state}")

    J, t, fps, good, info = rm.prepare(a["npz"], a["person"], pitch=a["pitch"], leg_pitch=a["leg_pitch"])
    J[..., 2] += a["lift"]
    T = len(J)
    res = rm.retarget(J, ends_world, rest_rot, W=Wrot, fps=fps)
    Lm = np.linalg.norm(ends_world["LeftUpLeg"][0] - ends_world["LeftLeg"][0]) + np.linalg.norm(ends_world["LeftLeg"][0] - ends_world["LeftFoot"][0])
    Ld = res["lengths"]["thigh"] + res["lengths"]["shin"]
    s = Lm / Ld if a["scale"] else 1.0
    print(f"{T} trames, {fps:.0f} fps | jambe modèle {Lm:.2f} m, danseur {Ld:.2f} m -> échelle de translation {s:.2f}")

    pelvis = rm.skeleton_points(J)["pelvis"]
    p_world = pelvis * s
    root = prof["Hips"][0]
    Rroot = rest_rot["Hips"]
    loc = np.array([(to_arm(p) - head_arm("Hips")) @ Rroot for p in p_world])
    if pname == "rigify_def":
        # L'os Hips de ce rig commence sous les articulations des hanches : c'est leur milieu (le « bassin » du danseur)
        # qui doit suivre la capture. Position rejouée = tête + loc·Rr^T + (Rr·Q·Rr^T)·décalage.
        off = 0.5 * (head_arm("LeftUpLeg") + head_arm("RightUpLeg")) - head_arm("Hips")
        M = Rroot @ rm.quat_to_mat(res["quats"]["Hips"]) @ Rroot.T
        loc = np.array([(to_arm(p) - head_arm("Hips") - M[i] @ off) @ Rroot for i, p in enumerate(p_world)])
        print(f"Racine : os Hips décalé de {np.linalg.norm(off) * 100:.1f} cm sous les hanches -> compensé")

    # contraintes d'os (IK, copie de rotation...) : elles corrigeraient la pose calculée ; on les désactive (non destructif : « mute »)
    n_con = 0
    for pb in arm.pose.bones:
        for c in pb.constraints:
            try:
                c.mute = True
            except Exception:
                c.influence = 0.0
            n_con += 1
    if n_con:
        print(f"{n_con} contrainte(s) d'os désactivée(s) (IK / copie de rotation...) : le mouvement pilote directement les os")

    # animation : on remplace toute animation existante du modèle
    arm.animation_data_clear()
    scene.render.fps = int(round(fps))
    scene.frame_start, scene.frame_end = 1, T
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode="POSE")
    for n in present:
        arm.pose.bones[prof[n][0]].rotation_mode = "QUATERNION"
    for i in range(T):
        for n in present:
            pb = arm.pose.bones[prof[n][0]]
            pb.rotation_quaternion = res["quats"][n][i]
            pb.keyframe_insert("rotation_quaternion", frame=i + 1)
        arm.pose.bones[root].location = Vector(loc[i])
        arm.pose.bones[root].keyframe_insert("location", frame=i + 1)
    # échelle des mains / pieds du modèle (mains et pieds souvent surdimensionnés sur les personnages stylisés)
    for part, val in (("Hand", a["hand"]), ("Foot", a["foot"])):
        if abs(val - 1.0) > 1e-6:
            for S in ("Left", "Right"):
                if S + part in present:
                    pb = arm.pose.bones[prof[S + part][0]]
                    pb.scale = (val, val, val)
                    pb.keyframe_insert("scale", frame=1)
                    pb.keyframe_insert("scale", frame=T)
            print(f"Échelle {'des mains' if part == 'Hand' else 'des pieds'} : x{val:.2f}")
    bpy.ops.object.mode_set(mode="OBJECT")
    if arm.animation_data and arm.animation_data.action:
        arm.animation_data.action.name = f"{stem}_Action"

    # contrôle 1 : Blender rejoue-t-il la pose calculée ? (directions des os en repère monde)
    fk = rm.model_fk_dirs(res, ends_arm, rest_rot)
    worst, worst_at = 0.0, None
    for fr in sorted({0, T // 3, 2 * T // 3, T - 1}):
        scene.frame_set(fr + 1)
        bpy.context.view_layer.update()
        for n in (m for m in rm.LIMB_CHECK if m in present):
            kind, bn = prof[n][1]
            pbn = arm.pose.bones[prof[n][0]]
            h = np.array(pbn.head)
            tl = np.array(arm.pose.bones[bn].head if kind == "head" else pbn.tail)
            d = Wrot @ (tl - h); d /= np.linalg.norm(d)
            e = Wrot @ fk[n][fr]
            dev = np.degrees(np.arccos(np.clip(d @ e, -1, 1)))
            if dev > worst:
                worst, worst_at = dev, (prof[n][0], fr + 1)
    print(f"VERIF Blender vs numpy : écart max {worst:.2f}° -> {'OK' if worst < 0.5 else 'ÉCART ANORMAL (conventions Blender à revoir)'}"
          + ("" if worst < 0.5 else f" | pire os : {worst_at[0]} (trame {worst_at[1]})"))
    if worst >= 0.5:
        ok_bones = [prof[n][0] for n in present]
        print("  os pilotés avec contraintes restantes :", [b for b in ok_bones if len(arm.pose.bones[b].constraints)] or "aucune",
              "| mode de pose :", getattr(arm.data, "pose_position", "?"))
    # contrôle 2 : fidélité au danseur (directions cibles)
    ang = lambda x, y: np.degrees(np.arccos(np.clip(np.sum(x * y, -1), -1, 1)))
    e = np.concatenate([ang(fk[n] @ Wrot.T, res["dirs"][n]) for n in rm.LIMB_CHECK if n in fk])      # fk est dans l'espace armature : -> monde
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
