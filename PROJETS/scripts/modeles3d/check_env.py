#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
check_env.py - Vérifie l'environnement Orbbec Studio (Python 3.12 / Windows).
Lancer dans le venv activé :   python check_env.py
Copier-coller toute la sortie dans la conversation en cas de problème.
"""
# --- ajouté par reorganiser.py : la racine scripts\ (orbbec_core, sdk_loader...) doit être sur sys.path ---
import os as _os, sys as _sys
ROOT_DIR = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
if ROOT_DIR not in _sys.path:
    _sys.path.insert(0, ROOT_DIR)
# ---------------------------------------------------------------------------------------------
import sys, os, glob, platform, importlib
from importlib import metadata

OK, WARN, FAIL = "[ OK ]", "[WARN]", "[FAIL]"
n_fail = n_warn = 0


def report(level, msg, hint=""):
    global n_fail, n_warn
    if level == FAIL:
        n_fail += 1
    elif level == WARN:
        n_warn += 1
    print(f"{level} {msg}")
    if hint:
        print(f"       -> {hint}")


def dist_version(name):
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return None


print("=" * 64)
print("Orbbec Studio - diagnostic de l'environnement")
print("=" * 64)
print(f"Python   : {sys.version.split()[0]}  ({platform.machine()})")
print(f"Système  : {platform.platform()}")
print(f"Exécutable : {sys.executable}")
print("-" * 64)

# --- Python / venv ---------------------------------------------------------
if sys.version_info[:2] == (3, 12):
    report(OK, "Python 3.12")
else:
    report(WARN, f"Python {sys.version_info[0]}.{sys.version_info[1]} (3.12 attendu)")
in_venv = sys.prefix != getattr(sys, "base_prefix", sys.prefix)
report(OK if in_venv else WARN, "Environnement virtuel actif" if in_venv else "Pas d'environnement virtuel actif",
       "" if in_venv else r"Activez : .\.venv312\Scripts\Activate.ps1")

# --- numpy / scipy / lz4 ---------------------------------------------------
for mod in ("numpy", "scipy"):
    try:
        m = importlib.import_module(mod)
        report(OK, f"{mod} {m.__version__}")
    except Exception as e:
        report(FAIL, f"{mod} : {e}", f"pip install {mod}")

try:
    import lz4.frame
    blob = lz4.frame.compress(b"orbbec" * 1000)
    assert lz4.frame.decompress(blob) == b"orbbec" * 1000
    report(OK, f"lz4 {dist_version('lz4')} (compression/décompression de test réussie)")
except Exception as e:
    report(FAIL, f"lz4 : {e}", "pip install lz4  (nécessaire pour lire les .bag compressés)")

# --- OpenCV (doublons) -----------------------------------------------------
cv_dists = [d for d in ("opencv-python", "opencv-contrib-python", "opencv-python-headless",
                        "opencv-contrib-python-headless") if dist_version(d)]
try:
    import cv2
    report(OK, f"OpenCV {cv2.__version__}  (paquets pip : {', '.join(cv_dists) or '?'})")
    import numpy as np
    img = cv2.imdecode(cv2.imencode(".jpg", np.zeros((16, 16, 3), np.uint8))[1], cv2.IMREAD_COLOR)
    assert img is not None
except Exception as e:
    report(FAIL, f"OpenCV : {e}", "pip install opencv-python")
if len(cv_dists) > 1:
    report(FAIL, f"Plusieurs paquets OpenCV installés : {cv_dists}",
           "pip uninstall -y " + " ".join(cv_dists) + "  puis  pip install opencv-python")

# --- Tkinter ---------------------------------------------------------------
try:
    import tkinter
    report(OK, f"Tkinter (Tcl/Tk {tkinter.TkVersion})")
except Exception as e:
    report(FAIL, f"Tkinter : {e}", "Réinstaller Python 3.12 en cochant 'tcl/tk and IDLE'")

# --- PyTorch / GPU ---------------------------------------------------------
try:
    import torch
    ver = torch.__version__
    if "+cpu" in ver or not torch.cuda.is_available():
        report(WARN, f"PyTorch {ver} : GPU NON utilisable (CPU seulement)",
               "Installez torch avec CUDA (voir instructions : index cu128 ou commande pytorch.org)")
    else:
        name = torch.cuda.get_device_name(0)
        cap = torch.cuda.get_device_capability(0)
        arch = f"sm_{cap[0]}{cap[1]}"
        archs = torch.cuda.get_arch_list()
        report(OK, f"PyTorch {ver} | CUDA {torch.version.cuda} | GPU : {name} ({arch}) | VRAM "
                   f"{torch.cuda.get_device_properties(0).total_memory / 1024**3:.1f} Go")
        if arch not in archs and not any(a.startswith("compute_") for a in archs):
            report(FAIL, f"Cette build de PyTorch ne contient pas les noyaux {arch}",
                   "RTX 50xx : il faut une build CUDA 12.8 ou plus récente")
        try:
            x = torch.randn(512, 512, device="cuda")
            y = (x @ x).sum().item()
            report(OK, "Calcul de test sur le GPU réussi")
        except Exception as e:
            report(FAIL, f"Calcul GPU impossible : {e}", "Mettre à jour le pilote NVIDIA / la build PyTorch")
except Exception as e:
    report(FAIL, f"PyTorch : {e}", "Voir instructions d'installation")

# --- MediaPipe / Ultralytics ----------------------------------------------
try:
    import mediapipe as mp
    from mediapipe.tasks.python import vision  # noqa: F401
    report(OK, f"MediaPipe {mp.__version__} (module Tasks/vision disponible)")
except Exception as e:
    report(FAIL, f"MediaPipe : {e}", "pip install mediapipe")

try:
    import ultralytics
    report(OK, f"Ultralytics {ultralytics.__version__}")
except Exception as e:
    report(FAIL, f"Ultralytics : {e}", "pip install ultralytics")

try:
    import lap  # noqa: F401
    report(OK, f"lap {dist_version('lap')} (suivi BoT-SORT)")
except Exception as e:
    report(WARN, f"lap : {e}", "pip install lap")

# --- Optionnels ------------------------------------------------------------
try:
    import open3d
    report(OK, f"Open3D {open3d.__version__} (optionnel, phase 2)")
except Exception:
    report(OK, "Open3D non installé (optionnel, phase 2)")

here = ROOT_DIR
sdk_dir = os.path.abspath(os.path.join(here, "..", "..", "pyorbbecsdk"))
if os.path.isdir(sdk_dir):
    sys.path.insert(0, sdk_dir)
    os.environ["PATH"] = sdk_dir + os.pathsep + os.environ.get("PATH", "")
    if hasattr(os, "add_dll_directory"):
        os.add_dll_directory(sdk_dir)
try:
    import pyorbbecsdk  # noqa: F401
    report(OK, "pyorbbecsdk importable (utile seulement pour les anciens scripts)")
except Exception as e:
    report(OK, f"pyorbbecsdk non chargé ({type(e).__name__}) - non requis pour la nouvelle chaîne hors-ligne")

# --- Blender ---------------------------------------------------------------
found = sorted(glob.glob(r"C:\Program Files\Blender Foundation\Blender*\blender.exe"), reverse=True)
if found:
    report(OK, f"Blender : {found[0]}")
else:
    report(WARN, "Blender introuvable dans C:\\Program Files\\Blender Foundation\\",
           "Utilisez 'Parcourir' dans l'onglet 4 ou installez Blender 5.0")

# --- Dossiers du projet -----------------------------------------------------
projets = os.path.abspath(os.path.join(here, ".."))
for sub in ("captures/bag", "captures/npx", "captures/txt", "exports/blend", "exports/fbx", "exports/glb", "exports/obj"):
    if not os.path.isdir(os.path.join(projets, *sub.split("/"))):
        report(WARN, f"Dossier manquant : {sub}", "Il sera créé au lancement de l'interface")

print("-" * 64)
print(f"Résultat : {n_fail} erreur(s), {n_warn} avertissement(s)")
sys.exit(1 if n_fail else 0)
