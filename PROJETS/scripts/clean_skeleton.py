# -*- coding: utf-8 -*-
r"""
clean_skeleton.py - Nettoie un squelette brut (skeleton_3d_*.npz) et écrit <nom>_clean.npz + une figure de contrôle.

    python clean_skeleton.py ..\\captures\\npx\\skeleton_3d_test_mediapipe.npz
    python clean_skeleton.py fichier.npz --cutoff-scale 1.5        # lissage plus léger (gestes rapides)
    python clean_skeleton.py fichier.npz --no-tpose                # calibrer les os sans T-pose
"""
# --- ajouté par reorganiser.py : la racine scripts\ (orbbec_core, sdk_loader...) doit être sur sys.path ---
import os as _os, sys as _sys
ROOT_DIR = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
if ROOT_DIR not in _sys.path:
    _sys.path.insert(0, ROOT_DIR)
# ---------------------------------------------------------------------------------------------
import argparse, os, sys
# (chemin de la racine ajouté plus haut)
import numpy as np
from orbbec_core.npzv2 import SkeletonSequence
from orbbec_core.clean import clean_sequence
from orbbec_core.clean_viz import compare_figure

NAMES = {"hip_width": "largeur de bassin", "shoulder_width": "largeur d'épaules", "torso": "torse (bassin -> épaules)",
         "neck": "cou (épaules -> tête)", "upper_arm": "bras", "forearm": "avant-bras", "thigh": "cuisse", "shin": "jambe"}


LEVEL_UP = np.array([0.0, -1.0, 0.0])


def feet_level(raw, up, d):
    """5e percentile de la hauteur des talons/orteils au-dessus du sol (m), ou None. Pendant un clip les pieds
    touchent le sol une partie du temps : la valeur doit être proche de 0 (0 à 0,1 m)."""
    low = []
    for p in range(raw.n_persons):
        J, C = raw.joints[:, p], raw.confidence[:, p]
        h = d + J[:, [29, 30, 31, 32]] @ up
        ok = raw.present[:, p] & np.all(C[:, [29, 30, 31, 32]] >= 0.3, axis=1) & np.all(np.isfinite(h), axis=1)
        if ok.sum() >= 10:
            low.append(np.percentile(h[ok].min(axis=1), 5))
    return float(np.median(low)) if low else None


def check_floor(raw):
    """Contrôle de la verticale et de la hauteur de caméra. Renvoie None si tout est cohérent, sinon un message."""
    if not raw.has_floor() or not np.all(np.isfinite(raw.up_vector)):
        return None
    d = float(raw.floor_plane[3])
    ok = lambda v: v is not None and -0.10 <= v <= 0.20
    v_det = feet_level(raw, raw.up_vector, d)
    if v_det is None or ok(v_det):
        return None
    tilt = float(np.degrees(np.arccos(np.clip(-raw.up_vector[1], -1, 1))))
    v_lvl = feet_level(raw, LEVEL_UP, d)
    if ok(v_lvl) and tilt > 3.0:
        return (f"la verticale détectée est inclinée de {tilt:.1f}° (plan du sol peu fiable) et place les pieds à "
                f"{v_det:+.2f} m du sol ; une caméra DE NIVEAU les place à {v_lvl:+.2f} m.\n"
                f"  -> relancez avec --assume-level")
    return (f"les pieds sont à {v_det:+.2f} m du sol (5e percentile) alors qu'ils devraient le toucher (0 à 0,1 m).\n"
            f"  -> la hauteur de caméra ({d:.2f} m) est peut-être fausse : mesurez l'objectif et utilisez --camera-height H")


def main():
    ap = argparse.ArgumentParser(description="Nettoyage d'un squelette 3D brut")
    ap.add_argument("npz")
    ap.add_argument("-o", "--output")
    ap.add_argument("--cutoff-scale", type=float, default=1.0, help="> 1 = lissage plus léger, < 1 = plus fort")
    ap.add_argument("--between-tposes", action="store_true", help="Ne garder que l'intervalle entre la 1re et la dernière T-pose")
    ap.add_argument("--start", type=float, default=None, help="Début (s) de l'intervalle conservé")
    ap.add_argument("--end", type=float, default=None, help="Fin (s) de l'intervalle conservé")
    ap.add_argument("--min-key", type=int, default=9, help="Articulations clés (sur 13) visibles requises pour garder une trame")
    ap.add_argument("--min-inside", type=int, default=12, help="Articulations clés (sur 13) qui doivent être dans l'image (sinon corps coupé)")
    ap.add_argument("--tpose-min", type=float, default=0.6, help="Durée minimale d'une T-pose (s) ; 0,4 pour des clips très courts")
    ap.add_argument("--z-min", type=float, default=1.2, help="Écarte les trames où les hanches sont à moins de Z m de la caméra (0 = désactivé)")
    ap.add_argument("--no-tpose", action="store_true")
    ap.add_argument("--assume-level", action="store_true", help="Ignorer la verticale détectée : caméra supposée de niveau (cas d'un faux plan de sol)")
    ap.add_argument("--camera-height", type=float, default=None, help="Hauteur de l'objectif (m), pour corriger celle du .npz")
    ap.add_argument("--person", type=int, default=0, help="Index (0, 1...) de la personne tracée sur la figure de contrôle")
    ap.add_argument("--no-figure", action="store_true")
    a = ap.parse_args()

    raw = SkeletonSequence.load(a.npz)
    if a.assume_level or a.camera_height is not None:
        d = a.camera_height if a.camera_height is not None else float(raw.floor_plane[3])
        if a.assume_level or not np.all(np.isfinite(raw.up_vector)):
            raw.up_vector, raw.up_method = LEVEL_UP.copy(), "assumed_level"
        raw.floor_plane, raw.floor_method = np.array([*raw.up_vector, d]), "user_height"
    clean, rep = clean_sequence(raw, cutoff_scale=a.cutoff_scale, min_key=a.min_key, min_inside=a.min_inside, use_tpose=not a.no_tpose,
                                t_start=a.start, t_end=a.end, between_tposes=a.between_tposes, tpose_min_s=a.tpose_min, z_min=a.z_min or None)
    out = a.output or os.path.splitext(a.npz)[0] + "_clean.npz"
    chk = check_floor(raw)
    if chk:
        print("!" * 72)
        print("ATTENTION : " + chk)
        print("!" * 72)
    clean.save(out)
    print("=" * 72)
    for p, rp in enumerate(rep["persons"]):
        print(f"PERSONNE {rp['id']}")
        if "error" in rp:
            print("  ERREUR :", rp["error"]); continue
        n = raw.present[:, p].sum(); nk = clean.present[:, p].sum()
        print(f"  trames : {n} présentes -> {nk} conservées ; écartées : {rp['frames_low_confidence']} (corps coupé ou peu fiable) + {rp['frames_implausible']} (squelette déformé)")
        if rp.get("frames_too_close"):
            print(f"  trames écartées car hanches à moins de {a.z_min} m de la caméra : {rp['frames_too_close']}")
        print(f"  inversions gauche/droite corrigées (trames) : {rp['lr_flips_fixed']}")
        print(f"  mesures aberrantes neutralisées : {rp['outlier_joint_frames']} (articulation x trame)")
        print(f"  calibration des os : {rp['calibration']} sur {rp['calibration_frames']} trames")
        if rp.get("crop_between_tposes_s"):
            print("  intervalle conservé entre T-poses : %.1f -> %.1f s" % rp["crop_between_tposes_s"])
        elif a.between_tposes:
            print("  ATTENTION : moins de 2 T-poses trouvées, aucune découpe appliquée")
        if rp["tpose_segments"]:
            print("  T-poses trouvées : " + ", ".join(f"{x:.1f}-{y:.1f} s" for x, y in rp["tpose_segments"]))
        print("  longueurs d'os retenues :")
        for k, v in rp["bone_lengths_cm"].items():
            print(f"     {NAMES[k]:28s} {v:5.1f} cm")
        if rp.get("mediapipe_orientation"):
            print(f"  orientation gauche/droite du torse : modèle 3D de MediaPipe (axes {rp.get('mediapipe_axis_signs')}, corrélations {rp.get('mediapipe_axis_correlation')})")
        else:
            print("  orientation du torse : mesure de profondeur seule (ré-extrayez le .bag pour obtenir le modèle MediaPipe)")
        rel = rp.get("depth_reliable_joints", [])
        unrel = [i for i in range(33) if i not in rel]
        print(f"  profondeur fiable ({rp.get('depth_reliability_source')}) : {len(rel)} articulations sur 33")
        print(f"  profondeur déduite du rayon de visée + longueur d'os pour {len(unrel)} articulations (jambes, main droite, visage...)")
        c = rp["constraint_correction_cm"]
        print(f"  déplacement moyen entre mesure lissée et squelette final : {c['mean']:.1f} cm (95 % des cas < {c['p95']:.1f} cm) - inclut la correction de profondeur des jambes")
    print(f"Fichier nettoyé : {os.path.abspath(out)}")
    if not a.no_figure:
        fig = os.path.splitext(out)[0] + "_compare.jpg"
        compare_figure(raw, clean, rep, fig, person=a.person)
        print(f"Figure de contrôle : {os.path.abspath(fig)}")
    print("=" * 72)


if __name__ == "__main__":
    main()
