# -*- coding: utf-8 -*-
"""
detect.py - Détecteurs de squelette 2D/3D relatif : MediaPipe seul (1 personne) ou YOLO + BoT-SORT + MediaPipe
(1 à 4 personnes). Les imports lourds (mediapipe, ultralytics, torch) sont faits à la création.
Toutes les entrées sont des images BGR couleur DÉ-DISTORDUES.
"""
from __future__ import annotations

import contextlib
import os
import sys
import urllib.request
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

os.environ.setdefault("GLOG_minloglevel", "2")
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "3")

MP_MODEL_NAME = "pose_landmarker_heavy.task"
MP_MODEL_URL = ("https://storage.googleapis.com/mediapipe-models/pose_landmarker/"
                "pose_landmarker_heavy/float16/1/pose_landmarker_heavy.task")


@contextlib.contextmanager
def quiet_stderr():
    """Masque les messages C++ (LiteRT/XNNPACK) de MediaPipe ; les erreurs Python restent visibles."""
    saved = devnull = None
    try:
        sys.stderr.flush()
        saved, devnull = os.dup(2), os.open(os.devnull, os.O_WRONLY)
        os.dup2(devnull, 2)
    except Exception:
        saved = None
    try:
        yield
    finally:
        if saved is not None:
            os.dup2(saved, 2)
            os.close(saved)
            os.close(devnull)


@dataclass
class Detection:
    track_id: int
    lm_px: np.ndarray        # (33,2) pixels de l'image complète
    vis: np.ndarray          # (33,) visibilité 0..1
    world: np.ndarray        # (33,3) mètres MediaPipe, origine = centre des hanches
    bbox: tuple              # (x1,y1,x2,y2)


def ensure_mediapipe_model(models_dir: str | Path) -> str:
    models_dir = Path(models_dir)
    models_dir.mkdir(parents=True, exist_ok=True)
    p = models_dir / MP_MODEL_NAME
    if not p.is_file():
        print(f"Téléchargement du modèle MediaPipe ({MP_MODEL_NAME}) ...")
        urllib.request.urlretrieve(MP_MODEL_URL, str(p))
    return str(p)


def resolve_device(device: str = "auto") -> str | int:
    if device != "auto":
        return device
    try:
        import torch
        return 0 if torch.cuda.is_available() else "cpu"
    except Exception:
        return "cpu"


def _make_landmarker(model_path: str, video: bool, min_det: float, min_track: float):
    import mediapipe as mp  # noqa: F401
    from mediapipe.tasks import python as mp_python
    from mediapipe.tasks.python import vision
    with open(model_path, "rb") as f:                      # buffer : robuste aux chemins accentués
        buf = f.read()
    kw = dict(base_options=mp_python.BaseOptions(model_asset_buffer=buf), num_poses=1,
              min_pose_detection_confidence=min_det)
    if video:
        kw.update(running_mode=vision.RunningMode.VIDEO, min_tracking_confidence=min_track)
    else:
        kw.update(running_mode=vision.RunningMode.IMAGE)
    with quiet_stderr():
        return vision.PoseLandmarker.create_from_options(vision.PoseLandmarkerOptions(**kw))


def _to_arrays(res, x1: int, y1: int, x2: int, y2: int):
    lm = res.pose_landmarks[0]
    wl = res.pose_world_landmarks[0]
    bw, bh = x2 - x1, y2 - y1
    px = np.array([[x1 + p.x * bw, y1 + p.y * bh] for p in lm], np.float32)
    vis = np.array([getattr(p, "visibility", 1.0) or 0.0 for p in lm], np.float32)
    world = np.array([[p.x, p.y, p.z] for p in wl], np.float32)
    return px, vis, world


class MediaPipeSingle:
    """Une personne : MediaPipe en mode vidéo (suivi temporel natif)."""
    name = "mediapipe"

    def __init__(self, models_dir: str | Path, min_det: float = 0.5, min_track: float = 0.5):
        import mediapipe as mp
        self._mp = mp
        self._lm = _make_landmarker(ensure_mediapipe_model(models_dir), True, min_det, min_track)
        self._last_ms = -1

    def detect(self, bgr: np.ndarray, t: float) -> list[Detection]:
        h, w = bgr.shape[:2]
        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        img = self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=rgb)
        ms = max(int(t * 1000.0), self._last_ms + 1)        # strictement croissant
        self._last_ms = ms
        with quiet_stderr():
            res = self._lm.detect_for_video(img, ms)
        if not (res.pose_landmarks and res.pose_world_landmarks):
            return []
        px, vis, world = _to_arrays(res, 0, 0, w, h)
        return [Detection(1, px, vis, world, (0, 0, w, h))]

    def close(self):
        self._lm.close()


class YoloMediaPipe:
    """1 à 4 personnes : YOLO (boîtes) + BoT-SORT (identités) + MediaPipe sur chaque boîte."""
    name = "yolo"

    def __init__(self, models_dir: str | Path, yolo_model: str = "yolo11m.pt", conf: float = 0.5,
                 max_persons: int = 4, device: str = "auto", imgsz: int = 960, min_det: float = 0.45):
        import mediapipe as mp
        from ultralytics import YOLO
        self._mp = mp
        models_dir = Path(models_dir)
        local = models_dir / Path(yolo_model).name
        models_dir.mkdir(parents=True, exist_ok=True)
        self._yolo = YOLO(str(yolo_model if os.path.isfile(yolo_model) else local))
        self._conf, self._max, self._imgsz = conf, max_persons, imgsz
        self._device = resolve_device(device)
        self._lm = _make_landmarker(ensure_mediapipe_model(models_dir), False, min_det, 0.5)

    def detect(self, bgr: np.ndarray, t: float) -> list[Detection]:
        h, w = bgr.shape[:2]
        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        out: list[Detection] = []
        r = self._yolo.track(bgr, classes=[0], persist=True, tracker="botsort.yaml", conf=self._conf,
                             device=self._device, imgsz=self._imgsz, verbose=False)
        if not r or r[0].boxes is None or r[0].boxes.id is None:
            return out
        boxes = r[0].boxes.xyxy.cpu().numpy()
        ids = r[0].boxes.id.int().cpu().tolist()
        confs = r[0].boxes.conf.cpu().numpy()
        order = np.argsort(-confs)[: self._max]
        for k in order:
            x1f, y1f, x2f, y2f = boxes[k]
            mx, my = 0.08 * (x2f - x1f) + 10, 0.06 * (y2f - y1f) + 10
            x1, y1 = max(0, int(x1f - mx)), max(0, int(y1f - my))
            x2, y2 = min(w, int(x2f + mx)), min(h, int(y2f + my))
            if x2 - x1 < 32 or y2 - y1 < 48:
                continue
            crop = np.ascontiguousarray(rgb[y1:y2, x1:x2])
            with quiet_stderr():
                res = self._lm.detect(self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=crop))
            if res.pose_landmarks and res.pose_world_landmarks:
                px, vis, world = _to_arrays(res, x1, y1, x2, y2)
                out.append(Detection(int(ids[k]), px, vis, world, (x1, y1, x2, y2)))
        return out

    def close(self):
        self._lm.close()
