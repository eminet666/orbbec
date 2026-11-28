# -*- coding: utf-8 -*-
"""Lanceur : exécute extraction\extract_skeleton.py. Même ligne de commande qu'avant ; le travail est dans le sous-dossier."""
import os, runpy, sys

_real = os.path.join(os.path.dirname(os.path.abspath(__file__)), "extraction", "extract_skeleton.py")
sys.argv[0] = _real
runpy.run_path(_real, run_name="__main__")
