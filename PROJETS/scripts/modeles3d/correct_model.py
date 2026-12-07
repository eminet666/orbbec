# -*- coding: utf-8 -*-
"""
correct_model.py - Met un modèle riggé « Rigify généré » (os DEF-*) aux normes Mixamo : mixamorig:* , 22 os + 3 os terminaux, maillage conservé.

    python correct_model.py ..\\assets\\3Dmodels\\MODELE.blend [--out ..\\assets\\3Dmodels\\MODELE_mixamo.blend] [--blender "C:\\...\\blender.exe"]

L'original n'est jamais modifié. Étapes (dans la copie de travail) :
  1. rigify_def.simplify / clean_scene : contraintes et drivers retirés, os de contrôle supprimés, hiérarchie DEF-* propre ;
  2. fusion des os en trop, poids ADDITIONNÉS (la somme des poids de chaque sommet est conservée) :
     DEF-spine.005 -> .004 | DEF-pelvis.* -> DEF-spine | DEF-breast.* -> DEF-spine.003 | segments de torsion .001 -> os parent ;
  3. Hips : tête remontée au milieu des articulations des hanches (comme le Hips de Mixamo) ;
  4. os terminaux HeadTop_End, Left/RightHandMiddle1, Left/RightToe_End (non déformants, exigés par le profil Mixamo) ;
  5. renommage en mixamorig:* (os ET groupes de sommets), hiérarchie Mixamo ;
  6. échelle d'objet des maillages pondérés appliquée (ignorée si clés de forme ; accessoires et enfants laissés intacts) ;
  7. contrôles puis enregistrement du .blend.
Autres profils : Mixamo = déjà normé (rien à faire) ; metarig Rigify ou rig inconnu = non pris en charge (message, code 1).
"""
import argparse, glob, os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import numpy as np
import rigmotion as rm
import rig_profiles as rp
import rigify_def as rd

try:
    import bpy
except ImportError:
    bpy = None

PREF = "mixamorig:"
DIR_MODELS = os.path.normpath(os.path.join(HERE, "..", "..", "assets", "3Dmodels"))


# ------------------------------------------------------------------------------ plan (pur, testable sans Blender)
def plan():
    """Renvoie (merge, extend, rename, parents).
    merge : {os DEF fusionné: os DEF cible} | extend : sources dont la queue prolonge la cible
    rename : {os DEF: nom Mixamo} | parents : {os DEF: parent DEF} (hiérarchie Mixamo)."""
    merge, extend = {"DEF-spine.005": "DEF-spine.004"}, {"DEF-spine.005"}
    for sf in ("L", "R"):
        merge[f"DEF-pelvis.{sf}"] = "DEF-spine"
        merge[f"DEF-breast.{sf}"] = "DEF-spine.003"
        for seg in ("thigh", "shin", "upper_arm", "forearm"):
            merge[f"DEF-{seg}.{sf}.001"] = f"DEF-{seg}.{sf}"
            extend.add(f"DEF-{seg}.{sf}.001")
    prof = rd.profile()
    rename = {prof[n][0]: PREF + n for n in rm.NAMES}
    parents = {prof[n][0]: prof[rm.PARENT[n]][0] for n in rm.NAMES if rm.PARENT[n]}
    return merge, extend, rename, parents


def mixamo_leaf_bones():
    """(nom, os parent Mixamo, os de référence dont la QUEUE donne la tête, longueur relative)."""
    L = [("HeadTop_End", "Head", "Head", 0.25)]
    for S in ("Left", "Right"):
        L += [(S + "HandMiddle1", S + "Hand", S + "Hand", 0.3), (S + "Toe_End", S + "ToeBase", S + "ToeBase", 0.3)]
    return L


def merge_weights(vgroups, vertices, mapping):
    """Ajoute les poids des groupes source à ceux des groupes cible, puis supprime les sources. Renvoie le nombre de sommets touchés.
    vgroups : mesh.vertex_groups ; vertices : mesh.data.vertices ; mapping : {nom source: nom cible}."""
    idx = {g.name: g.index for g in vgroups}
    srcs = {idx[s]: d for s, d in mapping.items() if s in idx}
    if not srcs:
        return 0
    touched = 0
    for v in vertices:
        add = {}
        for g in v.groups:
            if g.group in srcs:
                add[srcs[g.group]] = add.get(srcs[g.group], 0.0) + g.weight
        for d, w in add.items():
            if d not in idx:
                idx[d] = vgroups.new(name=d).index
            vgroups[idx[d]].add([v.index], w, "ADD")
        touched += bool(add)
    for s in [s for s in mapping if s in idx and idx[s] in srcs]:
        vgroups.remove(vgroups[s])
    return touched


# ------------------------------------------------------------------------------ côté Blender
def normalize(src, out):
    from mathutils import Vector, Matrix
    bpy.ops.wm.read_factory_settings(use_empty=True)
    ext = os.path.splitext(src)[1].lower()
    if ext == ".fbx":
        bpy.ops.import_scene.fbx(filepath=src)
    elif ext == ".blend":
        bpy.ops.wm.open_mainfile(filepath=src)
    else:
        sys.exit("Modèle .fbx ou .blend attendu")
    arms = [o for o in bpy.data.objects if o.type == "ARMATURE"]
    if not arms:
        sys.exit("Aucune armature dans ce fichier")
    arm = pname = None
    for o in arms:
        r = rp.detect_profile([b.name for b in o.data.bones])
        if r:
            arm, (pname, _) = o, r
            break
    if arm is None:
        sys.exit("Rig non reconnu : seule la normalisation d'un rig Rigify généré (os DEF-*) est prise en charge")
    if pname == "mixamo":
        print("Ce modèle est déjà au format Mixamo : rien à faire, aucun fichier écrit.")
        return False
    if pname != "rigify_def":
        sys.exit(f"Profil « {pname} » non pris en charge : seule la normalisation d'un rig Rigify généré (os DEF-*) est disponible")
    sc = np.linalg.norm(np.array(arm.matrix_world)[:3, :3], axis=0)
    if abs(sc.mean() - 1) > 1e-3:
        print(f"Avertissement : échelle de l'objet armature {sc.mean():.3g} (non 1) : appliquez-la dans Blender avant normalisation")

    merge, extend, rename, parents = plan()
    rd.simplify(arm)
    rd.clean_scene(arm)
    skinned = [o for o in bpy.data.objects if o.type == "MESH" and o.vertex_groups]

    # 2a. poids : fusion
    present = {b.name for b in arm.data.bones}
    todo = {s: d for s, d in merge.items() if s in present and d in present}
    for o in skinned:
        n = merge_weights(o.vertex_groups, o.data.vertices, todo)
        print(f"Maillage « {o.name} » : poids fusionnés sur {n} sommet(s) ({len(todo)} os fusionnés)")
    # accessoires collés à un os qui va disparaître : os cible, sans bouger dans l'espace
    for o in bpy.data.objects:
        if o.parent is arm and o.parent_type == "BONE" and o.parent_bone in todo:
            wm = o.matrix_world.copy()
            o.parent_bone = todo[o.parent_bone]
            o.matrix_world = wm

    # 2b-5. os
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode="EDIT")
    eb = arm.data.edit_bones
    for s, d in todo.items():
        if s in extend:
            eb[d].tail = eb[s].tail.copy()
    for b in list(eb):
        if b.parent and b.parent.name in todo:
            b.parent = eb[todo[b.parent.name]]
    for s in todo:
        eb.remove(eb[s])
    hips, lu, ru = eb["DEF-spine"], eb["DEF-thigh.L"], eb["DEF-thigh.R"]
    mid = (lu.head + ru.head) * 0.5
    if (hips.tail - mid).dot(hips.tail - hips.head) > 0 and (hips.tail - mid).length > 0.01:
        shift = (mid - hips.head).length
        hips.head = mid
        print(f"Hips : tête remontée de {shift * 100:.1f} cm, au milieu des articulations des hanches")
    for d, par in parents.items():
        if d in eb and par in eb:
            eb[d].parent, eb[d].use_connect = eb[par], False
    inv = {v: k for k, v in rename.items()}
    for name, parent, ref, rel in mixamo_leaf_bones():
        rb = eb[inv[PREF + ref]]
        v = rb.tail - rb.head
        nb = eb.new(PREF + name)
        nb.head, nb.tail = rb.tail.copy(), rb.tail + v * rel
        nb.parent, nb.use_connect, nb.use_deform = eb[inv[PREF + parent]], False, False
    bpy.ops.object.mode_set(mode="OBJECT")

    # 5. renommage : Blender renomme aussi les groupes de sommets homonymes ; filet de sécurité pour ceux restés à l'ancien nom
    for old, new in rename.items():
        arm.data.bones[old].name = new
    for o in skinned:
        for old, new in rename.items():
            g = o.vertex_groups.get(old)
            if g and new not in o.vertex_groups:
                g.name = new
    extra = sorted(b.name for b in arm.data.bones if not b.name.startswith(PREF))
    if extra:
        print("Avertissement : os restants non convertis (conservés tels quels) :", ", ".join(extra))

    # 6. échelle d'objet des maillages PONDÉRÉS appliquée dans les sommets. Les accessoires (sans poids) sont laissés intacts :
    #    appliquer l'échelle d'un parent déformerait ses enfants (lunettes...). Les enfants éventuels gardent leur place dans l'espace.
    for o in skinned:
        s = np.array(o.scale)
        if np.abs(s - 1).max() < 1e-6:
            continue
        if o.data.shape_keys:
            print(f"Avertissement : « {o.name} » a des clés de forme : échelle {s.round(4).tolist()} non appliquée")
            continue
        bpy.context.view_layer.update()
        kids = [(c, c.matrix_world.copy()) for c in o.children]
        o.data.transform(Matrix.Diagonal(Vector((s[0], s[1], s[2], 1.0))))
        o.scale = (1.0, 1.0, 1.0)
        bpy.context.view_layer.update()
        for c, wm in kids:
            c.matrix_world = wm
        print(f"Maillage « {o.name} » : échelle {s.round(4).tolist()} appliquée")

    # 7. contrôles
    names = {b.name for b in arm.data.bones}
    r = rp.detect_profile(names)
    ok_prof = bool(r) and r[0] == "mixamo"
    missing = []
    if ok_prof:
        prof = r[1]
        missing = sorted({v for n, (bn, tl) in prof.items() if bn for v in (bn, tl[1] if tl else None) if v and v not in names})
    print(f"CONTRÔLE profil : {'mixamo reconnu' if ok_prof else 'NON RECONNU'} | os absents : {missing or 'aucun'} | {len(names)} os")
    for o in skinned:
        orphan = sum(1 for v in o.data.vertices if sum(g.weight for g in v.groups) < 1e-6)
        stale = [g.name for g in o.vertex_groups if g.name not in names]
        print(f"CONTRÔLE « {o.name} » : {orphan} sommet(s) sans poids | groupes sans os : {stale or 'aucun'}")
    if not ok_prof or missing:
        sys.exit("Normalisation incomplète : rien enregistré")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=out)
    print("Fichier .blend :", out)
    print("Vérifiez-le avec « Vérifier le modèle », puis utilisez-le comme modèle.")
    return True


def main_blender():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    if not argv:
        sys.exit("Usage : ... -- MODELE.fbx|.blend [--out X.blend]")
    src, out = os.path.abspath(argv[0]), None
    if "--out" in argv:
        out = os.path.abspath(argv[argv.index("--out") + 1])
    out = out or os.path.join(DIR_MODELS, os.path.splitext(os.path.basename(src))[0] + "_mixamo.blend")
    if os.path.normcase(out) == os.path.normcase(src):
        sys.exit("Le fichier de sortie ne doit pas être l'original")
    print(f"Normalisation Mixamo : {src}")
    normalize(src, out)
    sys.exit(0)


def main_plain():
    ap = argparse.ArgumentParser(description="Normalise un modèle Rigify généré en convention Mixamo")
    ap.add_argument("model")
    ap.add_argument("--out", default=None)
    ap.add_argument("--blender", default=None)
    a = ap.parse_args()
    if not os.path.isfile(a.model):
        print(f"Fichier introuvable : {a.model}")
        return 1
    exe = a.blender or next(iter(sorted(glob.glob(r"C:\Program Files\Blender Foundation\Blender*\blender.exe"), reverse=True)), None)
    if not exe or not os.path.isfile(exe):
        print("Blender introuvable : utilisez --blender CHEMIN\\blender.exe")
        return 1
    cmd = [exe, "--background", "--python", os.path.abspath(__file__), "--", os.path.abspath(a.model)]
    if a.out:
        cmd += ["--out", os.path.abspath(a.out)]
    print(" ".join(cmd))
    return subprocess.call(cmd)


if __name__ == "__main__" or bpy is not None:
    if bpy is not None:
        main_blender()
    else:
        sys.exit(main_plain())
