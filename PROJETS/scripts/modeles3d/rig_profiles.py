# -*- coding: utf-8 -*-
"""
rig_profiles.py - Profils d'os (Mixamo, metarig Rigify, rig Rigify généré) partagés par check_model.py (et, plus tard, npz_to_model.py).

Sans Blender : fonctions pures sur des noms d'os. Même contenu que mixamo_profile / rigify_profile / detect_profile de npz_to_model.py.
"""
import rigmotion as rm
import rigify_def as rd


def mixamo_profile(pref):
    tail = {"Hips": "Spine", "Spine": "Spine1", "Spine1": "Spine2", "Spine2": "Neck", "Neck": "Head", "Head": "HeadTop_End"}
    for S in ("Left", "Right"):
        tail.update({S + "Shoulder": S + "Arm", S + "Arm": S + "ForeArm", S + "ForeArm": S + "Hand", S + "Hand": S + "HandMiddle1",
                     S + "UpLeg": S + "Leg", S + "Leg": S + "Foot", S + "Foot": S + "ToeBase", S + "ToeBase": S + "Toe_End"})
    return {n: (pref + n, ("head", pref + tail[n])) for n in rm.NAMES}


def rigify_profile():
    """Metarig Rigify : pas de Spine1."""
    P = {"Hips": ("hips", ("head", "spine")), "Spine": ("spine", ("head", "chest")), "Spine1": (None, None),
         "Spine2": ("chest", ("head", "neck")), "Neck": ("neck", ("head", "head")), "Head": ("head", ("tail", "head"))}
    for S, sf in (("Left", "L"), ("Right", "R")):
        P.update({S + "Shoulder": (f"shoulder.{sf}", ("head", f"upper_arm.{sf}")), S + "Arm": (f"upper_arm.{sf}", ("head", f"forearm.{sf}")),
                  S + "ForeArm": (f"forearm.{sf}", ("head", f"hand.{sf}")), S + "Hand": (f"hand.{sf}", ("head", f"f_middle.01.{sf}")),
                  S + "UpLeg": (f"thigh.{sf}", ("head", f"shin.{sf}")), S + "Leg": (f"shin.{sf}", ("head", f"foot.{sf}")),
                  S + "Foot": (f"foot.{sf}", ("head", f"toe.{sf}")), S + "ToeBase": (f"toe.{sf}", ("tail", f"toe.{sf}"))})
    return P


def detect_profile(names, wanted="auto"):
    """names : noms d'os. Renvoie (nom du profil, profil) ou None si le rig n'est pas reconnu."""
    names = set(names)
    if wanted in ("mixamo", "auto") and any(n.endswith("Hips") for n in names) and any(n.endswith("LeftArm") for n in names):
        return "mixamo", mixamo_profile(next(n for n in names if n.endswith("Hips"))[:-4])
    if wanted in ("rigify", "auto") and {"hips", "thigh.L", "upper_arm.L", "head"} <= names:
        return "rigify", rigify_profile()
    if wanted in ("rigify_def", "auto") and rd.matches(names):
        return "rigify_def", rd.profile()
    return None
