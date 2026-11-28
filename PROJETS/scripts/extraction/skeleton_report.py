# -*- coding: utf-8 -*-
"""
skeleton_report.py - Rapport de qualité d'un fichier skeleton_3d_*.npz (format v2).

    python skeleton_report.py ..\\captures\\npx\\skeleton_3d_test_mediapipe.npz
    python skeleton_report.py fichier.npz --bag ..\\captures\\bag\\test.bag --sheet 8

Affiche : présence dans le temps, fiabilité par partie du corps, stabilité des longueurs d'os,
« sauts » anormaux ; et écrit une planche image  <fichier>_rapport.jpg  (images du .bag avec le squelette
reprojeté, vue de dessus, frise de présence) que vous pouvez m'envoyer pour juger la qualité.
"""
# --- ajouté par reorganiser.py : la racine scripts\ (orbbec_core, sdk_loader...) doit être sur sys.path ---
import os as _os, sys as _sys
ROOT_DIR = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
if ROOT_DIR not in _sys.path:
    _sys.path.insert(0, ROOT_DIR)
# ---------------------------------------------------------------------------------------------
import argparse, os, sys
# (chemin de la racine ajouté plus haut)

import cv2
import numpy as np
from orbbec_core import BagReader, Calibration
from orbbec_core.npzv2 import SkeletonSequence
from orbbec_core.extract import POSE_CONNECTIONS, PALETTE

GROUPS = {"tête": range(0, 11), "bras/mains": range(11, 23), "bassin": (23, 24),
          "jambes": (25, 26, 27, 28), "pieds": (29, 30, 31, 32)}
BONES = {"épaules": (11, 12), "bassin": (23, 24), "torse G": (11, 23), "torse D": (12, 24),
         "bras G": (11, 13), "avant-bras G": (13, 15), "bras D": (12, 14), "avant-bras D": (14, 16),
         "cuisse G": (23, 25), "jambe G": (25, 27), "cuisse D": (24, 26), "jambe D": (26, 28)}
LEVELS = " .:-=+*#%@"


def timeline(present, t, fps):
    """Une ligne ASCII : 1 caractère par seconde, densité = part de la seconde où la personne est détectée."""
    n_s = int(np.ceil(t[-1] + 1e-6)) or 1
    out = []
    for s in range(n_s):
        m = (t >= s) & (t < s + 1)
        r = present[m].mean() if m.any() else 0.0
        out.append(LEVELS[int(round(r * 9))])
    return "".join(out)


def gaps(present, t, min_len=0.3):
    res, i, n = [], 0, len(present)
    while i < n:
        if not present[i]:
            j = i
            while j < n and not present[j]:
                j += 1
            if t[min(j, n - 1)] - t[i] >= min_len:
                res.append((t[i], t[min(j, n - 1)]))
            i = j
        else:
            i += 1
    return res


def text_report(seq):
    print("=" * 74)
    print(f"{seq.n_frames} trames | {seq.n_persons} personne(s) | {seq.t[-1]:.1f} s à {seq.fps:.0f} fps | "
          f"détecteur : {seq.detector}")
    print(f"Source : {os.path.basename(seq.source_bag)} | décalage dans le .bag : {seq.t_offset:.2f} s")
    meas = seq.measured
    for p in range(seq.n_persons):
        pres = seq.present[:, p]
        pid = int(seq.person_ids[p])
        print("-" * 74)
        print(f"PERSONNE {pid} : présente {100*pres.mean():.0f} % du temps")
        print(f"  frise (1 car. = 1 s, ' ' absent ... '@' toujours présent) :")
        print(f"  [{timeline(pres, seq.t, seq.fps)}]")
        g = gaps(pres, seq.t)
        if g:
            print("  absences > 0,3 s : " + ", ".join(f"{a:.1f}-{b:.1f} s" for a, b in g[:12]) + (" ..." if len(g) > 12 else ""))
        if not pres.any():
            continue
        print("  fiabilité par partie du corps (confiance >= 0,5 | profondeur réellement mesurée) :")
        for name, idx in GROUPS.items():
            idx = list(idx)
            c = seq.confidence[pres, p][:, idx]
            line = f"    {name:11s} {100*np.mean(c >= 0.5):5.0f} %"
            if meas is not None and meas.any():
                line += f" | mesurée {100*np.mean(meas[pres, p][:, idx]):5.0f} %"
            print(line)
        print("  longueurs d'os (médiane, variation = écart-type / médiane ; < 5 % est bon, > 10 % problématique) :")
        J = seq.joints[:, p]
        C = seq.confidence[:, p]
        cvs = []
        for name, (a, b) in BONES.items():
            ok = pres & (C[:, a] >= 0.5) & (C[:, b] >= 0.5)
            if ok.sum() < 10:
                print(f"    {name:13s} (trop peu de mesures fiables)")
                continue
            L = np.linalg.norm(J[ok, a] - J[ok, b], axis=1)
            cv = 100 * L.std() / max(np.median(L), 1e-6)
            cvs.append(cv)
            print(f"    {name:13s} {100*np.median(L):5.1f} cm   variation {cv:5.1f} %")
        if cvs:
            print(f"  => variation moyenne des os : {np.mean(cvs):.1f} %")
        # sauts : vitesse entre trames consécutives
        idx = np.where(pres)[0]
        d = np.diff(idx) == 1
        if d.any():
            a, b = idx[:-1][d], idx[1:][d]
            dt = np.maximum(seq.t[b] - seq.t[a], 1e-3)
            v = np.linalg.norm(J[b] - J[a], axis=2) / dt[:, None]
            good = (C[a] >= 0.5) & (C[b] >= 0.5)
            vv = v[good]
            print(f"  vitesses articulaires : médiane {np.median(vv):.2f} m/s | > 5 m/s : {100*np.mean(vv > 5):.2f} % "
                  f"| > 10 m/s : {100*np.mean(vv > 10):.2f} % (sauts anormaux)")
    pr = seq.params
    print("-" * 74)
    print(f"Pistes brutes -> identités : {pr.get('raw_tracks')} -> {seq.n_persons} | écartées : {pr.get('dropped_tracks')}")
    print("Sol : " + (f"détecté, caméra à {seq.floor_plane[3]:.2f} m" if seq.has_floor() else "non détecté"))
    print("=" * 74)


def project(J, intr):
    fx, fy, cx, cy = intr
    z = np.maximum(J[..., 2], 0.05)
    return np.stack([fx * J[..., 0] / z + cx, fy * J[..., 1] / z + cy], -1)


def draw_tile(und, seq, fi, intr, W=640):
    s = W / und.shape[1]
    img = cv2.resize(und, (W, int(und.shape[0] * s)))
    for p in range(seq.n_persons):
        if not seq.present[fi, p]:
            continue
        col = PALETTE[p % len(PALETTE)]
        uv = project(seq.joints[fi, p], intr) * s
        C = seq.confidence[fi, p]
        for a, b in POSE_CONNECTIONS:
            if C[a] >= 0.3 and C[b] >= 0.3 and np.all(np.isfinite(uv[[a, b]])):
                cv2.line(img, tuple(np.round(uv[a]).astype(int)), tuple(np.round(uv[b]).astype(int)), col, 2, cv2.LINE_AA)
        for j in range(33):
            if np.all(np.isfinite(uv[j])) and C[j] >= 0.3:
                m = seq.measured[fi, p, j] if seq.measured is not None else True
                cv2.circle(img, tuple(np.round(uv[j]).astype(int)), 3, (255, 255, 255) if m else (0, 0, 255), -1)
    # vue de dessus (X horizontal, Z profondeur vers le bas), 28 px / m (grille = 1 m)
    top = np.full((170, 200, 3), 30, np.uint8)
    for k in range(0, 6):
        cv2.line(top, (0, int(k * 28)), (199, int(k * 28)), (60, 60, 60), 1)
    cv2.line(top, (100, 0), (100, 169), (60, 60, 60), 1)
    cv2.putText(top, "dessus, grille 1 m", (4, 163), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (160, 160, 160), 1)
    for p in range(seq.n_persons):
        if not seq.present[fi, p]:
            continue
        col = PALETTE[p % len(PALETTE)]
        J = seq.joints[fi, p]
        pts = np.stack([100 + J[:, 0] * 28, J[:, 2] * 28], 1)
        for a, b in POSE_CONNECTIONS:
            if np.all(np.isfinite(pts[[a, b]])):
                cv2.line(top, tuple(np.round(pts[a]).astype(int)), tuple(np.round(pts[b]).astype(int)), col, 1, cv2.LINE_AA)
    h, w = top.shape[:2]
    img[img.shape[0] - h - 6:img.shape[0] - 6, W - w - 6:W - 6] = top
    cv2.putText(img, f"t={seq.t_offset + seq.t[fi]:.2f}s", (8, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2, cv2.LINE_AA)
    return img


def sheet(seq, bag_path, out, n_tiles):
    bag = BagReader(bag_path)
    cal = Calibration.from_bag(bag)
    intr = tuple(seq.intrinsics)
    pres_any = seq.present.any(1)
    cand = np.where(pres_any)[0] if pres_any.sum() >= n_tiles else np.arange(seq.n_frames)
    picks = cand[np.linspace(0, len(cand) - 1, n_tiles).astype(int)]
    tiles = []
    for fi in picks:
        t_abs = seq.t_offset + seq.t[fi]
        fr = next(bag.iter_frames(start=max(0.0, t_abs - 0.002), color=True, depth=False), None)
        if fr is None or fr.color_bgr is None:
            continue
        tiles.append(draw_tile(cal.undistort_color(fr.color_bgr), seq, fi, intr))
    if not tiles:
        print("Planche impossible : aucune image couleur lue.")
        return
    cols = 3 if len(tiles) > 2 else len(tiles)
    while len(tiles) % cols:
        tiles.append(np.zeros_like(tiles[0]))
    rows = [np.hstack(tiles[i:i + cols]) for i in range(0, len(tiles), cols)]
    grid = np.vstack(rows)
    W = grid.shape[1]
    strip = np.full((22 * seq.n_persons + 22, W, 3), 25, np.uint8)
    for p in range(seq.n_persons):
        col = PALETTE[p % len(PALETTE)]
        xs = np.linspace(0, W - 1, seq.n_frames).astype(int)
        for i in np.where(seq.present[:, p])[0]:
            strip[4 + 22 * p:20 + 22 * p, xs[i]:xs[i] + max(1, W // seq.n_frames + 1)] = col
        cv2.putText(strip, f"#{int(seq.person_ids[p])}", (4, 17 + 22 * p), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)
    cv2.putText(strip, f"presence 0 - {seq.t[-1]:.1f} s  | points blancs = profondeur mesuree, rouges = predite",
                (4, strip.shape[0] - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (200, 200, 200), 1)
    cv2.imwrite(out, np.vstack([grid, strip]), [cv2.IMWRITE_JPEG_QUALITY, 85])
    print(f"Planche image : {os.path.abspath(out)}")


def main():
    ap = argparse.ArgumentParser(description="Rapport de qualité d'un squelette 3D (.npz v2)")
    ap.add_argument("npz")
    ap.add_argument("--bag", help="Chemin du .bag (défaut : celui enregistré dans le .npz)")
    ap.add_argument("--sheet", type=int, default=6, help="Nombre d'images de la planche (0 = pas de planche)")
    a = ap.parse_args()
    seq = SkeletonSequence.load(a.npz)
    text_report(seq)
    if a.sheet > 0:
        bag = a.bag or seq.source_bag
        if not os.path.isfile(bag):
            print(f"Planche ignorée : .bag introuvable ({bag}). Utilisez --bag.")
        else:
            sheet(seq, bag, os.path.splitext(a.npz)[0] + "_rapport.jpg", a.sheet)


if __name__ == "__main__":
    main()
