# -*- coding: utf-8 -*-
"""
floor.py - Plan du sol et repère MONDE.

Repère monde : origine au sol à la verticale de la caméra, X = droite de la caméra (projetée sur le sol),
Y = devant (côté scène), Z = haut. Repère direct, identique à la convention de Blender (Z haut, Y devant).
Le repère caméra (X droite, Y bas, Z devant) devient donc :  monde = R @ (p - p0).
"""
from __future__ import annotations

import numpy as np

LEVEL_UP = np.array([0.0, -1.0, 0.0])    # verticale (vers le haut) d'une caméra de niveau, repère caméra
DEFAULT_CAMERA_HEIGHT = 1.0           # m, si les pieds ne permettent pas de la déduire


def estimate_floor_plane(points: np.ndarray, up_guess: np.ndarray | None = None, max_tilt_deg: float = 25.0,
                         inlier_tol: float = 0.02, iters: int = 400, n_sub: int = 30000,
                         seed: int = 0, side: str = "below"):
    """
    RANSAC sur un nuage (N,3) en repère caméra. Cherche le plus grand plan horizontal (normale proche de la
    verticale) situé SOUS la caméra (side="below" : le sol, hauteur 0,15 à 4,5 m) ou AU-DESSUS (side="above" :
    le plafond, 0,5 à 6 m). Distinguer les deux est indispensable : en intérieur, le plafond est souvent le plus
    grand plan mesuré (le sol sombre ou brillant ne renvoie rien). Renvoie (plane[4], inlier_fraction) avec
    n·p + d = 0, n vers le haut, d = hauteur de la caméra au-dessus du plan (négatif pour un plafond),
    ou (None, 0.0) si rien de crédible.
    """
    if up_guess is None:
        up_guess = np.array([0.0, -1.0, 0.0])      # caméra : Y vers le bas -> le haut est -Y
    pts = np.asarray(points, np.float64)
    if len(pts) < 500:
        return None, 0.0
    rng = np.random.default_rng(seed)
    if len(pts) > n_sub:
        pts = pts[rng.choice(len(pts), n_sub, replace=False)]
    cos_min = np.cos(np.radians(max_tilt_deg))
    best, best_n = None, 0
    idx = rng.integers(0, len(pts), size=(iters, 3))
    p0, p1, p2 = pts[idx[:, 0]], pts[idx[:, 1]], pts[idx[:, 2]]
    n = np.cross(p1 - p0, p2 - p0)
    norm = np.linalg.norm(n, axis=1)
    ok = norm > 1e-9
    n[ok] /= norm[ok, None]
    flip = (n @ up_guess) < 0
    n[flip] *= -1
    ok &= (n @ up_guess) > cos_min
    dh = -np.einsum("ij,ij->i", n, p0)                       # signé : > 0 plan sous la caméra, < 0 au-dessus
    lo, hi = (0.3, 4.5) if side == "below" else (-6.0, -0.8)
    ok &= (dh > lo) & (dh < hi) if side == "below" else (dh > lo) & (dh < hi)
    for k in np.where(ok)[0]:
        d = -n[k] @ p0[k]
        cnt = int((np.abs(pts @ n[k] + d) < inlier_tol).sum())
        if cnt > best_n:
            best, best_n = (n[k].copy(), d), cnt
    if best is None:
        return None, 0.0
    n_, d_ = best
    for _ in range(3):                                   # affinage par moindres carrés
        inl = pts[np.abs(pts @ n_ + d_) < inlier_tol * 1.5]
        if len(inl) < 50:
            break
        c = inl.mean(0)
        _, _, vt = np.linalg.svd(inl - c, full_matrices=False)
        nn = vt[2]
        if nn @ up_guess < 0:
            nn = -nn
        n_, d_ = nn, -nn @ c
    frac = float((np.abs(pts @ n_ + d_) < inlier_tol * 1.5).mean())
    return np.array([*n_, d_]), frac


def plausible_floor(plane: np.ndarray | None, frac: float, min_frac: float = 0.05) -> bool:
    """Sol : plan sous la caméra (0,3 à 4,5 m) et assez grand."""
    if plane is None or frac < min_frac:
        return False
    return 0.3 <= plane[3] <= 4.5


def estimate_ceiling_plane(points: np.ndarray, **kw):
    """Plafond : même méthode, plan situé au-dessus de la caméra. Renvoie (plane, fraction)."""
    return estimate_floor_plane(points, side="above", **kw)


def plausible_ceiling(plane: np.ndarray | None, frac: float, min_frac: float = 0.05) -> bool:
    """Plafond : plan au-dessus de la caméra (0,8 à 6 m) et assez grand."""
    if plane is None or frac < min_frac:
        return False
    return -6.0 <= plane[3] <= -0.8


def world_transform(plane: np.ndarray):
    """Renvoie (R, p0) tels que  monde = (p_cam - p0) @ R.T."""
    n = plane[:3] / np.linalg.norm(plane[:3])
    d = plane[3] / np.linalg.norm(plane[:3])
    ex = np.array([1.0, 0.0, 0.0])
    x = ex - (ex @ n) * n
    x /= np.linalg.norm(x)
    y = np.cross(n, x)
    R = np.stack([x, y, n])                 # lignes = axes monde exprimés en repère caméra
    p0 = -d * n                              # pied de la caméra sur le plan
    return R, p0


def camera_to_world(points: np.ndarray, plane: np.ndarray) -> np.ndarray:
    """Convertit des points (..., 3) du repère caméra vers le repère monde (sol à Z = 0)."""
    R, p0 = world_transform(plane)
    pts = np.asarray(points, np.float64)
    return ((pts - p0) @ R.T).astype(np.float32)


def level_plane(camera_height: float = 1.0, pitch_deg: float = 0.0) -> np.ndarray:
    """Plan de sol supposé quand il n'a pu être mesuré : caméra à la hauteur donnée, inclinée de pitch_deg
    vers le bas (positif = caméra penchée vers le sol)."""
    th = np.radians(pitch_deg)
    n = np.array([0.0, -np.cos(th), -np.sin(th)])     # vertical (vers le haut) vue de la caméra penchée
    return np.array([*n, camera_height])


def camera_height_from_feet(joints, conf, present, up=None, q: float = 75.0, min_frames: int = 15,
                            lo: float = 0.2, hi: float = 2.5):
    """
    Hauteur de la caméra au-dessus du sol déduite des pieds (caméra supposée de niveau, orientée par `up`).
    Par trame : point le plus bas parmi chevilles, talons, orteils (distance sous la caméra) ; le sol est le
    quantile q de ces valeurs (les pieds le touchent au moins (100-q) % du temps). Mesuré sur 2 clips : écart 1 à 4 cm.
    joints (T,P,33,3), conf (T,P,33), present (T,P). Renvoie (hauteur m, nb de trames) ou (None, n).
    """
    up = LEVEL_UP if up is None else np.asarray(up, float)
    low = []
    for p in range(joints.shape[1]):
        J, C = joints[:, p].astype(float), conf[:, p]
        feet = [27, 28, 29, 30, 31, 32]
        ok = present[:, p] & np.all(C[:, 29:33] >= 0.3, axis=1) & np.all(np.isfinite(J[:, 29:33]), axis=(1, 2))
        if ok.any():
            low.append((J[ok][:, feet] @ -up).max(axis=1))
    low = np.concatenate(low) if low else np.array([])
    if len(low) < min_frames:
        return None, int(len(low))
    h = float(np.percentile(low, q))
    return (h if lo <= h <= hi else None), int(len(low))
