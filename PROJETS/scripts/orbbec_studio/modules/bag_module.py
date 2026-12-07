"""Onglet 1 : choix du .bag actif ; le lecteur (orbbec_play_bag.py) s'ouvre dans une fenêtre séparée."""
import os
import time
import tkinter as tk

from ..bag_info import inspect_bag_metadata
from ..file_explorer import FileExplorer
from ..module import Module
from ..paths import DIR_CAPTURES_BAG, find_latest_file
from ..theme import BTN_BLUE, C_BG_SUBCARD, make_card
from ..widgets import FilePicker, require_file


class BagModule(Module):
    title = "1. Captures (.bag)"

    def build(self, parent):
        card = make_card(parent, "Fichier .bag", DIR_CAPTURES_BAG, fill=tk.BOTH, expand=True, padx=10, pady=(10, 6))
        self.var_info = tk.StringVar(value="Aucun fichier .bag sélectionné")
        self.picker = FilePicker(card, self.ctx, "bag", DIR_CAPTURES_BAG, "*.bag",
                                 filetypes=[("ROSBAG Orbbec", "*.bag"), ("Tous", "*.*")],
                                 on_change=self._update_info,
                                 lead_buttons=[("▶ Lire", self.play, BTN_BLUE)])
        self.picker.pack(fill=tk.X, pady=(2, 6))
        info = tk.Frame(card, bg=C_BG_SUBCARD, padx=10, pady=7)
        info.pack(fill=tk.X)
        tk.Label(info, textvariable=self.var_info, bg=C_BG_SUBCARD, fg="#38bdf8",
                 font=("Consolas", 9, "bold")).pack(anchor="w")

        self.explorer = FileExplorer(card, self.ctx, "bag", DIR_CAPTURES_BAG, "*.bag", height=12)
        self.explorer.pack(fill=tk.BOTH, expand=True, pady=(10, 0))

        self._update_info(self.ctx.get("bag"))

    def on_show(self):
        self.picker.refresh()
        self.explorer.refresh()
        self._update_info(self.ctx.get("bag"))

    def _update_info(self, path: str):
        self.var_info.set(inspect_bag_metadata(path)["summary"] if path else "Aucun fichier .bag sélectionné")

    def play(self):
        bag = self.ctx.get("bag")
        if not require_file(bag, "fichier .bag à lire"):
            return
        started = time.time()
        self.ctx.runner.spawn("orbbec_play_bag.py", [bag], on_exit=lambda rc: self._after_player(started))

    def _after_player(self, started: float):
        """Fermeture du lecteur : si un *_trim_*.bag a été exporté pendant la session, le sélectionner."""
        latest = find_latest_file(DIR_CAPTURES_BAG, "*_trim_*.bag")
        self.ctx.emit("refresh")
        if latest and os.path.getmtime(latest) >= started:
            self.ctx.set("bag", latest)
