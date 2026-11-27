# -*- coding: utf-8 -*-
"""
calib.py - Modèle de caméra Femto Bolt (profondeur + couleur) lu dans le .bag.

Conventions (repère caméra Orbbec, identique à OpenCV) :  X droite, Y bas, Z devant (mètres).

Choix de conception :
  * la couleur est « dé-distordue » une fois par trame (cv2.remap, cartes précalculées) ;
    tout le reste utilise alors un modèle sténopé simple (fx, fy, cx, cy) ;
  * les rayons de la profondeur (coordonnées normalisées dé-distordues) sont précalculés une fois ;
  * extrinsèques profondeur -> couleur : rotation ORTHONORMALISÉE (le fichier la stocke avec une
    légère erreur d'échelle) et translation convertie de mm en m.
"""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from .bag_reader import StreamInfo


def orthonormalize(R: np.ndarray) -> np.ndarray:
    """Plus proche rotation de R (décomposition polaire par SVD)."""
    u, _, vt = np.linalg.svd(R.astype(np.float64))
    r = u @ vt
    if np.linalg.det(r) < 0:
        u[:, -1] *= -1
        r = u @ vt
    return r


def _cv_dist(d8: np.ndarray) -> np.ndarray:
    """Ordre Orbbec (k1,k2,k3,k4,k5,k6,p1,p2) -> ordre OpenCV (k1,k2,p1,p2,k3,k4,k5,k6)."""
    d = np.asarray(d8, np.float64)
    return np.array([d[0], d[1], d[6], d[7], d[2], d[3], d[4], d[5]], np.float64)


@dataclass
class Intrinsics:
    fx: float
    fy: float
    cx: float
    cy: float
    width: int
    height: int

    @property
    def K(self) -> np.ndarray:
        return np.array([[self.fx, 0, self.cx], [0, self.fy, self.cy], [0, 0, 1]], np.float64)


class Calibration:
    """Calibration complète à partir des StreamInfo d'un .bag."""

    def __init__(self, depth: StreamInfo, color: StreamInfo | None = None):
        if depth.fx <= 0 or depth.width <= 0:
            raise ValueError("Intrinsèques de la profondeur introuvables dans ce .bag "
                             "(profil de flux absent). Voir la liste des topics avec bag_info.py.")
        if color is not None and color.fx <= 0:
            color = None                      # sans calibration couleur : profondeur seule
        self.depth = Intrinsics(depth.fx, depth.fy, depth.cx, depth.cy, depth.width, depth.height)
        self._depth_dist = _cv_dist(depth.dist)
        self.has_color = color is not None
        self.color: Intrinsics | None = None
        self.R_dc = np.eye(3)                 # profondeur -> couleur
        self.t_dc = np.zeros(3)               # mètres
        if color is not None:
            self.color = Intrinsics(color.fx, color.fy, color.cx, color.cy, color.width, color.height)
            self._color_dist = _cv_dist(color.dist)
            # l'extrinsèque est stocké dans le profil du flux profondeur
            if np.abs(depth.rotation).sum() > 1e-6:
                self.R_dc = orthonormalize(depth.rotation)
                self.t_dc = depth.translation_mm.astype(np.float64) / 1000.0
            self.map1, self.map2 = cv2.initUndistortRectifyMap(
                self.color.K, self._color_dist, None, self.color.K,
                (color.width, color.height), cv2.CV_16SC2)
        # rayons normalisés de chaque pixel de profondeur (dé-distordus)
        h, w = depth.height, depth.width
        v, u = np.mgrid[0:h, 0:w].astype(np.float64)
        pts = np.stack([u.ravel(), v.ravel()], 1).reshape(-1, 1, 2)
        und = cv2.undistortPoints(pts, self.depth.K, self._depth_dist).reshape(h, w, 2)
        self.rays = und.astype(np.float32)    # (H, W, 2) = (x/z, y/z)

    # -- couleur ----------------------------------------------------------------
    def undistort_color(self, bgr: np.ndarray) -> np.ndarray:
        return cv2.remap(bgr, self.map1, self.map2, cv2.INTER_LINEAR)

    # -- profondeur -> nuage de points ---------------------------------------------
    def depth_to_points(self, depth_mm: np.ndarray, min_mm: float = 250.0, max_mm: float = 6000.0):
        """Renvoie (points (N,3) en m dans le repère PROFONDEUR, masque valide (H,W))."""
        valid = (depth_mm >= min_mm) & (depth_mm <= max_mm)
        z = depth_mm[valid].astype(np.float32) / 1000.0
        rays = self.rays[valid]
        pts = np.column_stack([rays[:, 0] * z, rays[:, 1] * z, z])
        return pts, valid

    def depth_to_color_frame(self, pts_depth: np.ndarray) -> np.ndarray:
        """Points du repère profondeur -> repère couleur (m)."""
        return pts_depth @ self.R_dc.T.astype(np.float32) + self.t_dc.astype(np.float32)

    def project_color(self, pts_color: np.ndarray, scale: float = 1.0):
        """Projection sténopé sur la couleur dé-distordue. Renvoie (u, v, z)."""
        c = self.color
        z = pts_color[:, 2]
        u = (c.fx * pts_color[:, 0] / z + c.cx) * scale
        v = (c.fy * pts_color[:, 1] / z + c.cy) * scale
        return u, v, z

    def register_depth_to_color(self, depth_mm: np.ndarray, scale: float = 0.5,
                                min_mm: float = 250.0, max_mm: float = 6000.0) -> np.ndarray:
        """
        Carte de profondeur (m, float32, 0 = inconnu) recalée sur la couleur dé-distordue,
        à la résolution couleur x scale. Le point le plus proche gagne (z-buffer) et les petits
        trous dus au sur-échantillonnage sont comblés.
        """
        assert self.color is not None, "calibration couleur absente"
        pts, _ = self.depth_to_points(depth_mm, min_mm, max_mm)
        pc = self.depth_to_color_frame(pts)
        u, v, z = self.project_color(pc, scale)
        H, W = int(round(self.color.height * scale)), int(round(self.color.width * scale))
        ui, vi = np.round(u).astype(np.int32), np.round(v).astype(np.int32)
        ok = (z > 0.05) & (ui >= 0) & (ui < W) & (vi >= 0) & (vi < H)
        ui, vi, z = ui[ok], vi[ok], z[ok]
        order = np.argsort(-z)                       # le plus loin d'abord, le plus proche écrase
        zmap = np.zeros((H, W), np.float32)
        zmap[vi[order], ui[order]] = z[order]
        # comblement des trous : minimum local sur les voisins valides
        big = np.where(zmap > 0, zmap, np.float32(1e6))
        filled = cv2.erode(big, np.ones((3, 3), np.uint8))
        out = np.where(zmap > 0, zmap, np.where(filled < 1e5, filled, 0)).astype(np.float32)
        return out

    @classmethod
    def from_bag(cls, bag) -> "Calibration":
        s = bag.info.streams
        if "depth" not in s:
            raise ValueError("Ce .bag ne contient pas de flux profondeur")
        return cls(s["depth"], s.get("color"))
