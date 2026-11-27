"""Onglet 1 : lecteur synchronisé + export IN/OUT (orbbec_player + orbbec_export)."""
import os
import tkinter as tk
from tkinter import messagebox

from ..module import Module
from ..paths import DIR_CAPTURES_BAG
from ..theme import C_BG_MAIN, C_BG_SUBCARD, make_card
from ..widgets import FilePicker

# Imports tardifs dans _open_player : l'interface démarre même si le lecteur est cassé.


class BagModule(Module):
    title = "1. Captures (.bag)"

    def build(self, parent):
        card = make_card(parent, "Fichier .bag actif (partagé avec 2. Data)", "captures\\bag\\")
        self.picker = FilePicker(card, self.ctx, "bag", DIR_CAPTURES_BAG, "*.bag",
                                 filetypes=[("ROSBAG Orbbec", "*.bag"), ("Tous", "*.*")])
        self.picker.pack(fill=tk.X, pady=(2, 6))
        info = tk.Frame(card, bg=C_BG_SUBCARD, padx=10, pady=7)
        info.pack(fill=tk.X)
        self.var_info = tk.StringVar(value="Aucun fichier .bag sélectionné")
        tk.Label(info, textvariable=self.var_info, bg=C_BG_SUBCARD, fg="#38bdf8",
                 font=("Consolas", 9, "bold")).pack(anchor="w")

        self.body = tk.Frame(parent, bg=C_BG_MAIN)
        self.body.pack(fill=tk.BOTH, expand=True, padx=10, pady=(0, 6))
        self.player = None
        self.pw = None
        self._loaded = ""
        self.ctx.on("bag_changed", self._on_bag_changed)

    # ---- cycle de vie -------------------------------------------------------
    def on_show(self):
        self.picker.refresh()                    # retrouve les nouveaux .bag (export, capture Viewer)
        if self.ctx.get("bag") != self._loaded:
            self._open_player(self.ctx.get("bag"))
        if self.pw is not None:
            self.pw.bind_keys(self.ctx.root)

    def on_hide(self):
        self._pause()
        if self.pw is not None and hasattr(self.pw, "unbind_keys"):
            self.pw.unbind_keys(self.ctx.root)

    def close(self):
        self._close_player()

    def _on_bag_changed(self, path: str):
        if self.frame.winfo_ismapped():          # sinon chargement différé à on_show
            self._open_player(path)

    # ---- lecteur ------------------------------------------------------------
    def _pause(self):
        if self.player is not None and hasattr(self.player, "pause"):
            self.player.pause()

    def _close_player(self):
        self._pause()
        for w in self.body.winfo_children():
            w.destroy()
        if self.player is not None and hasattr(self.player, "close"):
            self.player.close()
        self.player = self.pw = None

    def _open_player(self, path: str):
        self._close_player()
        self._loaded = path
        if not path or not os.path.isfile(path):
            self.var_info.set("Aucun fichier .bag sélectionné")
            return
        try:
            # ADAPTATEUR : seul endroit qui connaît les signatures du lecteur.
            from orbbec_player.bag_player import BagPlayer
            from orbbec_player.player_widget import PlayerWidget
            from orbbec_player.export_panel import ExportPanel
            self.player = BagPlayer(path)
            self.pw = PlayerWidget(self.body, self.player)
            self.pw.pack(fill=tk.BOTH, expand=True)
            ExportPanel(self.body, self.pw).pack(fill=tk.X, pady=(6, 0))
            self.pw.bind_keys(self.ctx.root)
            self.var_info.set(self._summary(path))
        except Exception as exc:
            self._close_player()
            self.var_info.set(f"{os.path.basename(path)} — lecteur indisponible")
            messagebox.showerror("Lecteur .bag", f"Impossible d'ouvrir le lecteur :\n{exc}")

    def _summary(self, path: str) -> str:
        parts = [os.path.basename(path), f"{os.path.getsize(path) / 1e6:.1f} Mo"]
        dur = getattr(self.player, "duration_ms", 0)
        if dur:
            parts.append(f"Durée : {dur / 1000:.1f} s")
        kinds = getattr(self.player, "kinds", None)
        if kinds:
            parts.append("Flux : " + ", ".join(str(k) for k in kinds))
        return "  |  ".join(parts)
