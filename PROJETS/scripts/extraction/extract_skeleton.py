# -*- coding: utf-8 -*-
"""
extract_skeleton.py - Extrait les squelettes 3D d'un .bag (fichier entier ou plage), sans fenêtre.

Exemples :
    python extract_skeleton.py ..\\captures\\bag\\test.bag
    python extract_skeleton.py ..\\captures\\bag\\test.bag --detector yolo --max-persons 4 --preview
    python extract_skeleton.py ..\\captures\\bag\\test.bag --start 5 --end 12 --step 2
"""
# --- ajouté par reorganiser.py : la racine scripts\ (orbbec_core, sdk_loader...) doit être sur sys.path ---
import os as _os, sys as _sys
ROOT_DIR = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
if ROOT_DIR not in _sys.path:
    _sys.path.insert(0, ROOT_DIR)
# ---------------------------------------------------------------------------------------------
import argparse, os, sys, time
# (chemin de la racine ajouté plus haut)

import numpy as np
from orbbec_core.extract import extract_skeleton
from orbbec_core.npzv2 import SkeletonSequence


def main() -> int:
    ap = argparse.ArgumentParser(description="Extraction de squelettes 3D depuis un .bag (format .npz v2)")
    ap.add_argument("bag")
    ap.add_argument("-o", "--output", help="Fichier .npz de sortie (défaut : captures\\npx\\skeleton_3d_<nom>.npz)")
    ap.add_argument("--detector", choices=["mediapipe", "yolo"], default="mediapipe",
                    help="mediapipe = 1 personne ; yolo = YOLO + BoT-SORT + MediaPipe (1 à 4 personnes)")
    ap.add_argument("--max-persons", type=int, default=None, help="Nombre maximal de personnes (défaut : 1 ou 4 selon le détecteur)")
    ap.add_argument("--start", type=float, default=0.0, help="Début de la plage (s)")
    ap.add_argument("--end", type=float, default=None, help="Fin de la plage (s) ; défaut : fin du fichier")
    ap.add_argument("--step", type=int, default=1, help="Traiter 1 trame sur N (essais rapides)")
    ap.add_argument("--yolo-model", default="yolo11m.pt")
    ap.add_argument("--conf", type=float, default=0.5, help="Seuil de confiance YOLO")
    ap.add_argument("--device", default="auto", help="auto | cpu | 0 (GPU)")
    ap.add_argument("--no-floor", action="store_true", help="Ne pas estimer le plan du sol")
    ap.add_argument("--camera-height", type=float, default=None,
                    help="Hauteur de l'objectif au-dessus du sol (m) : prioritaire sur l'estimation par la profondeur, qui peut confondre sol et meuble")
    ap.add_argument("--detect-floor", action="store_true",
                    help="Estime le sol/plafond par RANSAC sur la profondeur (peu fiable : peut confondre sol et meuble). Défaut : caméra de niveau")
    ap.add_argument("--rigid-fit", action="store_true",
                    help="Profondeur prédite par ajustement d'une pose rigide (modèle 3D MediaPipe) sur les pixels 2D et la profondeur mesurée ; sortie *_rigid.npz (test)")
    ap.add_argument("--preview", nargs="?", const="auto", default=None,
                    help="Écrit une vidéo de contrôle avec le squelette superposé (.mp4)")
    a = ap.parse_args()

    if not os.path.isfile(a.bag):
        print(f"Erreur : fichier introuvable -> {a.bag}")
        return 1
    max_p = a.max_persons if a.max_persons else (4 if a.detector == "yolo" else 1)
    stem = os.path.splitext(os.path.basename(a.bag))[0]
    here = ROOT_DIR
    preview = None
    if a.preview:
        preview = (os.path.join(here, "..", "captures", "npx", f"{stem}_{a.detector}_preview.mp4")
                   if a.preview == "auto" else a.preview)

    t0 = time.time()
    last = [0.0]

    def progress(i, n, msg):
        if time.time() - last[0] > 0.5 or i >= n:
            last[0] = time.time()
            print(f"\r[{100*i/max(1,n):5.1f} %] {msg}".ljust(100), end="", flush=True)

    try:
        out = extract_skeleton(a.bag, a.output, detector=a.detector, start=a.start, end=a.end, step=a.step,
                               max_persons=max_p, yolo_model=a.yolo_model, yolo_conf=a.conf, device=a.device,
                               estimate_floor=not a.no_floor, preview=preview, progress=progress,
                               camera_height=a.camera_height, detect_floor=a.detect_floor, rigid_fit=a.rigid_fit)
    except KeyboardInterrupt:
        print("\nInterrompu.")
        return 130
    print()
    s = SkeletonSequence.load(out)
    el = time.time() - t0
    print("=" * 70)
    print(f"Fichier : {os.path.abspath(out)}")
    print(f"{s.n_frames} trames en {el:.1f} s ({s.n_frames/max(el,1e-6):.1f} trames/s) | durée {s.t[-1]:.2f} s | "
          f"{s.n_persons} personne(s) | détecteur : {s.detector}")
    for p in range(s.n_persons):
        pres = s.present[:, p]
        m = s.depth_mode[pres, p]
        print(f"  Personne {s.person_ids[p]} : présente {100*pres.mean():.0f} % du temps | "
              f"profondeur mesurée {100*np.mean(m == 0) if m.size else 0:.0f} % | estimée par la taille "
              f"{100*np.mean(m == 1) if m.size else 0:.0f} % | confiance moyenne "
              f"{s.confidence[pres, p].mean() if pres.any() else 0:.2f}")
    pr = s.params
    print(f"Pistes brutes du traqueur : {pr.get('raw_tracks')} -> identités retenues : {s.n_persons}")
    if pr.get("dropped_tracks"):
        print(f"  Écartées : {pr['dropped_tracks']}")
    if pr.get("frames_without_color"):
        print(f"  Trames sans couleur appariée (ignorées) : {pr['frames_without_color']}")
    if s.up_method == "ceiling":
        print(f"Verticale déduite du PLAFOND (à {s.ceiling_height:.2f} m de la caméra).")
    if s.has_floor():
        h, m = s.floor_plane[3], s.floor_method
        if m == "user_height":
            print(f"Hauteur de caméra fournie : {h:.2f} m (caméra supposée de niveau)")
        elif m == "feet_auto":
            print(f"Hauteur de caméra déduite des pieds : {h:.2f} m (±3 cm, caméra supposée de niveau). "
                  f"Donnez --camera-height H pour la fixer.")
        elif m == "default":
            print(f"ATTENTION : pieds inutilisables pour déduire la hauteur ; valeur par défaut {h:.2f} m. "
                  f"Donnez --camera-height H.")
        else:
            print(f"Plan détecté par la profondeur à {h:.2f} m sous la caméra - À VÉRIFIER (peut être un meuble).")
    if preview:
        print(f"Vidéo de contrôle : {os.path.abspath(preview)}")
    print("=" * 70)
    return 0


if __name__ == "__main__":
    sys.exit(main())
