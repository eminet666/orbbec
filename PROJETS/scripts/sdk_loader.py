# -*- coding: utf-8 -*-
"""
sdk_loader.py
-------------
Résolution du SDK Orbbec (pyd + DLL + extensions). À importer et appeler AVANT `import pyorbbecsdk`.
Reprend à l'identique la logique de l'ancien orbbec_play_bag.py.
"""

import os
import sys
from pathlib import Path


def sdk_candidates(script_file: str) -> list[Path]:
    script_dir = Path(script_file).resolve().parent
    projets = script_dir.parent
    root = projets.parent
    return [
        projets / "bin" / "extensions",
        projets / "bin",
        root / "bin" / "extensions",
        root / "bin",
        root / "pyorbbecsdk" / "bin" / "extensions",
        root / "pyorbbecsdk",
        Path.cwd() / "bin" / "extensions",
        Path.cwd() / "bin",
    ]


def setup_sdk_paths(script_file: str, verbose: bool = False) -> list[Path]:
    """Ajoute les dossiers du SDK à sys.path, PATH et aux dossiers de DLL. Retourne ceux qui existent."""
    added: list[Path] = []
    for cand in sdk_candidates(script_file):
        if not cand.is_dir():
            continue
        cand_str = str(cand)
        if cand_str not in sys.path:
            sys.path.insert(0, cand_str)
        os.environ["PATH"] = cand_str + os.pathsep + os.environ.get("PATH", "")
        if hasattr(os, "add_dll_directory"):
            try:
                os.add_dll_directory(cand_str)
            except OSError:
                pass
        added.append(cand)
        if verbose:
            pyds = [p.name for p in cand.glob("pyorbbecsdk*.pyd")]
            dlls = [p.name for p in cand.glob("OrbbecSDK*.dll")]
            print(f"  dossier SDK : {cand}  pyd={pyds}  dll={dlls}")

    script_dir = str(Path(script_file).resolve().parent)
    if script_dir not in sys.path:
        sys.path.insert(0, script_dir)
    return added
