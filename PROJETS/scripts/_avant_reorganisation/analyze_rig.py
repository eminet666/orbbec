# -*- coding: utf-8 -*-
"""
analyze_rig.py - Analyse un fichier .blend (armature, os, hiérarchie, échelle, pose de repos) pour préparer le
transfert d'un mouvement capturé sur ce modèle. À lancer AVEC BLENDER, sans l'ouvrir :

  "C:\\Program Files\\Blender Foundation\\Blender 5.0\\blender.exe" --background MON_MODELE.blend ^
        --python analyze_rig.py -- --out rig_report

Écrit  rig_report.txt  (à me coller dans la conversation) et  rig_report.json  (détails des os).
Le fichier .blend n'est PAS modifié.
"""
import sys, os, json, math, re

try:
    import bpy
except ImportError:                      # permet de tester les fonctions de nommage hors de Blender
    bpy = None

FINGER = ("thumb", "index", "middle", "ring", "pinky", "little", "finger", "f_")
# (clé, mots-clés, mots exclus) ; testés dans l'ordre : le premier qui correspond gagne
RULES = [
    ("hips", ("hips", "pelvis"), ()),
    ("thigh", ("upleg", "thigh", "upperleg", "up_leg"), ()),
    ("forearm", ("forearm", "lowerarm", "lower_arm", "fore_arm"), ()),
    ("upperarm", ("upperarm", "upper_arm", "uparm"), ("fore", "lower")),
    ("shoulder", ("shoulder", "clavicle"), ()),
    ("hand", ("hand", "wrist"), FINGER),
    ("foot", ("foot", "ankle"), ("toe",)),
    ("toe", ("toe", "ball"), ()),
    ("shin", ("shin", "calf", "lowerleg", "lower_leg", "leg"), ("up", "thigh")),
    ("neck", ("neck",), ()),
    ("head", ("head",), ("top", "end")),
    ("spine", ("spine", "chest", "torso"), ()),
]


def strip_name(name):
    """Nom sans préfixe Mixamo/Rigify : 'mixamorig:LeftArm' -> 'leftarm' ; 'DEF-upper_arm.L' -> 'upper_arm.l'."""
    n = re.sub(r"^(mixamorig\d*[:_]|def[-_]|bip\d*[ _])", "", name, flags=re.I)
    return n.lower()


def side_of(name):
    n = strip_name(name)
    if re.search(r"(^left|^l[_.\-]|[._\-]l$|[._\-]l[._\-]|left)", n):
        return "L"
    if re.search(r"(^right|^r[_.\-]|[._\-]r$|[._\-]r[._\-]|right)", n):
        return "R"
    return ""


def classify(name):
    """Rôle humanoïde probable d'un os, ou None."""
    n = strip_name(name)
    core = re.sub(r"(left|right|[._\-][lr]$|^[lr][._\-])", "", n).strip("._-")
    if re.fullmatch(r"arm\d*", core):                      # Mixamo : « Arm » = bras (haut du bras)
        return "upperarm"
    for key, words, excl in RULES:
        if any(w in n for w in words) and not any(e in n for e in excl):
            if key in ("hand", "foot") and any(f in n for f in FINGER):
                continue
            return key
    return None


def convention(names):
    low = [n.lower() for n in names]
    if any(n.startswith("mixamorig") for n in low):
        return "Mixamo (préfixe mixamorig:)"
    if any(n.startswith(("def-", "org-", "mch-")) for n in low):
        return "Rigify (os DEF-/ORG-/MCH-)"
    if any(n.startswith("bip") for n in low):
        return "Biped (3ds Max)"
    if any("j_bip" in n for n in low):
        return "VRM / Unity (J_Bip)"
    if any(re.match(r"^(upper_?arm|thigh)[._]?[lr]$", n) for n in low):
        return "Convention Blender (.L / .R)"
    return "inconnue (noms personnalisés)"


def tree_lines(bones):
    kids = {}
    for b in bones:
        kids.setdefault(b["parent"], []).append(b)
    out = []

    def rec(parent, depth):
        for b in kids.get(parent, []):
            out.append("  " * depth + f"{b['name']}  [{b['length_m']:.3f} m{'' if b['deform'] else ', non déformant'}]")
            rec(b["name"], depth + 1)
    rec(None, 0)
    return out


def analyze_armature(obj):
    arm = obj.data
    mw = obj.matrix_world
    bones = []
    for b in arm.bones:
        h, t = mw @ b.head_local, mw @ b.tail_local
        bones.append(dict(
            name=b.name, parent=b.parent.name if b.parent else None, deform=bool(b.use_deform),
            head=[round(float(x), 4) for x in h], tail=[round(float(x), 4) for x in t],
            length_m=round(float((t - h).length), 4),
            role=classify(b.name), side=side_of(b.name),
            matrix_local=[[round(float(x), 5) for x in row] for row in b.matrix_local],
        ))
    return bones


def humanoid_map(bones):
    """Pour chaque rôle et côté, l'os déformant le plus proche de la racine."""
    found = {}
    depth = {}
    byname = {b["name"]: b for b in bones}

    def d(b):
        k = 0
        while b["parent"]:
            b = byname[b["parent"]]
            k += 1
        return k
    for b in bones:
        if b["role"] is None or not b["deform"] and any(x["deform"] for x in bones):
            continue
        key = (b["role"], b["side"] if b["role"] not in ("hips", "spine", "neck", "head") else "")
        dd = d(b)
        if key not in found or dd < depth[key]:
            found[key], depth[key] = b, dd
    return found


def pose_type(found):
    """T-pose / A-pose / bras le long du corps d'après l'angle de l'avant-bras gauche par rapport à l'horizontale."""
    u, f = found.get(("upperarm", "L")), found.get(("forearm", "L")) or found.get(("hand", "L"))
    if not u:
        return "indéterminée (bras non identifiés)"
    v = [u["tail"][i] - u["head"][i] for i in range(3)]
    ang = math.degrees(math.atan2(-v[2], math.hypot(v[0], v[1]) + 1e-9))     # + = vers le bas
    if ang < 15:
        return f"T-pose (bras à {ang:.0f}° sous l'horizontale)"
    if ang < 60:
        return f"A-pose (bras à {ang:.0f}° sous l'horizontale)"
    return f"bras le long du corps ({ang:.0f}° sous l'horizontale)"


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    out = "rig_report"
    if "--out" in argv:
        out = argv[argv.index("--out") + 1]
    base = bpy.data.filepath or "scene"
    out_dir = os.path.dirname(os.path.abspath(base))
    out = out if os.path.isabs(out) else os.path.join(out_dir, out)
    L = []
    P = L.append
    sc = bpy.context.scene
    P("=" * 72)
    P(f"Blender {bpy.app.version_string} | fichier : {os.path.basename(bpy.data.filepath)}")
    P(f"Unités : système {sc.unit_settings.system}, échelle {sc.unit_settings.scale_length}, longueur {sc.unit_settings.length_unit}")
    P(f"Images/s de la scène : {sc.render.fps} | actions : {len(bpy.data.actions)}")
    kinds = {}
    for o in bpy.data.objects:
        kinds[o.type] = kinds.get(o.type, 0) + 1
    P("Objets : " + ", ".join(f"{k} {v}" for k, v in sorted(kinds.items())))
    arms = [o for o in bpy.data.objects if o.type == "ARMATURE"]
    meshes = [o for o in bpy.data.objects if o.type == "MESH"]
    report = {"blender": bpy.app.version_string, "armatures": {}}
    if not arms:
        P("AUCUNE ARMATURE dans ce fichier : il faut un modèle riggé (ou un rig à créer).")
    for obj in arms:
        bones = analyze_armature(obj)
        found = humanoid_map(bones)
        P("-" * 72)
        P(f"ARMATURE « {obj.name} » : {len(bones)} os dont {sum(b['deform'] for b in bones)} déformants")
        P(f"  convention de noms : {convention([b['name'] for b in bones])}")
        P(f"  échelle objet {tuple(round(float(x), 3) for x in obj.scale)} (doit être 1,1,1 : sinon « Apply Scale »)")
        P(f"  rotation objet {tuple(round(math.degrees(float(x)), 1) for x in obj.rotation_euler)} deg")
        zs = [b["head"][2] for b in bones] + [b["tail"][2] for b in bones]
        P(f"  hauteur des os : de {min(zs):.2f} à {max(zs):.2f} m (taille ≈ {max(zs) - min(zs):.2f} m)")
        P(f"  pose de repos : {pose_type(found)}")
        cons = sum(len(pb.constraints) for pb in obj.pose.bones) if obj.pose else 0
        P(f"  contraintes sur les os : {cons}" + (" (IK/copies : le transfert devra en tenir compte)" if cons else ""))
        modes = {}
        for pb in (obj.pose.bones if obj.pose else []):
            modes[pb.rotation_mode] = modes.get(pb.rotation_mode, 0) + 1
        P(f"  modes de rotation : {modes}")
        ad = obj.animation_data
        P(f"  animation : {ad.action.name if ad and ad.action else 'aucune action active'}")
        P("  correspondance humanoïde détectée (rôle, côté -> os) :")
        for role in ("hips", "spine", "neck", "head", "shoulder", "upperarm", "forearm", "hand", "thigh", "shin", "foot", "toe"):
            sides = ("",) if role in ("hips", "spine", "neck", "head") else ("L", "R")
            for s in sides:
                b = found.get((role, s))
                P(f"    {role:10s} {s or ' ':1s} -> {b['name'] if b else 'NON TROUVÉ'}")
        miss = [r for r in ("hips", "upperarm", "forearm", "hand", "thigh", "shin", "foot")
                if not found.get((r, "L" if r not in ("hips",) else ""))]
        if miss:
            P(f"  ATTENTION : rôles non identifiés par le nom : {', '.join(miss)} -> correspondance à faire à la main")
        P("  hiérarchie (os, longueur) :")
        for ln in tree_lines(bones)[:150]:
            P("    " + ln)
        if len(bones) > 150:
            P(f"    ... ({len(bones) - 150} autres lignes, voir le .json)")
        report["armatures"][obj.name] = bones
    P("-" * 72)
    for m in meshes[:12]:
        mods = [f"{x.type}" + (f"→{x.object.name}" if getattr(x, 'object', None) is not None else "") for x in m.modifiers]
        sk = len(m.data.shape_keys.key_blocks) if m.data.shape_keys else 0
        P(f"MAILLAGE « {m.name} » : {len(m.data.vertices)} sommets, {len(m.vertex_groups)} groupes de sommets, "
          f"{sk} shape keys, modificateurs {mods or 'aucun'}, dimensions {tuple(round(float(x), 2) for x in m.dimensions)} m, "
          f"parent {m.parent.name if m.parent else 'aucun'}")
    if len(meshes) > 12:
        P(f"... {len(meshes) - 12} autres maillages")
    P("=" * 72)
    text = "\n".join(L)
    with open(out + ".txt", "w", encoding="utf-8") as f:
        f.write(text)
    with open(out + ".json", "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=1)
    print(text)
    print(f"\nRapport écrit : {out}.txt et {out}.json")


if bpy is not None:
    main()
