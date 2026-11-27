# -*- coding: utf-8 -*-
"""
bag_info.py - Inspecte un .bag Orbbec avec le nouveau lecteur autonome (sans pyorbbecsdk).

Exemples :
    python bag_info.py ma_capture.bag
    python bag_info.py ma_capture.bag --preview apercu.jpg --at 1.5
"""
import argparse, os, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import numpy as np
import cv2
from orbbec_core import BagReader, Calibration


def main():
    ap = argparse.ArgumentParser(description="Diagnostic d'un fichier .bag Orbbec")
    ap.add_argument("bag")
    ap.add_argument("--preview", help="Enregistre un aperçu couleur + profondeur recalée (.jpg)")
    ap.add_argument("--at", type=float, default=None, help="Instant de l'aperçu en secondes (défaut : milieu)")
    ap.add_argument("--no-bench", action="store_true", help="Ne pas mesurer la vitesse de lecture")
    a = ap.parse_args()

    t0 = time.time()
    bag = BagReader(a.bag)
    info = bag.info
    print("=" * 70)
    print(info.summary())
    print(f"Caméra : {info.device_name} | n° série {info.serial} | firmware {info.firmware}")
    print(f"Index présent : {'oui' if info.indexed else 'NON (enregistrement interrompu ?)'}  | scan : {time.time()-t0:.2f} s")
    print("-" * 70)
    for k in ("color", "depth", "ir"):
        s = info.streams.get(k)
        if s:
            print(f"{k:6s} type={s.stream_type} {s.width}x{s.height} @{s.fps:.0f} fps  {s.encoding:7s} "
                  f"fx={s.fx:.1f} fy={s.fy:.1f} cx={s.cx:.1f} cy={s.cy:.1f}")
    print("Topics :", ", ".join(f"{t.split('/')[-1]}={n}" for t, n in sorted(info.topics.items())))
    if not info.has_calibration:
        print("ATTENTION : calibration (intrinsèques) introuvable dans ce fichier.")
    if "depth" not in info.streams:
        print("ATTENTION : pas de flux profondeur dans ce fichier.")
        return 1
    try:
        cal = Calibration.from_bag(bag)
    except ValueError as e:
        print(f"ERREUR calibration : {e}")
        return 2
    print(f"Décalage profondeur->couleur : t = {np.round(cal.t_dc * 1000, 1)} mm  | rotation orthonormalisée")
    print("-" * 70)

    if not a.no_bench:
        t0 = time.time()
        n = n_nocolor = 0
        dts, valid = [], []
        for fr in bag.iter_frames(ir=False):
            n += 1
            if fr.color_bgr is None:
                n_nocolor += 1
            else:
                dts.append(fr.color_dt_ms)
            valid.append(float((fr.depth_mm > 0).mean()))
        el = time.time() - t0
        print(f"Lecture complète : {n} trames en {el:.1f} s ({n/max(el,1e-6):.1f} trames/s)")
        if dts:
            print(f"Écart couleur-profondeur : {np.mean(dts):+.2f} ms (min {np.min(dts):+.2f}, max {np.max(dts):+.2f})")
        print(f"Trames sans couleur appariée : {n_nocolor}")
        print(f"Profondeur valide : moyenne {100*np.mean(valid):.1f} %  (min {100*np.min(valid):.1f} %)")

    if a.preview:
        at = a.at if a.at is not None else info.duration / 2
        fr = next(bag.iter_frames(start=at, step=1), None)
        if fr is None or fr.color_bgr is None:
            print("Aperçu impossible (pas de trame couleur à cet instant).")
        else:
            und = cal.undistort_color(fr.color_bgr)
            z = cal.register_depth_to_color(fr.depth_mm, scale=0.5)
            small = cv2.resize(und, (z.shape[1], z.shape[0]))
            zv = cv2.applyColorMap((np.clip(z, 0, 4) / 4 * 255).astype(np.uint8), cv2.COLORMAP_TURBO)
            zv[z == 0] = 0
            out = np.hstack([small, cv2.addWeighted(small, 0.5, zv, 0.5, 0)])
            cv2.imwrite(a.preview, out)
            print(f"Aperçu enregistré : {a.preview}  (t = {fr.t:.2f} s)")
    print("=" * 70)
    return 0


if __name__ == "__main__":
    sys.exit(main())
