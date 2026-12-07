# -*- coding: utf-8 -*-
"""
check_model.py - Diagnostic (lecture seule) d'un modèle riggé avant le transfert de mouvement. Ne modifie aucun fichier.

    python check_model.py ..\\assets\\3Dmodels\\MODELE.fbx [--blender "C:\\...\\blender.exe"]

Lancé avec Python : relance Blender en arrière-plan sur ce même fichier (comme make_model.py).
Contrôles : profil d'os reconnu, os manquants, hiérarchie (Mixamo), échelle/rotation de l'objet, taille et unités,
sol, orientation (face à -Y), T-pose (bras, jambes), liaison maillage <-> armature (modificateur, groupes, parent).
Chaque ligne : [OK] / [ATTENTION] / [ÉCHEC] + piste de correction. Code retour : 0 = exploitable (avec ou sans réserves), 1 = à corriger.
"""
import argparse, glob, os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import numpy as np
import rigmotion as rm
import rig_profiles as rp

try:
    import bpy
except ImportError:
    bpy = None

OK, WARN, FAIL = "OK", "ATTENTION", "ÉCHEC"
UP = np.array([0.0, 0.0, 1.0])
unit = lambda v: v / max(float(np.linalg.norm(v)), 1e-9)


# ------------------------------------------------------------------------------ contrôles purs (testables sans Blender)
def geometry_checks(E):
    """E : {nom rigmotion: (tête monde, queue monde)} (repère Blender : Z haut). Renvoie [(niveau, message)]."""
    out = []
    pts = np.array([p for h, t in E.values() for p in (h, t)])
    zmin, H = float(pts[:, 2].min()), float(pts[:, 2].max() - pts[:, 2].min())
    out.append((OK if 0.8 <= H <= 2.5 else WARN,
                f"taille des os : {H:.2f} m" + ("" if 0.8 <= H <= 2.5 else " -> unités douteuses (cm au lieu de m ?) ; appliquer l'échelle dans Blender")))
    out.append((OK if abs(zmin) <= 0.1 else WARN,
                f"pieds (os le plus bas) à Z = {zmin:+.2f} m" + ("" if abs(zmin) <= 0.1 else
                " -> le sol de la capture est à Z = 0 : recaler le modèle ou régler « Décalage vertical »")))
    left = E["LeftUpLeg"][0] - E["RightUpLeg"][0]
    left = unit(np.array([left[0], left[1], 0.0]))
    face = np.cross(left, UP)
    fa = float(np.degrees(np.arccos(np.clip(face @ np.array([0.0, -1.0, 0.0]), -1, 1))))
    out.append((OK if fa <= 15 else WARN, f"orientation : regarde vers ({face[0]:+.2f}, {face[1]:+.2f}), écart {fa:.0f}° avec -Y"
                + ("" if fa <= 15 else " -> attendu : face à -Y, gauche = +X (convention Blender / rigmotion)")))
    devs, msgs = [], []
    for S, sign in (("Left", 1.0), ("Right", -1.0)):
        h, t = E[S + "Arm"]
        d = unit(t - h)
        dev = float(np.degrees(np.arccos(np.clip(d @ (sign * left), -1, 1))))
        elev = float(np.degrees(np.arcsin(np.clip(d[2], -1, 1))))
        devs.append(dev)
        if dev > 15:
            msgs.append(f"bras {S} à {dev:.0f}° de l'horizontale latérale (élévation {elev:+.0f}°)")
    out.append((OK if not msgs else WARN, f"bras : écart max à la T-pose {max(devs):.0f}°" +
                ("" if not msgs else " -> " + " ; ".join(msgs) + " (A-pose ou autre : tolérable, les membres suivent le danseur ; le tronc garde la posture du modèle)")))
    lv = []
    for S in ("Left", "Right"):
        d = unit(E[S + "Foot"][0] - E[S + "UpLeg"][0])
        lv.append(float(np.degrees(np.arccos(np.clip(-d[2], -1, 1)))))
    out.append((OK if max(lv) <= 12 else WARN, f"jambes : écart max à la verticale {max(lv):.0f}°" +
                ("" if max(lv) <= 12 else " -> jambes écartées ou pliées au repos")))
    return out


def parent_issues(prof, bones):
    """Os dont le parent n'est pas celui d'une chaîne humanoïde (rigmotion.PARENT). bones : {nom: objet avec .parent.name}."""
    bad = []
    for n in rm.NAMES:
        bn, p = prof[n][0], rm.PARENT[n]
        while p and not prof[p][0]:
            p = rm.PARENT[p]
        if not bn or not p:
            continue
        got = bones[bn].parent.name if bones[bn].parent else None
        if got != prof[p][0]:
            bad.append(f"{bn} (parent : {got}, attendu : {prof[p][0]})")
    return bad


def verdict(lines):
    if any(l == FAIL for l, _ in lines):
        return "À CORRIGER", 1
    if any(l == WARN for l, _ in lines):
        return "EXPLOITABLE AVEC RÉSERVES", 0
    return "EXPLOITABLE", 0


def show(lines):
    for lvl, msg in lines:
        print(f"[{lvl}] {msg}")


# ------------------------------------------------------------------------------ côté Blender
def inspect(path):
    out = []
    bpy.ops.wm.read_factory_settings(use_empty=True)
    ext = os.path.splitext(path)[1].lower()
    if ext == ".fbx":
        bpy.ops.import_scene.fbx(filepath=path)
    elif ext == ".blend":
        bpy.ops.wm.open_mainfile(filepath=path)
    else:
        return [(FAIL, "modèle .fbx ou .blend attendu")]
    arms = [o for o in bpy.data.objects if o.type == "ARMATURE"]
    if not arms:
        return [(FAIL, "aucune armature dans ce fichier")]
    arm = prof = pname = None
    for o in arms:
        r = rp.detect_profile([b.name for b in o.data.bones])
        if r:
            arm, (pname, prof) = o, r
            break
    if arm is None:
        names = sorted(b.name for b in arms[0].data.bones)
        return [(FAIL, f"rig non reconnu (ni Mixamo ni Rigify). {len(names)} os, par ex. : " + ", ".join(names[:25])
                 + " -> renommer en convention Mixamo (étape « Normaliser »)")]
    bones = arm.data.bones
    out.append((OK, f"armature « {arm.name} » : profil {pname}, {len(bones)} os"))

    names = {b.name for b in bones}
    missing = sorted({v for n, (bn, tl) in prof.items() if bn for v in (bn, tl[1] if tl else None) if v and v not in names})
    if missing:
        out.append((FAIL, f"os absents du modèle : {missing}"))
    skipped = [n for n in rm.NAMES if not prof[n][0]]
    if skipped:
        out.append((OK, f"os absents sans gravité (ignorés) : {', '.join(skipped)}"))

    MW = np.array(arm.matrix_world)
    W = MW[:3, :3]
    cols = np.linalg.norm(W, axis=0)
    rot = float(np.degrees(np.arccos(np.clip((np.trace(W / cols.mean()) - 1) / 2, -1, 1))))
    uniform = float(cols.max() / max(cols.min(), 1e-12)) < 1.001
    out.append((OK if uniform else WARN, f"objet armature : échelle {cols.mean():.3g}, rotation {rot:.0f}°" +
                ("" if uniform else " -> échelle non uniforme : appliquer l'échelle (Ctrl+A) dans Blender")))
    ncon = sum(len(pb.constraints) for pb in arm.pose.bones)
    out.append((OK, f"{ncon} contrainte(s) d'os (désactivées au transfert)"))

    if not missing:
        to_world = lambda p: (MW @ np.append(np.array(p), 1.0))[:3]
        E = {}
        for n in rm.NAMES:
            bn, tl = prof[n]
            if not bn:
                continue
            tail = bones[tl[1]].head_local if tl[0] == "head" else bones[tl[1]].tail_local
            E[n] = (to_world(bones[bn].head_local), to_world(tail))
        out += geometry_checks(E)
        if pname == "mixamo":
            bad = parent_issues(prof, bones)
            out.append((OK if not bad else WARN, "hiérarchie humanoïde correcte" if not bad else
                        "hiérarchie non standard : " + " ; ".join(bad[:6]) + (" ..." if len(bad) > 6 else "")))

    meshes = [o for o in bpy.data.objects if o.type == "MESH"]
    widgets = [o for o in meshes if o.name.startswith("WGT")]          # formes d'affichage des contrôles Rigify
    meshes = [o for o in meshes if o not in widgets]
    if widgets:
        out.append((OK, f"{len(widgets)} forme(s) de contrôle WGT-* ignorée(s) (supprimées au transfert)"))
    props = [o.name for o in meshes if not o.vertex_groups]           # sans poids : accessoire rigide, pas un maillage déformé
    if props:
        out.append((OK, f"{len(props)} accessoire(s) sans poids ({', '.join(props[:4])}{' ...' if len(props) > 4 else ''}) : suivent un os, non déformés"))
    skinned = [o for o in meshes if o.vertex_groups]
    bound = 0
    for o in skinned:
        mods = [m for m in o.modifiers if m.type == "ARMATURE" and m.object == arm]
        cov = len({g.name for g in o.vertex_groups} & names)
        ng = len(o.vertex_groups)
        par = "parent = armature" if o.parent == arm else f"parent = {o.parent.name if o.parent else 'aucun'}"
        sc = np.array(o.scale)
        if np.abs(sc - 1).max() > 1e-3 and sc.max() / max(sc.min(), 1e-12) < 1.001:
            par += f", échelle objet {sc[0]:.3g} (uniforme, gérée par Blender)"
        issues = []
        if not mods:
            issues.append("modificateur Armature absent ou pointant vers une autre armature")
        elif not (mods[0].show_viewport and mods[0].show_render):
            issues.append("modificateur Armature désactivé")
        if cov == 0:
            issues.append("aucun groupe de sommets ne porte le nom d'un os")
        elif cov < 0.5 * ng:
            issues.append(f"seulement {cov}/{ng} groupes correspondent à des os")
        if o.parent != arm:
            issues.append("pas enfant de l'armature")
        elif o.parent_type == "BONE":
            issues.append(f"parenté à l'os {o.parent_bone} (ne se déforme pas)")
        if np.abs(sc - 1).max() > 1e-3 and sc.max() / max(sc.min(), 1e-12) >= 1.001:
            issues.append(f"échelle non uniforme {sc.round(3).tolist()} : appliquer l'échelle (Ctrl+A)")
        if mods and cov:
            bound += 1
        out.append((WARN if issues else OK, f"maillage « {o.name} » : {len(o.data.vertices)} sommets, {cov}/{ng} groupes = os, {par}"
                    + ("" if not issues else " -> " + " ; ".join(issues))))
    if skinned and not bound:
        out.append((FAIL, "aucun maillage pondéré n'est lié à l'armature : l'animation ne déformerait rien"))
    if not skinned:
        out.append((WARN, "aucun maillage pondéré dans le fichier (armature seule ou accessoires rigides)"))
    return out


def main_blender():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    if not argv:
        sys.exit("Usage : ... -- MODELE.fbx|.blend")
    path = os.path.abspath(argv[0])
    print(f"Diagnostic du modèle : {path}")
    lines = inspect(path)
    show(lines)
    text, rc = verdict(lines)
    print(f"\nVERDICT : {text}")
    sys.exit(rc)


def main_plain():
    ap = argparse.ArgumentParser(description="Diagnostic d'un modèle riggé (lecture seule)")
    ap.add_argument("model")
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
    print(" ".join(cmd))
    return subprocess.call(cmd)


if __name__ == "__main__" or bpy is not None:
    if bpy is not None:
        main_blender()
    else:
        sys.exit(main_plain())
