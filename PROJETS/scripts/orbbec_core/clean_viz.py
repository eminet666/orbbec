# -*- coding: utf-8 -*-
"""clean_viz.py - Figure de comparaison avant/après nettoyage (OpenCV uniquement)."""
from __future__ import annotations

import cv2
import numpy as np

from .extract import POSE_CONNECTIONS


def _front(img, J, color, org, scale, thick):
    if not np.all(np.isfinite(J[[23, 24, 11, 12]])):
        return
    px = np.stack([org[0] + (J[:, 0] - org[2]) * scale, org[1] + (J[:, 1] - org[3]) * scale], 1)
    for a, b in POSE_CONNECTIONS:
        if np.all(np.isfinite(px[[a, b]])):
            cv2.line(img, tuple(np.round(px[a]).astype(int)), tuple(np.round(px[b]).astype(int)), color, thick, cv2.LINE_AA)


def _side(img, J, color, org, scale, thick):
    """Vue de côté : profondeur Z (horizontal, vers la droite = plus loin) et hauteur Y (vers le bas)."""
    if not np.all(np.isfinite(J[[23, 24, 11, 12]])):
        return
    px = np.stack([org[0] + (J[:, 2] - org[2]) * scale, org[1] + (J[:, 1] - org[3]) * scale], 1)
    for a, b in POSE_CONNECTIONS:
        if np.all(np.isfinite(px[[a, b]])):
            cv2.line(img, tuple(np.round(px[a]).astype(int)), tuple(np.round(px[b]).astype(int)), color, thick, cv2.LINE_AA)


def _series(w, h, t, arrs, title, tspans=(), unit="m"):
    img = np.full((h, w, 3), 28, np.uint8)
    allv = np.concatenate([a[np.isfinite(a)] for a, _, _ in arrs if np.isfinite(a).any()])
    lo, hi = np.percentile(allv, 1) - 0.05, np.percentile(allv, 99) + 0.05
    x = lambda tt: int(40 + (tt - t[0]) / max(t[-1] - t[0], 1e-6) * (w - 50))
    y = lambda v: int(h - 18 - (v - lo) / max(hi - lo, 1e-6) * (h - 34))
    for a, b in tspans:
        cv2.rectangle(img, (x(a), 0), (x(b), h), (55, 50, 30), -1)
    for arr, col, th in arrs:
        pts = [(x(tt), y(v)) if np.isfinite(v) else None for tt, v in zip(t, arr)]
        for p, q in zip(pts[:-1], pts[1:]):
            if p is not None and q is not None:                # trames consécutives valides -> segment
                cv2.line(img, p, q, col, th, cv2.LINE_AA)
    cv2.putText(img, f"{title}   [{lo:.2f} ; {hi:.2f}] {unit}", (44, 14), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (220, 220, 220), 1, cv2.LINE_AA)
    return img


def compare_figure(raw, clean, report, out_path, person=0, n_tiles=6):
    """raw, clean : SkeletonSequence. Écrit un .jpg : squelettes avant (gris) / après (couleur) + séries temporelles."""
    t = raw.t
    J0, J1 = raw.joints[:, person].astype(np.float64), clean.joints[:, person].astype(np.float64)
    P1 = clean.present[:, person]
    idx = np.where(P1)[0]
    picks = idx[np.linspace(0, len(idx) - 1, n_tiles).astype(int)] if len(idx) else []
    tw, th = 300, 360
    tiles = []
    for k in picks:
        img = np.full((th, tw, 3), 28, np.uint8)
        c = 0.5 * (J1[k, 23] + J1[k, 24])
        org = (tw // 2, th * 0.55, c[0], c[1] - 0.2)
        _front(img, J0[k], (120, 120, 120), org, 130, 1)
        _front(img, J1[k], (60, 76, 231), org, 130, 2)
        cv2.putText(img, f"t={t[k]:.2f}s", (6, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 255), 1, cv2.LINE_AA)
        tiles.append(img)
    side_tiles = []
    for k in picks:
        img = np.full((th, tw, 3), 28, np.uint8)
        c = 0.5 * (J1[k, 23] + J1[k, 24])
        org = (tw // 2, th * 0.55, c[2], c[1] - 0.2)
        cv2.line(img, (tw // 2, 0), (tw // 2, th), (60, 60, 60), 1)
        _side(img, J0[k], (120, 120, 120), org, 130, 1)
        _side(img, J1[k], (60, 76, 231), org, 130, 2)
        cv2.putText(img, "vue de cote (camera a gauche)", (6, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (200, 200, 200), 1, cv2.LINE_AA)
        side_tiles.append(img)
    top = np.hstack(tiles) if tiles else np.full((th, tw, 3), 28, np.uint8)
    if side_tiles:
        top = np.vstack([top, np.hstack(side_tiles)])
    W = top.shape[1]
    rp = report["persons"][person]
    tsp = [(a + t[0], b + t[0]) for a, b in [(s0, s1) for s0, s1 in rp.get("tpose_segments", [])]] if False else rp.get("tpose_segments", [])
    sw0 = np.linalg.norm(J0[:, 11] - J0[:, 12], axis=1)
    sw1 = np.linalg.norm(J1[:, 11] - J1[:, 12], axis=1)
    panels = [
        _series(W, 150, t, [(np.where(P1, J0[:, 15, 0], np.nan), (110, 110, 110), 1), (J1[:, 15, 0], (60, 76, 231), 2)],
                "poignet gauche : position horizontale X (gris = brut, rouge = nettoyé ; zone brune = T-pose)", tsp),
        _series(W, 150, t, [(np.where(P1, J0[:, 27, 1], np.nan), (110, 110, 110), 1), (J1[:, 27, 1], (60, 76, 231), 2)],
                "cheville gauche : hauteur Y (Y vers le bas)", tsp),
        _series(W, 150, t, [(np.where(P1, sw0, np.nan), (110, 110, 110), 1), (sw1, (60, 76, 231), 2)],
                "largeur d'épaules (la vraie valeur est constante)", tsp),
    ]
    cv2.imwrite(str(out_path), np.vstack([top] + panels), [cv2.IMWRITE_JPEG_QUALITY, 88])
    return out_path
