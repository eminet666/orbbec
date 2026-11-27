"""Contrat commun d'un module (un onglet)."""
import tkinter as tk

from .context import Context
from .theme import C_BG_MAIN


class Module:
    title = "Module"

    def __init__(self, ctx: Context, parent):
        self.ctx = ctx
        self.frame = tk.Frame(parent, bg=C_BG_MAIN)
        self.build(self.frame)

    def build(self, parent):
        """Construire l'interface dans parent."""
        raise NotImplementedError

    def on_show(self):
        """Onglet affiché : lier les raccourcis, relire les dossiers."""

    def on_hide(self):
        """Onglet masqué : délier les raccourcis, mettre en pause."""

    def close(self):
        """Fermeture de l'application : arrêter threads, libérer fichiers."""
