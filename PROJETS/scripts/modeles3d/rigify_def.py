# -*- coding: utf-8 -*-
"""
rigify_def.py - Support des rigs Rigify GÉNÉRÉS (os DEF-*, ORG-*, MCH-*, contrôles) pour npz_to_model.py.

Problème : dans un rig généré, les os qui déforment le maillage (DEF-*) sont pilotés par des contraintes vers des os de
contrôle, et leur hiérarchie n'est pas une chaîne propre (DEF-thigh.L a pour parent ORG-spine, DEF-upper_arm.L a pour
parent ORG-shoulder.L...). Le transfert de mouvement suppose une hiérarchie squelette classique.

Solution (dans la COPIE de travail, l'original n'est jamais modifié) :
  1. supprimer animations/drivers et contraintes ;
  2. donner aux os DEF-* une hiérarchie humanoïde propre (bassin -> colonne -> épaules -> bras ; bassin -> jambes) ;
  3. supprimer les os non déformants (contrôles, ORG, MCH) : il ne reste que les 35 os qui portent les poids du maillage ;
  4. supprimer les objets WGT-* (formes d'affichage des contrôles) et les autres armatures (metarig).
Les segments de torsion (.001) restent des os intermédiaires : ils suivent leur parent (rotation locale nulle).

Fonctions : matches(noms), profile(), simplify(arm_obj), clean_scene(arm_obj). simplify/clean_scene exigent Blender.
"""
REQUIRED = {"DEF-spine", "DEF-spine.006", "DEF-thigh.L", "DEF-upper_arm.L", "DEF-hand.L", "DEF-shoulder.L"}


def matches(names) -> bool:
    return REQUIRED <= set(names)


def profile():
    """rigmotion.NAMES -> (os du modèle, ('tail', os)) : la queue de chaque os est SA PROPRE queue (os en chaîne continue)."""
    own = lambda n: (n, ("tail", n))
    P = {"Hips": own("DEF-spine"), "Spine": own("DEF-spine.001"), "Spine1": own("DEF-spine.002"),
         "Spine2": own("DEF-spine.003"), "Neck": own("DEF-spine.004"), "Head": own("DEF-spine.006")}
    for S, sf in (("Left", "L"), ("Right", "R")):
        P.update({S + "Shoulder": own(f"DEF-shoulder.{sf}"), S + "Arm": own(f"DEF-upper_arm.{sf}"),
                  S + "ForeArm": own(f"DEF-forearm.{sf}"), S + "Hand": own(f"DEF-hand.{sf}"),
                  S + "UpLeg": own(f"DEF-thigh.{sf}"), S + "Leg": own(f"DEF-shin.{sf}"),
                  S + "Foot": own(f"DEF-foot.{sf}"), S + "ToeBase": own(f"DEF-toe.{sf}")})
    return P


def clean_parents():
    """Hiérarchie propre des os DEF-* : {os: parent ou None}."""
    P = {"DEF-spine": None}
    chain = ["DEF-spine"] + [f"DEF-spine.{i:03d}" for i in range(1, 7)]
    for a, b in zip(chain[:-1], chain[1:]):
        P[b] = a
    for sf in ("L", "R"):
        P.update({
            f"DEF-pelvis.{sf}": "DEF-spine",
            f"DEF-thigh.{sf}": "DEF-spine", f"DEF-thigh.{sf}.001": f"DEF-thigh.{sf}",
            f"DEF-shin.{sf}": f"DEF-thigh.{sf}.001", f"DEF-shin.{sf}.001": f"DEF-shin.{sf}",
            f"DEF-foot.{sf}": f"DEF-shin.{sf}.001", f"DEF-toe.{sf}": f"DEF-foot.{sf}",
            f"DEF-shoulder.{sf}": "DEF-spine.003", f"DEF-upper_arm.{sf}": f"DEF-shoulder.{sf}",
            f"DEF-upper_arm.{sf}.001": f"DEF-upper_arm.{sf}",
            f"DEF-forearm.{sf}": f"DEF-upper_arm.{sf}.001", f"DEF-forearm.{sf}.001": f"DEF-forearm.{sf}",
            f"DEF-hand.{sf}": f"DEF-forearm.{sf}.001",
            f"DEF-breast.{sf}": "DEF-spine.003",
        })
    return P


def _make_editable(arm_obj):
    import bpy
    def walk(lc):
        yield lc
        for c in lc.children:
            yield from walk(c)
    for lc in walk(bpy.context.view_layer.layer_collection):
        lc.exclude = False
        lc.hide_viewport = False
    arm_obj.hide_viewport = False
    arm_obj.hide_set(False)
    bpy.context.view_layer.objects.active = arm_obj


def reparent_props(arm_obj):
    """Objets (accessoires) fixés à un os de contrôle qui va disparaître : rattachés à l'os DEF-* le plus proche,
    sans bouger dans l'espace."""
    import bpy
    bpy.context.view_layer.update()
    mw = arm_obj.matrix_world
    keep = {b.name: mw @ ((b.head_local + b.tail_local) * 0.5) for b in arm_obj.data.bones if b.use_deform}
    for o in bpy.data.objects:
        if o.parent is arm_obj and o.parent_type == "BONE" and o.parent_bone and o.parent_bone not in keep:
            wm, old = o.matrix_world.copy(), o.parent_bone
            new = min(keep, key=lambda n: (keep[n] - wm.translation).length)
            o.parent_bone = new
            o.matrix_world = wm
            print(f"Accessoire « {o.name} » : os parent {old} -> {new}")


def simplify(arm_obj):
    """Ne garde que les os DEF-* de arm_obj, hiérarchie propre, sans contraintes ni drivers."""
    import bpy
    _make_editable(arm_obj)
    reparent_props(arm_obj)                               # avant la suppression des os de contrôle
    arm_obj.animation_data_clear()                        # drivers (IK/FK, étirements...) et action éventuelle
    if arm_obj.data.animation_data:
        arm_obj.data.animation_data_clear()
    n_con = 0
    for pb in arm_obj.pose.bones:
        pb.custom_shape = None
        while pb.constraints:
            pb.constraints.remove(pb.constraints[0])
            n_con += 1
    bpy.ops.object.mode_set(mode="EDIT")
    eb = arm_obj.data.edit_bones
    for b in eb:
        b.use_connect = False
    parents = clean_parents()
    for name, par in parents.items():
        if name in eb:
            eb[name].parent = eb[par] if (par and par in eb) else None
    drop = [b.name for b in eb if not b.use_deform]
    for name in drop:
        eb.remove(eb[name])
    keep = len(eb)
    bpy.ops.object.mode_set(mode="OBJECT")
    print(f"Rig Rigify généré simplifié : {keep} os déformants conservés, {len(drop)} os de contrôle supprimés, "
          f"{n_con} contrainte(s) retirée(s), hiérarchie des os DEF-* reconstruite")


def clean_scene(arm_obj):
    """Supprime les objets WGT-* et les autres armatures (metarig) ; signale les maillages restants."""
    import bpy
    gone = [o for o in list(bpy.data.objects)
            if o is not arm_obj and (o.name.startswith("WGT") or o.type == "ARMATURE")]
    for o in gone:
        bpy.data.objects.remove(o, do_unlink=True)
    rest = [o.name for o in bpy.data.objects if o.type == "MESH"]
    print(f"Scène nettoyée : {len(gone)} objet(s) supprimé(s) (formes WGT-*, metarig). Maillages restants : {rest}")
