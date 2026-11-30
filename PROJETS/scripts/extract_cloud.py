# -*- coding: utf-8 -*-
r"""Lanceur : exécute extraction\cloud_extractor.py. Même ligne de commande ; le travail est dans le sous-dossier."""
import os, runpy, sys

_real = os.path.join(os.path.dirname(os.path.abspath(__file__)), "extraction", "cloud_extractor.py")
sys.argv[0] = _real
runpy.run_path(_real, run_name="__main__")
