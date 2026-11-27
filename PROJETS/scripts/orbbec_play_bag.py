#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
orbbec_play_bag.py
------------------
Lecteur de fichiers .bag Orbbec Femto Bolt (Color + Depth + IR synchronisés), sans pyorbbecsdk.

Usage (venv actif, depuis PROJETS/scripts) :
    python orbbec_play_bag.py ..\\captures\\bag\\test.bag [--loop] [--paused]

Raccourcis : [Espace] lecture/pause | [←/→] -1/+1 trame | [Maj+←/→] -10/+10 | [Home] début | [l] boucle
             [ [ ] repère IN | [ ] ] repère OUT | [e] exporter | [q] quitter
"""

import argparse
import sys
import tkinter as tk
from tkinter import filedialog

from orbbec_player.bag_player import BagPlayer
from orbbec_player.export_panel import ExportPanel
from orbbec_player.player_widget import PlayerWidget


def main():
    parser = argparse.ArgumentParser(description="Lecteur de fichiers Orbbec .bag")
    parser.add_argument("bag_file", nargs="?", default=None, help="Chemin du fichier .bag")
    parser.add_argument("--bag", dest="bag_opt", default=None, help="Chemin du fichier .bag")
    parser.add_argument("--loop", action="store_true", help="Lecture en boucle")
    parser.add_argument("--paused", action="store_true", help="Ouvrir en pause")
    args = parser.parse_args()

    root = tk.Tk()
    root.withdraw()
    bag = args.bag_opt or args.bag_file or filedialog.askopenfilename(
        title="Choisir un fichier .bag", filetypes=[("Orbbec bag", "*.bag")])
    if not bag:
        return

    print(f"Ouverture : {bag}")
    reader = BagPlayer(bag, loop=args.loop, autoplay=not args.paused)
    if not reader.wait_ready():
        print(f"Erreur d'ouverture : {reader.error or 'délai dépassé'}")
        sys.exit(1)

    root.title(f"Orbbec Studio — Lecteur .bag ({reader.bag_path.name})")
    root.geometry("1500x760")
    player = PlayerWidget(root, reader)
    panel = ExportPanel(root, player)
    panel.pack(side="bottom", fill="x", padx=6, pady=(0, 6))
    player.pack(fill="both", expand=True)
    player.bind_keys(root)
    panel.bind_keys(root)
    for key in ("<q>", "<Escape>"):
        root.bind(key, lambda e: on_close())

    def on_close():
        panel.shutdown()
        reader.close()
        root.destroy()

    root.protocol("WM_DELETE_WINDOW", on_close)
    root.deiconify()
    root.mainloop()


if __name__ == "__main__":
    main()
