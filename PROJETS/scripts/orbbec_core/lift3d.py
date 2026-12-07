# -*- coding: utf-8 -*-
"""
lift3d.py - Passage des repères 2D MediaPipe aux articulations 3D métriques (repère caméra).

Méthode (par personne et par trame) :
  1. profondeur de SURFACE mesurée sous chaque articulation (quantile bas d'un petit voisinage de la carte
     de profondeur recalée sur la couleur : évite de mélanger corps et fond au bord des silhouettes) ;
  2. correction « surface -> centre de l'articulation » (le capteur voit la peau, pas l'os) ;
  3. recalage de ces mesures sur les coordonnées métriques MediaPipe (world landmarks) : on estime la
     profondeur z0 de l'origine du corps, puis on rejette les mesures aberrantes (reflet, main devant
     le torse, bruit solaire) en les remplaçant par la profondeur prédite ;
  4. si aucune mesure n'est exploitable (vêtements noirs, soleil...), la distance est estimée par la
     taille apparente du corps (longueurs réelles MediaPipe / longueurs en pixels) : mode 1.
"""
from __future__ import annotations

import numpy as np

# décalage surface -> centre (m, le long du rayon de vue) - valeurs indicatives, à régler
OFFSET = np.zeros(33, np.float32)
OFFSET[0:7] = 0.07
OFFSET[7:9] = 0.03
OFFSET[9:11] = 0.06
OFFSET[11:13] = 0.06
OFFSET[13:15] = 0.035
OFFSET[15:17] = 0.03
OFFSET[17:23] = 0.015
OFFSET[23:25] = 0.09
OFFSET[25:27] = 0.05
OFFSET[27:29] = 0.04
OFFSET[29:31] = 0.03
OFFSET[31:33] = 0.02

TORSO = (11, 12, 23, 24)
_BONES = [(11, 23), (12, 24), (11, 12), (23, 24), (11, 13), (12, 14), (23, 25), (24, 26), (13, 15), (14, 16)]


def sample_depth(zmap: np.ndarray, u: np.ndarray, v: np.ndarray, scale: float,
                 radius: int = 3, min_valid: float = 0.25, quantile: float = 30.0) -> np.ndarray:
    """Profondeur de surface (m) sous des pixels couleur (u, v). NaN si trop peu de mesures."""
    H, W = zmap.shape
    out = np.full(len(u), np.nan, np.float32)
    for i in range(len(u)):
        if not (np.isfinite(u[i]) and np.isfinite(v[i])):
            continue
        x, y = int(round(u[i] * scale)), int(round(v[i] * scale))
        if x < 0 or x >= W or y < 0 or y >= H:
            continue
        patch = zmap[max(0, y - radius):y + radius + 1, max(0, x - radius):x + radius + 1]
        vals = patch[patch > 0]
        if vals.size >= min_valid * patch.size and vals.size > 0:
            out[i] = np.percentile(vals, quantile)
    return out


def _z0_from_scale(px: np.ndarray, vis: np.ndarray, world: np.ndarray, f: float, vis_thr: float):
    ests = []
    for a, b in _BONES:
        if vis[a] < vis_thr or vis[b] < vis_thr:
            continue
        lpx = float(np.linalg.norm(px[a] - px[b]))
        lw = float(np.linalg.norm(world[a, :2] - world[b, :2]))      # composante dans le plan image
        if lpx > 20.0 and lw > 0.10:
            z_mid = f * lw / lpx
            ests.append(z_mid - 0.5 * (world[a, 2] + world[b, 2]))
    return float(np.median(ests)) if len(ests) >= 2 else None


def rigid_pose_fit(lm_px, vis, world, meas, ok, z0, intr, vis_thr=0.5, sig_px=4.0, sig_z=0.04, sig_rot=0.2):
    """Ajuste UNE pose rigide (rotation + translation, échelle 1) du modèle 3D métrique de MediaPipe (`world`, centré
    sur le bassin) sur les pixels 2D (reprojection) et sur les profondeurs mesurées `meas[ok]`. Renvoie (z des 33
    articulations, rotation en vecteur) ou None. Un a priori sur la rotation (sig_rot, rad) ramène vers « aucune
    correction » quand les mesures manquent : sans profondeur mesurée, on retombe sur le comportement d'origine.
    L'échelle reste fixée à 1 : la laisser libre dégrade l'erreur de profondeur (test sur points masqués)."""
    from scipy.optimize import least_squares
    from scipy.spatial.transform import Rotation
    fx, fy, cx, cy = intr
    use = vis >= vis_thr
    if use.sum() < 6:
        return None
    W = world.astype(np.float64)
    uv, Wu = lm_px[use].astype(np.float64), W[use]
    Wm, zm = W[ok], meas[ok]
    hip = lm_px[[23, 24]].astype(np.float64).mean(0)
    t0 = np.array([(hip[0] - cx) / fx * z0, (hip[1] - cy) / fy * z0, z0])

    def res(p):
        R = Rotation.from_rotvec(p[:3]).as_matrix()
        P = Wu @ R.T + p[3:]
        zz = np.maximum(P[:, 2], 0.1)
        r2 = np.concatenate([fx * P[:, 0] / zz + cx - uv[:, 0], fy * P[:, 1] / zz + cy - uv[:, 1]]) / sig_px
        rz = ((Wm @ R.T + p[3:])[:, 2] - zm) / sig_z
        return np.concatenate([r2, rz, p[:3] / sig_rot])

    sol = least_squares(res, np.concatenate([np.zeros(3), t0]), loss="soft_l1", f_scale=2.0, max_nfev=60)
    R = Rotation.from_rotvec(sol.x[:3]).as_matrix()
    return (W @ R.T + sol.x[3:])[:, 2], sol.x[:3]


def lift_person(lm_px: np.ndarray, vis: np.ndarray, world: np.ndarray, zmap: np.ndarray, scale: float,
                intr: tuple[float, float, float, float], vis_thr: float = 0.5, tol: float = 0.30,
                rigid_fit: bool = False):
    """
    lm_px (33,2) pixels de l'image couleur dé-distordue ; vis (33,) ; world (33,3) mètres MediaPipe.
    Renvoie (joints (33,3) repère caméra en m, confidence (33,), mode, measured (33,) bool) ;
    mode 0 = profondeur mesurée, 1 = estimée par la taille, 2 = impossible (joints NaN) ;
    measured[i] = la profondeur de l'articulation i vient bien du capteur (et non d'une prédiction).
    """
    fx, fy, cx, cy = intr
    u, v = lm_px[:, 0].astype(np.float64), lm_px[:, 1].astype(np.float64)
    wz = world[:, 2].astype(np.float64)
    surf = sample_depth(zmap, u, v, scale)
    meas = surf.astype(np.float64) + OFFSET
    good = np.isfinite(meas) & (vis >= vis_thr)

    mode = 0
    cand = good & np.isin(np.arange(33), TORSO)
    if not cand.any():
        cand = good
    if cand.any():
        z0 = float(np.median(meas[cand] - wz[cand]))
    else:
        z0 = _z0_from_scale(lm_px, vis, world, 0.5 * (fx + fy), vis_thr)
        mode = 1
        if z0 is None:
            return np.full((33, 3), np.nan, np.float32), np.zeros(33, np.float32), 2, np.zeros(33, bool)

    pred = z0 + wz
    if mode == 0:
        ok = good & (np.abs(meas - pred) < tol)
        if ok.sum() >= 3:                                   # 2e passe : z0 sur les mesures retenues
            z0 = float(np.median(meas[ok] - wz[ok]))
            pred = z0 + wz
            ok = good & (np.abs(meas - pred) < tol)
        if rigid_fit and ok.sum() >= 3:                     # pose rigide : profondeur prédite cohérente avec les pixels 2D
            fit = rigid_pose_fit(lm_px, vis, world, meas, ok, z0, intr, vis_thr)
            if fit is not None:
                pred = fit[0]          # seules les profondeurs PRÉDITES changent : les mesures déjà retenues restent
    else:
        ok = np.zeros(33, bool)
    z = np.where(ok, meas, pred)
    z = np.clip(z, 0.3, 10.0)
    joints = np.stack([(u - cx) / fx * z, (v - cy) / fy * z, z], axis=1).astype(np.float32)
    conf = vis.astype(np.float32) * np.where(ok, 1.0, 0.5).astype(np.float32)
    if mode == 1:
        conf *= 0.7
    return joints, np.clip(conf, 0, 1), mode, ok
