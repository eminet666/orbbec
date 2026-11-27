# -*- coding: utf-8 -*-
"""
make_blend.py - Lance Blender en arrière-plan sur un squelette nettoyé (.npz) -> .blend animé (et .fbx/.glb en option).

    python make_blend.py ..\\captures\\npx\\skeleton_3d_NOM_mediapipe_clean.npz
    python make_blend.py fichier_clean.npz --fbx --glb --prefix "" --blender "C:\\...\\blender.exe"

Les options inconnues sont transmises à npz_to_blend.py (--person, --prefix, --name, --camera-height, --lift, --out).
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
cmd = [exe, "--background", "--python", os.path.join(here, "npz_to_blend.py"), "--", os.path.abspath(a.npz)] + rest
print(" ".join(cmd))
sys.exit(subprocess.call(cmd))
