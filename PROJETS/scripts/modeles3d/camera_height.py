# -*- coding: utf-8 -*-
r"""camera_height.py - hauteur de la caméra au-dessus du sol, lue dans le .npz squelette du même .bag.

Le .npz squelette (format v2) contient floor_plane = (a, b, c, d), plan du sol en repère caméra (caméra à l'origine) :
la hauteur de l'objectif est la distance de l'origine à ce plan : |d| / ||(a, b, c)||. Elle reste juste même si la
caméra est inclinée (distance perpendiculaire au sol).

    from camera_height import find_camera_height
    r = find_camera_height(r"..\captures\npx\cloud_3d_test_vox10mm.npz", npx_dir)
    if r: print(r.height_m, r.source, r.tilt_deg)
"""
import glob
import os
import re
from dataclasses import dataclass

import numpy as np

H_MIN, H_MAX = 0.3, 2.5          # hauteurs plausibles (m)


@dataclass
class CamHeight:
    height_m: float
    source: str                  # chemin du .npz squelette
    tilt_deg: float              # inclinaison de la caméra (écart entre la normale du sol et la verticale de l'image)
    method: str


def _scalar_str(d, key):
    return str(d[key]) if key in d.files else ""


def bag_key(cloud_path: str) -> str:
    """Nom du .bag d'origine (sans extension) : lu dans le nuage s'il l'enregistre, sinon déduit du nom de fichier."""
    try:
        d = np.load(cloud_path, allow_pickle=False)
        sb = _scalar_str(d, "source_bag")
        if sb:
            return os.path.splitext(os.path.basename(sb.replace("\\", "/")))[0]
    except Exception:
        pass
    s = os.path.splitext(os.path.basename(cloud_path))[0]
    s = re.sub(r"^cloud_3d_", "", s)
    s = re.sub(r"_vox\d+mm.*$", "", s)
    return s


def height_from_plane(plane):
    p = np.asarray(plane, np.float64)
    if p.shape != (4,) or not np.all(np.isfinite(p)):
        return None
    n = np.linalg.norm(p[:3])
    if n < 1e-9:
        return None
    h = abs(p[3]) / n
    # la normale du sol vers le haut = -Y caméra (Y vers le bas) quand la caméra est de niveau
    cosang = float(np.clip(abs(p[1]) / n, 0.0, 1.0))
    return h, float(np.degrees(np.arccos(cosang)))


def find_camera_height(cloud_path: str, npx_dir: str | None = None):
    """Cherche le squelette du même .bag (champ source_bag) ; préfère les fichiers *_clean ; sinon le plus récent."""
    key = bag_key(cloud_path)
    dirs = [os.path.dirname(os.path.abspath(cloud_path))]
    if npx_dir and os.path.abspath(npx_dir) not in dirs:
        dirs.append(os.path.abspath(npx_dir))
    cands = []
    for dr in dirs:
        cands += glob.glob(os.path.join(dr, "skeleton_3d_*.npz"))
    best = []
    for f in sorted(set(cands)):
        try:
            d = np.load(f, allow_pickle=False)
            if "floor_plane" not in d.files:
                continue
            sb = os.path.splitext(os.path.basename(_scalar_str(d, "source_bag").replace("\\", "/")))[0]
            if not (sb == key or (sb and (sb.startswith(key) or key.startswith(sb)))):
                continue
            r = height_from_plane(d["floor_plane"])
            if r is None:
                continue
            h, tilt = r
            if not H_MIN <= h <= H_MAX:
                continue
            best.append((("clean" in os.path.basename(f).lower()), os.path.getmtime(f), f, h, tilt,
                         _scalar_str(d, "floor_method") or "?"))
        except Exception:
            continue
    if not best:
        return None
    best.sort(key=lambda t: (t[0], t[1]), reverse=True)
    _, _, f, h, tilt, meth = best[0]
    return CamHeight(h, f, tilt, meth)
