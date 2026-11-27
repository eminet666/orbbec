# -*- coding: utf-8 -*-
"""
tracks.py - Consolidation des identités.

Un traqueur (BoT-SORT) attribue un NOUVEL identifiant après une occlusion ou un croisement : 4 danseurs
peuvent produire 15 « personnes ». On recolle les fragments dans au plus `max_persons` identités stables,
selon la continuité spatiale (position du bassin en 3D) et temporelle. Les fragments courts ou peu
fiables (chaise, manteau détectés comme personne) sont écartés.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np


@dataclass
class Fragment:
    raw_id: int
    frames: list[int] = field(default_factory=list)
    pos: list[np.ndarray] = field(default_factory=list)      # position du bassin (3,) en m
    conf: list[float] = field(default_factory=list)

    @property
    def first(self) -> int:
        return self.frames[0]

    @property
    def last(self) -> int:
        return self.frames[-1]


def build_fragments(observations: list[dict[int, tuple[np.ndarray, float]]]) -> dict[int, Fragment]:
    """observations[frame] = {raw_id: (pos3, conf)}."""
    frags: dict[int, Fragment] = {}
    for fi, obs in enumerate(observations):
        for rid, (pos, conf) in obs.items():
            f = frags.setdefault(rid, Fragment(rid))
            f.frames.append(fi)
            f.pos.append(np.asarray(pos, np.float64))
            f.conf.append(float(conf))
    return frags


def consolidate(frags: dict[int, Fragment], fps: float = 30.0, max_persons: int = 4,
                min_duration_s: float = 0.5, min_conf: float = 0.35, max_gap_s: float = 6.0,
                v_max: float = 3.0, d0: float = 0.6):
    """
    Renvoie (mapping raw_id -> numéro de personne 0..P-1, rapport dict).
    Un fragment est rattaché à la personne libre (aucun chevauchement temporel) dont la dernière position
    est la plus proche, si la distance reste plausible compte tenu du temps écoulé (v_max m/s + d0).
    """
    kept, dropped = [], []
    for f in sorted(frags.values(), key=lambda x: x.first):
        if len(f.frames) < max(2, int(min_duration_s * fps)) or float(np.mean(f.conf)) < min_conf:
            dropped.append((f.raw_id, "trop court ou peu fiable"))
        else:
            kept.append(f)

    slots: list[dict] = []
    mapping: dict[int, int] = {}
    for f in kept:
        best, best_cost = None, np.inf
        for si, s in enumerate(slots):
            if s["last"] >= f.first:
                continue                                        # chevauchement : autre personne
            gap = (f.first - s["last"]) / fps
            if gap > max_gap_s:
                continue
            dist = float(np.linalg.norm(f.pos[0] - s["pos"]))
            if dist > v_max * gap + d0:
                continue
            cost = dist + 0.3 * gap
            if cost < best_cost:
                best, best_cost = si, cost
        if best is None:
            if len(slots) < max_persons:
                slots.append(dict(last=f.last, pos=f.pos[-1]))
                mapping[f.raw_id] = len(slots) - 1
            else:
                dropped.append((f.raw_id, f"au-delà de {max_persons} personnes"))
        else:
            slots[best]["last"], slots[best]["pos"] = f.last, f.pos[-1]
            mapping[f.raw_id] = best
    report = dict(n_raw=len(frags), n_kept=len(kept), n_persons=len(slots), dropped=dropped)
    return mapping, report
