#!/usr/bin/env python3
"""Lanceur Orbbec Studio.  Usage : python orbbec_studio.py [fichier.bag]"""
import os
import sys

from orbbec_studio.app import StudioApp
from orbbec_studio.paths import DIR_CAPTURES_BAG, PROJETS_DIR, list_files
from orbbec_studio.modules.registry import MODULES, START_TAB


def main():
    app = StudioApp()
    for module in MODULES:
        app.add(module)
    if len(sys.argv) > 1 and os.path.isfile(sys.argv[1]):
        app.ctx.set("bag", os.path.abspath(sys.argv[1]))
    app.log(f"[PROJET] {PROJETS_DIR}\n[PROJET] .bag : {DIR_CAPTURES_BAG} ({len(list_files(DIR_CAPTURES_BAG, '*.bag'))} fichiers)\n", "cmd")
    app.select(MODULES.index(START_TAB) if START_TAB in MODULES else 0)
    app.mainloop()


if __name__ == "__main__":
    main()
