# -*- coding: utf-8 -*-
"""
npzv2.py - Format de fichier squelette 3D « v2 » d'Orbbec Studio.

Contenu d'un fichier skeleton_3d_*.npz (aucun objet pickle, lisible avec np.load simple) :

  format_version  int        2
  kind            str        "skeleton3d"
  t               (T,)       secondes depuis le début de la plage traitée (temps réel du .bag)
  t_offset        float      début de la plage dans le .bag (t absolu = t + t_offset)
  fps             float      cadence nominale du flux
  person_ids      (P,)       identités consolidées 1..P
  joints          (T,P,33,3) mètres, REPÈRE CAMÉRA (X droite, Y bas, Z devant), NaN si absent
  confidence      (T,P,33)   0..1  (visibilité x qualité de la mesure de profondeur)
  present         (T,P)      bool, personne détectée sur cette trame
  depth_mode      (T,P)      0 = profondeur mesurée, 1 = estimée par la taille, 255 = absent
  measured        (T,P,33)   bool : la profondeur de l'articulation vient du capteur (sinon prédite)
  joint_names     (33,)      noms MediaPipe
  intrinsics      (4,)       fx, fy, cx, cy de la couleur dé-distordue ; image_size (2,) = w, h
  floor_plane     (4,)       a,b,c,d avec a*x+b*y+c*z+d = 0, normale vers le haut (repère caméra) ; NaN si inconnu
  floor_method    str        "depth_ransac" | "none"
  mp_world        (T,P,33,3) mètres, modèle 3D de MediaPipe centré sur le bassin (float16) : sert à l'ORIENTATION du corps
  up_vector       (3,)       verticale (vers le haut) en repère caméra, NaN si inconnue
  up_method       str        "floor" | "ceiling" | "none"  (le plafond sert quand le sol est invisible)
  ceiling_height  float      distance caméra -> plafond (m), NaN si inconnue
  source_bag, detector, params(json)
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

FORMAT_VERSION = 2

JOINT_NAMES = [
    "nose", "left_eye_inner", "left_eye", "left_eye_outer", "right_eye_inner", "right_eye",
    "right_eye_outer", "left_ear", "right_ear", "mouth_left", "mouth_right", "left_shoulder",
    "right_shoulder", "left_elbow", "right_elbow", "left_wrist", "right_wrist", "left_pinky",
    "right_pinky", "left_index", "right_index", "left_thumb", "right_thumb", "left_hip",
    "right_hip", "left_knee", "right_knee", "left_ankle", "right_ankle", "left_heel",
    "right_heel", "left_foot_index", "right_foot_index",
]
J = {n: i for i, n in enumerate(JOINT_NAMES)}


@dataclass
class SkeletonSequence:
    t: np.ndarray
    joints: np.ndarray
    confidence: np.ndarray
    present: np.ndarray
    depth_mode: np.ndarray
    person_ids: np.ndarray
    fps: float = 30.0
    t_offset: float = 0.0
    intrinsics: np.ndarray = field(default_factory=lambda: np.zeros(4))
    image_size: np.ndarray = field(default_factory=lambda: np.zeros(2))
    floor_plane: np.ndarray = field(default_factory=lambda: np.full(4, np.nan))
    floor_method: str = "none"
    measured: np.ndarray | None = None
    up_vector: np.ndarray = field(default_factory=lambda: np.full(3, np.nan))
    mp_world: np.ndarray | None = None
    up_method: str = "none"
    ceiling_height: float = float("nan")
    source_bag: str = ""
    detector: str = ""
    params: dict = field(default_factory=dict)

    @property
    def n_frames(self) -> int:
        return int(self.joints.shape[0])

    @property
    def n_persons(self) -> int:
        return int(self.joints.shape[1])

    def validate(self) -> None:
        T, P = self.joints.shape[:2]
        assert self.joints.shape == (T, P, 33, 3), "joints doit être (T,P,33,3)"
        assert self.confidence.shape == (T, P, 33)
        assert self.present.shape == (T, P) and self.depth_mode.shape == (T, P)
        assert self.t.shape == (T,) and self.person_ids.shape == (P,)
        if self.mp_world is not None:
            assert self.mp_world.shape == (T, P, 33, 3), "mp_world doit être (T,P,33,3)"

    def has_floor(self) -> bool:
        return bool(np.all(np.isfinite(self.floor_plane)))

    def save(self, path: str | Path) -> Path:
        self.validate()
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(
            path,
            format_version=np.int32(FORMAT_VERSION), kind=np.array("skeleton3d"),
            t=self.t.astype(np.float64), t_offset=np.float64(self.t_offset), fps=np.float64(self.fps),
            person_ids=self.person_ids.astype(np.int32),
            joints=self.joints.astype(np.float32), confidence=self.confidence.astype(np.float32),
            present=self.present.astype(bool), depth_mode=self.depth_mode.astype(np.uint8),
            measured=(self.measured if self.measured is not None else np.zeros(self.confidence.shape, bool)).astype(bool),
            joint_names=np.array(JOINT_NAMES), intrinsics=np.asarray(self.intrinsics, np.float64),
            image_size=np.asarray(self.image_size, np.float64),
            floor_plane=np.asarray(self.floor_plane, np.float64), floor_method=np.array(self.floor_method),
            up_vector=np.asarray(self.up_vector, np.float64),
            **({"mp_world": self.mp_world.astype(np.float16)} if self.mp_world is not None else {}), up_method=np.array(self.up_method),
            ceiling_height=np.float64(self.ceiling_height),
            source_bag=np.array(self.source_bag), detector=np.array(self.detector),
            params=np.array(json.dumps(self.params)),
        )
        return path

    @classmethod
    def load(cls, path: str | Path) -> "SkeletonSequence":
        d = np.load(path, allow_pickle=False)
        ver = int(d["format_version"]) if "format_version" in d.files else 1
        if ver != FORMAT_VERSION:
            raise ValueError(
                f"{Path(path).name} est au format v{ver} ; ce lecteur attend la v{FORMAT_VERSION}. "
                "Ré-extrayez le squelette depuis le .bag avec la nouvelle version.")
        seq = cls(
            t=d["t"], joints=d["joints"], confidence=d["confidence"], present=d["present"],
            depth_mode=d["depth_mode"], person_ids=d["person_ids"], fps=float(d["fps"]),
            t_offset=float(d["t_offset"]), intrinsics=d["intrinsics"], image_size=d["image_size"],
            floor_plane=d["floor_plane"], floor_method=str(d["floor_method"]),
            measured=d["measured"] if "measured" in d.files else None,
            up_vector=d["up_vector"] if "up_vector" in d.files else np.full(3, np.nan),
            mp_world=d["mp_world"].astype(np.float32) if "mp_world" in d.files else None,
            up_method=str(d["up_method"]) if "up_method" in d.files else "none",
            ceiling_height=float(d["ceiling_height"]) if "ceiling_height" in d.files else float("nan"),
            source_bag=str(d["source_bag"]), detector=str(d["detector"]),
            params=json.loads(str(d["params"])),
        )
        seq.validate()
        return seq
