# -*- coding: utf-8 -*-
"""
extract.py - Extraction de squelettes 3D depuis un .bag : tout le fichier (ou une plage), sans fenêtre,
avec progression et annulation. Sortie : skeleton_3d_<nom>.npz (format v2, voir npzv2.py).
"""
from __future__ import annotations

import time
from pathlib import Path

import cv2
import numpy as np

from .bag_reader import BagReader
from .calib import Calibration
from .floor import (estimate_floor_plane, estimate_ceiling_plane, plausible_floor, plausible_ceiling,
                    camera_height_from_feet, LEVEL_UP, DEFAULT_CAMERA_HEIGHT)
from .lift3d import lift_person
from .npzv2 import SkeletonSequence
from .tracks import build_fragments, consolidate

POSE_CONNECTIONS = [(0, 1), (1, 2), (2, 3), (3, 7), (0, 4), (4, 5), (5, 6), (6, 8), (9, 10), (11, 12),
                    (11, 13), (13, 15), (12, 14), (14, 16), (11, 23), (12, 24), (23, 24), (23, 25),
                    (25, 27), (27, 29), (29, 31), (27, 31), (24, 26), (26, 28), (28, 30), (30, 32), (28, 32)]
PALETTE = [(60, 76, 231), (113, 204, 46), (219, 152, 52), (15, 196, 241), (182, 89, 155)]
DEPTH_SCALE = 0.5            # résolution de la carte de profondeur recalée, relative à la couleur
from . import __version__ as PIPELINE_VERSION
FLOOR_FRAMES = 15            # nombre de trames utilisées pour estimer le sol


def extract_skeleton(bag_path, out_path=None, detector="mediapipe", start: float = 0.0, end=None, step: int = 1,
                     max_persons: int = 1, models_dir=None, yolo_model: str = "yolo11m.pt",
                     yolo_conf: float = 0.5, device: str = "auto", estimate_floor: bool = True,
                     preview=None, progress=None, cancel=None, detector_obj=None, camera_height=None,
                     detect_floor: bool = False, rigid_fit: bool = False) -> Path:
    """
    progress(i, n, message) est appelée régulièrement ; cancel.is_set() permet d'interrompre.
    detector_obj : détecteur déjà construit (tests) ; sinon créé selon `detector` ('mediapipe' | 'yolo').
    """
    bag = BagReader(bag_path)
    info = bag.info
    if "color" not in info.streams or "depth" not in info.streams:
        raise ValueError("Le .bag doit contenir les flux Color ET Depth.")
    cal = Calibration.from_bag(bag)
    if not cal.has_color:
        raise ValueError("Calibration couleur introuvable dans le .bag.")
    c = cal.color
    intr = (c.fx, c.fy, c.cx, c.cy)

    here = Path(__file__).resolve().parent.parent
    models_dir = Path(models_dir) if models_dir else here / "models"
    if detector_obj is None:
        if detector == "yolo":
            from .detect import YoloMediaPipe
            detector_obj = YoloMediaPipe(models_dir, yolo_model, yolo_conf, max_persons, device)
        else:
            from .detect import MediaPipeSingle
            detector_obj = MediaPipeSingle(models_dir)
            max_persons = 1
    det_name = getattr(detector_obj, "name", detector)
    if out_path is None:
        out_path = here.parent / "captures" / "npx" / f"skeleton_3d_{Path(bag_path).stem}_{det_name}{'_rigid' if rigid_fit else ''}.npz"
    out_path = Path(out_path)

    fps = info.streams["depth"].fps or 30.0
    t_end = min(end, info.duration) if end is not None else info.duration
    n_avail = min(info.streams['depth'].count, int((t_end - start) * fps + 1.5))
    n_total = max(1, -(-n_avail // max(1, step)))

    times: list[float] = []
    dets_per_frame: list[dict] = []        # {raw_id: (joints, conf, mode)}
    obs: list[dict] = []                   # {raw_id: (pos_bassin, conf_moyenne)} pour les identités
    floor_pts: list[np.ndarray] = []
    writer = None
    n_nocolor = n_nodepth_person = 0
    t_start = time.time()

    try:
        for i, fr in enumerate(bag.iter_frames(start=start, end=end, step=step, color=True, depth=True)):
            if cancel is not None and cancel.is_set():
                raise InterruptedError("Extraction annulée")
            if fr.color_bgr is None or fr.depth_mm is None:
                n_nocolor += 1
                continue
            und = cal.undistort_color(fr.color_bgr)
            zmap = cal.register_depth_to_color(fr.depth_mm, scale=DEPTH_SCALE)
            if estimate_floor and detect_floor and len(floor_pts) < FLOOR_FRAMES:
                pd, _ = cal.depth_to_points(fr.depth_mm)
                pc = cal.depth_to_color_frame(pd)
                floor_pts.append(pc[:: max(1, len(pc) // 20000)])

            detections = detector_obj.detect(und, fr.t)
            frame_res, frame_obs = {}, {}
            for d in detections:
                joints, conf, mode, meas = lift_person(d.lm_px, d.vis, d.world, zmap, DEPTH_SCALE, intr, rigid_fit=rigid_fit)
                if mode == 2:
                    continue
                frame_res[d.track_id] = (joints, conf, mode, d, meas)
                hip = 0.5 * (joints[23] + joints[24])
                frame_obs[d.track_id] = (hip, float(np.mean(conf[[11, 12, 23, 24]])))
                n_nodepth_person += mode == 1
            times.append(fr.t)
            dets_per_frame.append(frame_res)
            obs.append(frame_obs)

            if preview is not None:
                small = cv2.resize(und, (960, 540))
                s = 960.0 / und.shape[1]
                for tid, (_, conf, mode, d, _m) in frame_res.items():
                    col = PALETTE[(tid - 1) % len(PALETTE)]
                    for a, b in POSE_CONNECTIONS:
                        if d.vis[a] > 0.4 and d.vis[b] > 0.4:
                            cv2.line(small, tuple(np.round(d.lm_px[a] * s).astype(int)),
                                     tuple(np.round(d.lm_px[b] * s).astype(int)), col, 2, cv2.LINE_AA)
                    x, y = np.round(d.lm_px[0] * s).astype(int)
                    cv2.putText(small, f"#{tid}{' (taille)' if mode == 1 else ''}", (int(x), max(20, int(y) - 14)),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.6, col, 2, cv2.LINE_AA)
                if writer is None:
                    Path(preview).parent.mkdir(parents=True, exist_ok=True)
                    writer = cv2.VideoWriter(str(preview), cv2.VideoWriter_fourcc(*"mp4v"),
                                             max(1.0, fps / max(1, step)), (960, 540))
                writer.write(small)

            if progress is not None and (i % 5 == 0):
                el = time.time() - t_start
                eta = el / (i + 1) * max(0, n_total - i - 1)
                progress(min(i + 1, n_total), n_total, f"trame {i + 1}/{n_total} | {len(detections)} personne(s) | "
                                                       f"reste ~{eta:.0f} s")
    finally:
        if writer is not None:
            writer.release()
        if hasattr(detector_obj, "close"):
            detector_obj.close()

    if not times:
        raise RuntimeError("Aucune trame exploitable (couleur + profondeur) dans la plage demandée.")

    # --- identités consolidées ---------------------------------------------------
    frags = build_fragments(obs)
    dur = float(times[-1] - times[0]) if len(times) > 1 else 0.0
    min_track_s = min(0.5, max(0.15, 0.3 * dur))              # clips très courts : seuil de piste proportionnel
    mapping, rep = consolidate(frags, fps=fps / max(1, step), max_persons=max_persons, min_duration_s=min_track_s)
    P = max(1, rep["n_persons"])
    T = len(times)
    joints = np.full((T, P, 33, 3), np.nan, np.float32)
    conf = np.zeros((T, P, 33), np.float32)
    present = np.zeros((T, P), bool)
    dmode = np.full((T, P), 255, np.uint8)
    measured = np.zeros((T, P, 33), bool)
    mpw = np.full((T, P, 33, 3), np.nan, np.float32)
    for fi, res in enumerate(dets_per_frame):
        for rid, (j, cf, mode, dd, mz) in res.items():
            p = mapping.get(rid)
            if p is None or present[fi, p]:
                continue
            joints[fi, p], conf[fi, p], present[fi, p], dmode[fi, p], measured[fi, p] = j, cf, True, mode, mz
            mpw[fi, p] = dd.world

    # --- verticale et hauteur de caméra --------------------------------------------------------
    # Par défaut (v0.7) : caméra supposée DE NIVEAU (le guide de tournage l'exige) ; hauteur = valeur donnée, sinon
    # déduite des pieds du danseur (au sol une bonne partie du temps, précision ~3 cm), sinon 1,0 m.
    # Le plan RANSAC du sol/plafond (faux positifs : meubles) n'est utilisé qu'avec detect_floor=True.
    frac, ceil_h = 0.0, float("nan")
    up, up_method = LEVEL_UP.copy(), "assumed_level"
    if camera_height is not None:
        h, method = float(camera_height), "user_height"
    else:
        h = camera_height_from_feet(joints, conf, present, LEVEL_UP)[0]
        h, method = (h, "feet_auto") if h is not None else (DEFAULT_CAMERA_HEIGHT, "default")
    plane = np.array([*up, h])
    if detect_floor and estimate_floor and floor_pts and camera_height is None:
        cloud = np.concatenate(floor_pts)
        pl, frac = estimate_floor_plane(cloud)
        if plausible_floor(pl, frac):
            plane, method = pl, "depth_ransac"
            up, up_method = pl[:3] / np.linalg.norm(pl[:3]), "floor"
        pc_, fc_ = estimate_ceiling_plane(cloud)
        if plausible_ceiling(pc_, fc_):
            ceil_h = float(-pc_[3])
            if up_method == "assumed_level":
                up, up_method = pc_[:3] / np.linalg.norm(pc_[:3]), "ceiling"
                plane = np.array([*up, h])
    seq = SkeletonSequence(
        t=np.zeros(T), joints=joints, confidence=conf, present=present,
        depth_mode=dmode, measured=measured, mp_world=mpw, person_ids=np.arange(1, P + 1, dtype=np.int32), fps=fps / max(1, step),
        t_offset=0.0, intrinsics=np.array(intr), image_size=np.array([c.width, c.height]),
        floor_plane=plane, floor_method=method, up_vector=up, up_method=up_method, ceiling_height=ceil_h,
        source_bag=str(bag_path), detector=det_name,
        params=dict(start=start, end=end, step=step, max_persons=max_persons, yolo_model=yolo_model,
                    yolo_conf=yolo_conf, floor_inlier_fraction=round(float(frac), 4),
                    camera_height_given=camera_height, rigid_fit=bool(rigid_fit), camera_height_m=round(float(plane[3]), 3), pipeline_version=PIPELINE_VERSION, raw_tracks=rep["n_raw"], dropped_tracks=[list(map(str, d)) for d in rep["dropped"]],
                    frames_without_color=n_nocolor, frames_depth_by_size=int(n_nodepth_person)),
    )
    # t relatif à la 1re trame traitée ; t_offset = instant de cette trame dans le .bag
    seq.t = np.array(times, np.float64) - float(times[0])
    seq.t_offset = float(times[0])
    seq.save(out_path)
    if progress is not None:
        progress(n_total, n_total, f"terminé : {out_path.name}")
    return out_path
