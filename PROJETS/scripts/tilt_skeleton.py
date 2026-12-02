# -*- coding: utf-8 -*-
"""
tilt_skeleton.py - Corrige l'INCLINAISON d'un squelette brut (skeleton_3d_*.npz) : la verticale réelle n'est pas celle
de la caméra (caméra penchée, ou profondeur biaisée) -> tout le corps penche vers l'avant ou l'arrière.

À lancer sur le .npz BRUT (extract_skeleton.py), AVANT clean_skeleton.py :

    python tilt_skeleton.py ..\\captures\\npx\\skeleton_3d_anne_mouv_mediapipe.npz            # automatique (T-pose)
    python tilt_skeleton.py fichier.npz --tilt 16                                              # valeur imposée (degrés)
    python tilt_skeleton.py fichier.npz --start 7.6 --end 8.6                                  # intervalle debout/T-pose (s)

Principe : pendant la T-pose, le danseur est debout, de face. L'axe chevilles -> épaules y est donc vertical : on en
déduit l'inclinaison (en degrés, positive = haut du corps plus proche de la caméra) et on réécrit la verticale
(up_vector) et la hauteur de caméra du .npz. Les positions mesurées ne sont pas modifiées : seule la verticale change.
Écrit <nom>_tilt.npz (l'original est conservé). Vérifiez ensuite la vue de côté de la figure de contrôle de clean_skeleton.py
à l'instant de la T-pose : le corps doit être vertical.
"""
import argparse, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np

LEVEL_UP = np.array([0.0, -1.0, 0.0])
FEET = [29, 30, 31, 32]


def up_from_tilt(deg):
    """Verticale (repère caméra : X droite, Y bas, Z devant) pour une inclinaison donnée (haut du corps vers la caméra > 0)."""
    t = np.radians(deg)
    return np.array([0.0, -np.cos(t), -np.sin(t)])


def estimate_tilt(J, present, t, start=None, end=None, fps=30.0, tpose=None):
    """Inclinaison (deg) déduite de l'axe chevilles -> épaules sur un intervalle debout. Renvoie (deg, (i0, i1))."""
    if start is not None or end is not None:
        i0 = int(round((start or 0.0) * fps))
        i1 = int(round((end if end is not None else t[-1]) * fps))
    elif tpose:
        i0, i1 = tpose[0]
    else:
        raise ValueError("aucune T-pose trouvée : donnez --start et --end (s) d'un intervalle où le danseur est debout, "
                         "ou --tilt DEG")
    sel = np.zeros(len(J), bool)
    sel[max(i0, 0):i1 + 1] = True
    sel &= present
    if sel.sum() < 5:
        raise ValueError("intervalle trop court ou danseur absent")
    sh, an = 0.5 * (J[:, 11] + J[:, 12]), 0.5 * (J[:, 27] + J[:, 28])
    v = np.nanmedian((sh - an)[sel], axis=0)
    return float(np.degrees(np.arctan2(-v[2], -v[1]))), (i0, i1)


def camera_height(J, C, present, up):
    """d tel que le 5e percentile de la hauteur des pieds soit 0 (h = d + J . up)."""
    h = J[:, FEET] @ up
    ok = present & np.all(C[:, FEET] >= 0.3, axis=1) & np.all(np.isfinite(h), axis=1)
    if ok.sum() < 10:
        return None
    return float(-np.percentile(h[ok].min(axis=1), 5))


def leans(J, present, up, sel):
    """Écart à la verticale (deg) du tronc, des cuisses et des jambes : médiane sur l'intervalle et sur tout le clip."""
    pel, sh = 0.5 * (J[:, 23] + J[:, 24]), 0.5 * (J[:, 11] + J[:, 12])
    kn, an = 0.5 * (J[:, 25] + J[:, 26]), 0.5 * (J[:, 27] + J[:, 28])
    f = lambda a, b: np.degrees(np.arccos(np.clip(np.sum((b - a) / np.linalg.norm(b - a, axis=1, keepdims=True) * up, 1), -1, 1)))
    out = {}
    for name, (a, b) in (("tronc", (pel, sh)), ("cuisses", (kn, pel)), ("jambes", (an, kn))):
        x = f(a, b)
        out[name] = (float(np.nanmedian(x[sel & present])), float(np.nanmedian(x[present])))
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="Corrige la verticale d'un squelette brut (corps penché vers l'avant)")
    ap.add_argument("npz")
    ap.add_argument("-o", "--output")
    ap.add_argument("--tilt", type=float, default=None, help="Inclinaison imposée (deg, + = haut du corps vers la caméra)")
    ap.add_argument("--start", type=float, default=None, help="Début (s) d'un intervalle debout (défaut : 1re T-pose)")
    ap.add_argument("--end", type=float, default=None, help="Fin (s) de cet intervalle")
    ap.add_argument("--person", type=int, default=0)
    a = ap.parse_args()
    from orbbec_core.npzv2 import SkeletonSequence
    from orbbec_core.clean import find_tpose
    seq = SkeletonSequence.load(a.npz)
    p = a.person
    J, C, pres = seq.joints[:, p], seq.confidence[:, p], seq.present[:, p]
    fps = seq.fps
    seg = None
    if a.tilt is None:
        try:
            tp = find_tpose(J, pres, fps, min_len_s=0.4)
        except Exception:
            tp = []
        try:
            deg, seg = estimate_tilt(J, pres, seq.t, a.start, a.end, fps, tp)
        except ValueError as ex:
            print("Erreur :", ex)
            return 2
        how = f"déduite de l'axe chevilles -> épaules sur les trames {seg[0]}-{seg[1]} ({seq.t[seg[0]]:.1f}-{seq.t[min(seg[1], len(seq.t) - 1)]:.1f} s)"
    else:
        deg, how = a.tilt, "imposée"
    sel = np.zeros(len(J), bool)
    if seg:
        sel[seg[0]:seg[1] + 1] = True
    up = up_from_tilt(deg)
    d = camera_height(J, C, pres, up)
    if d is None:
        d = float(seq.floor_plane[3]) if seq.has_floor() else 1.0
        print("ATTENTION : pieds inutilisables pour déduire la hauteur ; valeur précédente conservée.")
    print("=" * 72)
    print(f"Inclinaison {how} : {deg:.1f}° (haut du corps vers la caméra si > 0)")
    print(f"Hauteur de caméra le long de la nouvelle verticale : {d:.2f} m")
    for label, u in (("AVANT (caméra de niveau)", LEVEL_UP), ("APRÈS (verticale corrigée)", up)):
        L = leans(J, pres, u, sel)
        print(f"{label:28s}" + " | ".join(f"{k} {v[0]:5.1f}° (clip {v[1]:5.1f}°)" for k, v in L.items()))
    seq.up_vector, seq.up_method = up, "assumed_level"
    seq.floor_plane, seq.floor_method = np.array([*up, d]), "user_height"
    out = a.output or os.path.splitext(a.npz)[0] + "_tilt.npz"
    seq.save(out)
    print(f"Fichier : {os.path.abspath(out)}")
    print("Étape suivante : clean_skeleton.py sur ce fichier, puis vérifier la vue de côté de la T-pose (corps vertical).")
    print("=" * 72)
    return 0


if __name__ == "__main__":
    sys.exit(main())
