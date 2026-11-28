# -*- coding: utf-8 -*-
"""
make_model.py - Lance Blender en arrière-plan : transfère un squelette nettoyé (.npz) sur un modèle Mixamo (.fbx/.blend) -> .blend animé.

    python make_model.py ..\\captures\\npx\\skeleton_3d_NOM_mediapipe_clean.npz
    python make_model.py fichier_clean.npz --fbx --glb --blender "C:\\...\\blender.exe"

Les options inconnues sont transmises à npz_to_model.py (--model, --person, --lift, --no-scale, --out, --fbx, --glb).
"""
import argparse, glob, os, subprocess, sys

here = os.path.dirname(os.path.abspath(__file__))
ap = argparse.ArgumentParser()
ap.add_argument("npz")
ap.add_argument("--blender", default=None)
a, rest = ap.parse_known_args()
exe = a.blender or next(iter(sorted(glob.glob(r"C:\Program Files\Blender Foundation\Blender*\blender.exe"), reverse=True)), None)
if not exe or not os.path.isfile(exe):
    sys.exit("Blender introuvable : utilisez --blender CHEMIN\\blender.exe")
cmd = [exe, "--background", "--python", os.path.join(here, "npz_to_model.py"), "--", os.path.abspath(a.npz)] + rest
print(" ".join(cmd))
sys.exit(subprocess.call(cmd))
