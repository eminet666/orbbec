# -*- coding: utf-8 -*-
"""
fix_rig.py - Corrige dans le .blend les problèmes repérés par rig_report.txt (Pinoc_Oiseau.blend) :
  1. modificateurs ARMATURE sans objet (Bec.001, ChapeauPinoc, CorpsPino_EssaiNoir, NezPinochio...)
     -> rattachés à l'armature dont les os correspondent aux groupes de sommets du maillage.
  2. signale (sans rien modifier) les maillages à l'échelle objet != 1 et les maillages > 5 m (ailes : 28 à 41 m
     pour un perso de 1,75 m), car la bonne correction dépend de ton intention.

Par défaut : SIMULATION (rien n'est écrit). Avec --apply : corrige et enregistre une COPIE « _fixed.blend ».
L'original n'est jamais modifié.

  "C:\\Program Files\\Blender Foundation\\Blender 5.0\\blender.exe" --background Pinoc_Oiseau.blend ^
        --python fix_rig.py -- --apply
"""
import sys, os
import bpy

APPLY = "--apply" in sys.argv
MIN_SCORE = 0.6          # part minimale des groupes de sommets retrouvés comme os dans l'armature choisie
MAX_SIZE_M = 5.0         # au-delà, un maillage est signalé comme suspect

L = []
P = L.append


def best_armature(mesh_obj, armatures):
    """(armature, score) : l'armature dont les os couvrent le mieux les groupes de sommets ; None si ex aequo."""
    groups = {vg.name for vg in mesh_obj.vertex_groups}
    if not groups:
        return None, 0.0
    scores = sorted(((len(groups & {b.name for b in a.data.bones}) / len(groups), a) for a in armatures),
                    key=lambda t: -t[0])
    top = scores[0]
    if top[0] < MIN_SCORE or (len(scores) > 1 and scores[1][0] == top[0]):
        return None, top[0]
    return top[1], top[0]


def fix_armature_modifiers():
    armatures = [o for o in bpy.data.objects if o.type == "ARMATURE"]
    n_fix = n_skip = 0
    for m in (o for o in bpy.data.objects if o.type == "MESH"):
        for mod in m.modifiers:
            if mod.type != "ARMATURE" or mod.object is not None:
                continue
            arm, score = best_armature(m, armatures)
            if arm is None:
                n_skip += 1
                P(f"  [À FAIRE À LA MAIN] {m.name} : modificateur « {mod.name} » sans armature "
                  f"(meilleur score {score:.0%}, {len(m.vertex_groups)} groupes)")
                continue
            P(f"  [{'CORRIGÉ' if APPLY else 'SERAIT CORRIGÉ'}] {m.name} : « {mod.name} » -> {arm.name} (score {score:.0%})")
            if APPLY:
                mod.object = arm
            n_fix += 1
    P(f"  => {n_fix} modificateur(s) {'rattaché(s)' if APPLY else 'à rattacher'}, {n_skip} à traiter à la main")


def report_scale_and_size():
    for m in (o for o in bpy.data.objects if o.type == "MESH"):
        sc = tuple(round(float(x), 4) for x in m.scale)
        if any(abs(x - 1.0) > 1e-4 for x in sc):
            P(f"  [ÉCHELLE] {m.name} : échelle objet {sc} (Ctrl+A > Scale après vérification des shape keys/modificateurs)")
        dim = max(m.dimensions)
        if dim > MAX_SIZE_M:
            P(f"  [TAILLE] {m.name} : {dim:.1f} m (perso ≈ 1,75 m), parent {m.parent.name if m.parent else 'aucun'}, "
              f"{len(m.vertex_groups)} groupes de sommets -> à redimensionner ou à lier à l'armature selon l'usage")


def main():
    P("=" * 72)
    P(f"fix_rig.py - {'MODE APPLIQUER' if APPLY else 'SIMULATION (ajoute --apply pour corriger)'}")
    P("1. Modificateurs ARMATURE sans objet")
    fix_armature_modifiers()
    P("2. Échelles et tailles suspectes (signalement seul)")
    report_scale_and_size()
    P("=" * 72)
    print("\n".join(L))
    base = bpy.data.filepath
    out_txt = os.path.splitext(base)[0] + "_fix_report.txt"
    with open(out_txt, "w", encoding="utf-8") as f:
        f.write("\n".join(L))
    if APPLY:
        out = os.path.splitext(base)[0] + "_fixed.blend"
        bpy.ops.wm.save_as_mainfile(filepath=out, copy=True)
        print(f"Copie corrigée enregistrée : {out}")
    print(f"Rapport : {out_txt}")


main()
