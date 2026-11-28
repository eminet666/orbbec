# -*- coding: utf-8 -*-
"""
regress.py - Non-régression d'extraction/nettoyage. Mesure des indicateurs sur des squelettes et les compare à une référence.

    python regress.py ..\\captures\\npx\\skeleton_3d_anne_mediapipe.npz ..\\captures\\npx\\skeleton_3d_etienne_tour_mediapipe.npz
    python regress.py a.npz b_clean.npz --update      # (ré)écrit la référence regress_baseline.json
    python regress.py a.npz --camera-height 0.75 --assume-level   # appliqué à tous les fichiers bruts

Un fichier *_clean.npz est mesuré tel quel ; un .npz brut est d'abord nettoyé (clean_sequence, réglages par défaut).
Code de sortie : 0 = OK, 1 = au moins une régression.
"""
# --- ajouté par reorganiser.py : la racine scripts\ (orbbec_core, sdk_loader...) doit être sur sys.path ---
import os as _os, sys as _sys
ROOT_DIR = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
if ROOT_DIR not in _sys.path:
    _sys.path.insert(0, ROOT_DIR)
# ---------------------------------------------------------------------------------------------
import argparse, json, os, sys
# (chemin de la racine ajouté plus haut)
import numpy as np
from orbbec_core.npzv2 import SkeletonSequence
from orbbec_core.clean import clean_sequence

BASE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "regress_baseline.json")
LEVEL_UP = np.array([0.0, -1.0, 0.0])
# métrique : (tolérance absolue, sens) ; sens "max" = ne doit pas dépasser réf + tol, "min" = ne doit pas passer sous réf - tol, "abs" = écart
TOL = {
    "present_pct": (3.0, "min"), "shoulder_cv_pct": (1.0, "max"), "thigh_cv_pct": (1.0, "max"),
    "speed_gt5_pct": (0.5, "max"), "yaw_max_step_deg": (15.0, "max"), "yaw_total_deg": (30.0, "abs"),
    "twist_p95_deg": (15.0, "max"), "feet_p5_m": (0.05, "abs"),
}


def yaw_deg(J, up, a, b):
    """Angle (deg) du vecteur a-b projeté sur l'horizontale, dans le plan (X caméra, Z caméra)."""
    v = J[:, a] - J[:, b]
    v = v - (v @ up)[:, None] * up
    return np.degrees(np.arctan2(-v[:, 2], v[:, 0]))


def metrics(seq, p=0):
    J, pres = seq.joints[:, p].astype(float), seq.present[:, p]
    up = seq.up_vector if np.all(np.isfinite(seq.up_vector)) else LEVEL_UP
    ok = pres & np.all(np.isfinite(J[:, [11, 12, 23, 24]]).reshape(len(J), -1), axis=1)
    m = {"frames": int(len(J)), "present_pct": round(100 * float(pres.mean()), 1)}
    if ok.sum() < 10:
        return m
    cv = lambda x: round(100 * float(np.std(x) / max(np.mean(x), 1e-9)), 2)
    m["shoulder_cv_pct"] = cv(np.linalg.norm(J[ok, 11] - J[ok, 12], axis=1))
    m["thigh_cv_pct"] = cv(0.5 * (np.linalg.norm(J[ok, 23] - J[ok, 25], axis=1) + np.linalg.norm(J[ok, 24] - J[ok, 26], axis=1)))
    idx = np.where(ok)[0]; d = np.diff(idx) == 1
    if d.any():
        a, b = idx[:-1][d], idx[1:][d]
        v = np.linalg.norm(J[b] - J[a], axis=2) / np.maximum(seq.t[b] - seq.t[a], 1e-3)[:, None]
        m["speed_gt5_pct"] = round(100 * float(np.nanmean(v > 5)), 2)
    ys, yh = yaw_deg(J[ok], up, 11, 12), yaw_deg(J[ok], up, 23, 24)
    u = np.degrees(np.unwrap(np.radians(ys)))
    m["yaw_total_deg"] = round(float(u[-1] - u[0]), 0)
    m["yaw_max_step_deg"] = round(float(np.abs(np.diff(u)).max()), 1)           # saut de yaw d'une trame à l'autre : inversion G/D = ~180
    tw = np.abs((ys - yh + 180) % 360 - 180)
    m["twist_p95_deg"] = round(float(np.percentile(tw, 95)), 1)                  # épaules vs bassin : grand = côtés incohérents
    if seq.has_floor():
        h = seq.floor_plane[3] + J[ok][:, [29, 30, 31, 32]] @ up
        m["feet_p5_m"] = round(float(np.percentile(np.nanmin(h, axis=1), 5)), 2)  # doit être ~0 (pieds au sol)
        m["camera_height_m"] = round(float(seq.floor_plane[3]), 2)
    return m


def load_clean(path, a):
    seq = SkeletonSequence.load(path)
    if path.lower().endswith("_clean.npz"):
        return seq
    if a.assume_level or a.camera_height is not None:
        d = a.camera_height if a.camera_height is not None else float(seq.floor_plane[3])
        seq.up_vector, seq.up_method = LEVEL_UP.copy(), "assumed_level"
        seq.floor_plane, seq.floor_method = np.array([*LEVEL_UP, d]), "user_height"
    return clean_sequence(seq, tpose_min_s=a.tpose_min)[0]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("npz", nargs="+")
    ap.add_argument("--update", action="store_true")
    ap.add_argument("--camera-height", type=float, default=None)
    ap.add_argument("--assume-level", action="store_true")
    ap.add_argument("--tpose-min", type=float, default=0.4)
    a = ap.parse_args()
    base = json.load(open(BASE, encoding="utf-8")) if os.path.isfile(BASE) else {}
    bad = 0
    for path in a.npz:
        key = os.path.basename(path).replace("_clean.npz", ".npz")
        m = metrics(load_clean(path, a))
        print("=" * 70); print(key); print("  " + " | ".join(f"{k} {v}" for k, v in m.items()))
        if a.update:
            base[key] = m; continue
        ref = base.get(key)
        if not ref:
            print("  (pas de référence : lancez avec --update)"); continue
        for k, (tol, mode) in TOL.items():
            if k not in m or k not in ref: continue
            dv = m[k] - ref[k]
            fail = (mode == "max" and dv > tol) or (mode == "min" and dv < -tol) or (mode == "abs" and abs(dv) > tol)
            bad += fail
            print(f"  [{'RÉGRESSION' if fail else ' OK '}] {k:18s} {m[k]:>8} (réf {ref[k]}, tol {tol})")
    if a.update:
        json.dump(base, open(BASE, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
        print("Référence écrite :", BASE); return 0
    print("=" * 70); print("RÉSULTAT :", "OK" if not bad else f"{bad} régression(s)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
