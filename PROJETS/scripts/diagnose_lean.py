# -*- coding: utf-8 -*-
"""
diagnose_lean.py - Le tronc penche-t-il parce que la profondeur des hanches est ESTIMÉE (vêtements sombres, soleil) ?

    python diagnose_lean.py ..\\captures\\npx\\skeleton_3d_NOM_mediapipe_clean.npz

Compare l'inclinaison avant-arrière du tronc (bassin -> épaules) sur les trames où la profondeur des hanches a été
MESURÉE par le capteur et sur celles où elle a été ESTIMÉE. S'il y a un écart, il vient de l'estimation : il donne la
valeur à passer à --pitch (export_bvh.py, make_model.py, case « Redresser » de l'onglet 4).
Positif = haut du corps penché vers la caméra (vers l'avant si le danseur lui fait face).
"""
import os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "modeles3d"))
sys.path.insert(0, HERE)
import numpy as np
import rigmotion as rm

MIN_FRAMES = 15


def main() -> int:
    if len(sys.argv) < 2 or not os.path.isfile(sys.argv[1]):
        print(__doc__)
        return 1
    path = sys.argv[1]
    z = np.load(path, allow_pickle=False)
    J, t, fps, good, info = rm.prepare(path, 0, pitch=False, leg_pitch=False)
    pres, M = z["present"][:, 0], z["measured"][:, 0]
    lean = rm.lean_deg(J, "trunk")
    sh = M[:, 11] & M[:, 12]
    hip_meas = M[:, 23] & M[:, 24] & sh & pres
    hip_est = ~(M[:, 23] | M[:, 24]) & sh & pres
    print("=" * 72)
    print(f"{os.path.basename(path)} : {len(J)} trames, {int(pres.sum())} avec danseur")
    for nm, ids in (("épaules", [11, 12]), ("hanches", [23, 24]), ("genoux", [25, 26]), ("chevilles", [27, 28])):
        print(f"  profondeur mesurée : {nm:10s} {100 * M[pres][:, ids].mean():5.1f} % des trames")
    print(f"Trames hanches + épaules mesurées : {int(hip_meas.sum())} | hanches estimées (épaules mesurées) : {int(hip_est.sum())}")
    if hip_est.sum() < MIN_FRAMES:
        print("Hanches presque toujours mesurées : pas de biais à corriger.")
        return 0
    est = float(np.median(lean[hip_est]))
    print(f"Inclinaison du tronc, hanches ESTIMÉES : {est:+.1f}° (p10 {np.percentile(lean[hip_est], 10):+.1f}, p90 {np.percentile(lean[hip_est], 90):+.1f})")
    if hip_meas.sum() >= MIN_FRAMES:
        mea = float(np.median(lean[hip_meas]))
        print(f"Inclinaison du tronc, hanches MESURÉES : {mea:+.1f}° (p10 {np.percentile(lean[hip_meas], 10):+.1f}, p90 {np.percentile(lean[hip_meas], 90):+.1f})")
        print(f"Biais dû à l'estimation : {est - mea:+.1f}°")
        print(f"\n-> essayez : --pitch {est - mea:.0f}   (ou la case « Redresser » avec cette valeur)")
    else:
        print(f"Moins de {MIN_FRAMES} trames avec hanches mesurées : pas de référence fiable.")
        print(f"-> repli : --pitch auto (médiane du clip : {float(np.median(lean[good])):+.1f}°)")
    print("Jambes : profondeur quasi jamais mesurée, aucune référence -> pas de valeur proposée (voir le guide de tournage).")
    print("=" * 72)
    return 0


if __name__ == "__main__":
    sys.exit(main())
