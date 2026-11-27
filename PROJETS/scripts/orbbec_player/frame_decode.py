# -*- coding: utf-8 -*-
"""
frame_decode.py
---------------
Images affichables (BGR) à partir d'un orbbec_core.bag_reader.Frame.
numpy / OpenCV seulement : aucune dépendance au SDK Orbbec ni à Tk.
"""

from dataclasses import dataclass, field

import cv2
import numpy as np

KINDS = ("color", "depth", "ir")
DEPTH_MIN_MM = 250
DEPTH_MAX_MM = 4500


@dataclass
class FrameData:
    """Image courante : un panneau BGR pleine résolution par flux."""
    ms: float = 0.0                                # temps depuis la 1re trame depth (même base que l'export)
    panels: dict = field(default_factory=dict)     # kind -> ndarray BGR
    center_mm: int | None = None                   # distance au centre de la depth


def depth_to_bgr(depth_mm: np.ndarray):
    """Depth uint16 (mm, 0 = invalide) -> fausse couleur à échelle FIXE. Retourne (bgr, centre_mm)."""
    h, w = depth_mm.shape
    win = depth_mm[max(0, h // 2 - 2):h // 2 + 3, max(0, w // 2 - 2):w // 2 + 3]
    valid = win[win > 0]
    center = int(np.median(valid)) if valid.size else None
    clipped = np.clip(depth_mm, DEPTH_MIN_MM, DEPTH_MAX_MM) - DEPTH_MIN_MM
    vis = cv2.convertScaleAbs(clipped, alpha=255.0 / (DEPTH_MAX_MM - DEPTH_MIN_MM))
    bgr = cv2.applyColorMap(vis, cv2.COLORMAP_JET)
    bgr[depth_mm == 0] = 0
    return bgr, center


def ir_to_bgr(ir: np.ndarray):
    hi = max(1.0, float(np.percentile(ir, 99.5)))
    return cv2.cvtColor(cv2.convertScaleAbs(ir, alpha=255.0 / hi), cv2.COLOR_GRAY2BGR)


def frame_to_data(frame) -> FrameData:
    """Frame d'orbbec_core -> FrameData (les flux absents n'ont pas de panneau)."""
    out = FrameData(ms=frame.t * 1000.0)
    if frame.color_bgr is not None:
        out.panels["color"] = frame.color_bgr
    if frame.depth_mm is not None:
        out.panels["depth"], out.center_mm = depth_to_bgr(frame.depth_mm)
    if frame.ir is not None:
        out.panels["ir"] = ir_to_bgr(frame.ir)
    return out
