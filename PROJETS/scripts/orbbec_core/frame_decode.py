# -*- coding: utf-8 -*-
"""
frame_decode.py
---------------
Conversion des trames Orbbec (Color / Depth / IR) en images BGR affichables.
Aucune dépendance à Tk : réutilisable par n'importe quelle interface.
"""

from dataclasses import dataclass, field

import cv2
import numpy as np
from pyorbbecsdk import OBFormat

KINDS = ("color", "depth", "ir")
_GETTERS = {"color": "get_color_frame", "depth": "get_depth_frame", "ir": "get_ir_frame"}

DEPTH_MIN_MM = 250
DEPTH_MAX_MM = 4500


@dataclass
class FrameData:
    """Image courante : un panneau BGR pleine résolution par flux."""
    ms: float = 0.0
    panels: dict = field(default_factory=dict)  # kind -> ndarray BGR
    center_mm: int | None = None                # distance au centre du panneau depth


def frames_in(frameset):
    """Itère (kind, frame) pour chaque flux présent dans un frameset."""
    for kind in KINDS:
        getter = getattr(frameset, _GETTERS[kind], None)
        frame = getter() if getter else None
        if frame is not None:
            yield kind, frame


def color_to_bgr(frame):
    fmt = frame.get_format()
    data = np.frombuffer(frame.get_data(), dtype=np.uint8)
    h, w = frame.get_height(), frame.get_width()
    if fmt == OBFormat.MJPG:
        return cv2.imdecode(data, cv2.IMREAD_COLOR)
    if fmt == OBFormat.RGB:
        return cv2.cvtColor(data.reshape((h, w, 3)), cv2.COLOR_RGB2BGR)
    if fmt == OBFormat.BGR:
        return data.reshape((h, w, 3)).copy()
    if fmt == OBFormat.BGRA:
        return cv2.cvtColor(data.reshape((h, w, 4)), cv2.COLOR_BGRA2BGR)
    if fmt == OBFormat.YUYV:
        return cv2.cvtColor(data.reshape((h, w, 2)), cv2.COLOR_YUV2BGR_YUY2)
    if fmt == OBFormat.UYVY:
        return cv2.cvtColor(data.reshape((h, w, 2)), cv2.COLOR_YUV2BGR_UYVY)
    return cv2.imdecode(data, cv2.IMREAD_COLOR)


def depth_to_bgr(frame):
    """Depth 16 bits (mm) -> fausse couleur à échelle FIXE (pas de scintillement). Retourne (bgr, centre_mm)."""
    h, w = frame.get_height(), frame.get_width()
    d = np.frombuffer(frame.get_data(), dtype=np.uint16)[: h * w].reshape((h, w))
    center = int(d[h // 2, w // 2])
    clipped = np.clip(d, DEPTH_MIN_MM, DEPTH_MAX_MM) - DEPTH_MIN_MM
    vis = cv2.convertScaleAbs(clipped, alpha=255.0 / (DEPTH_MAX_MM - DEPTH_MIN_MM))
    bgr = cv2.applyColorMap(vis, cv2.COLORMAP_JET)
    bgr[d == 0] = 0  # pixels sans mesure en noir
    return bgr, center


def ir_to_bgr(frame):
    h, w = frame.get_height(), frame.get_width()
    raw = frame.get_data()
    if len(raw) >= h * w * 2:
        arr = np.frombuffer(raw, dtype=np.uint16)[: h * w].reshape((h, w))
    else:
        arr = np.frombuffer(raw, dtype=np.uint8)[: h * w].reshape((h, w))
    hi = max(1.0, float(np.percentile(arr, 99.5)))
    vis = cv2.convertScaleAbs(arr, alpha=255.0 / hi)
    return cv2.cvtColor(vis, cv2.COLOR_GRAY2BGR)


def decode_frames(frames: dict, ms: float) -> FrameData:
    """frames : kind -> frame SDK. Retourne un FrameData prêt à afficher."""
    out = FrameData(ms=ms)
    for kind, frame in frames.items():
        if kind == "color":
            img = color_to_bgr(frame)
        elif kind == "depth":
            img, out.center_mm = depth_to_bgr(frame)
        else:
            img = ir_to_bgr(frame)
        if img is not None:
            out.panels[kind] = img
    return out
