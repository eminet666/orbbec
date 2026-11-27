"""Widgets réutilisables."""
import os
import tkinter as tk
from tkinter import filedialog, ttk

from .context import Context
from .paths import list_files
from .theme import BTN_GREY, C_BG_CARD, StudioButton


class FilePicker(tk.Frame):
    """Sélecteur de fichier lié à une clé du contexte.

    - liste le dossier (plus récent en tête), affiche les noms de fichiers ;
    - sélectionne automatiquement le plus récent si rien (ou fichier disparu) ;
    - plusieurs pickers de même clé restent synchronisés ;
    - Actualiser = relire le dossier ; Dernier = forcer le plus récent.
    """

    def __init__(self, parent, ctx: Context, key: str, folder: str, pattern: str,
                 filetypes=None, bg=C_BG_CARD, on_change=None):
        super().__init__(parent, bg=bg)
        self.ctx, self.key, self.folder, self.pattern = ctx, key, folder, pattern
        self.filetypes = filetypes or [("Fichiers", pattern), ("Tous", "*.*")]
        self.on_change = on_change
        self._map: dict[str, str] = {}          # nom affiché -> chemin complet
        self.var = tk.StringVar()

        self.combo = ttk.Combobox(self, textvariable=self.var, state="readonly", width=60)
        self.combo.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 8))
        self.combo.bind("<<ComboboxSelected>>", lambda _e: self._picked())
        StudioButton(self, "Parcourir...", self._browse).pack(side=tk.LEFT, padx=(0, 6))
        StudioButton(self, "↻ Actualiser", self.refresh).pack(side=tk.LEFT, padx=(0, 6))
        StudioButton(self, "Dernier", self.select_latest, color=BTN_GREY).pack(side=tk.LEFT)

        ctx.on(f"{key}_changed", self._external_change)
        ctx.on("refresh", self.refresh)
        self.refresh()

    @property
    def path(self) -> str:
        return self.ctx.get(self.key)

    def refresh(self):
        files = list_files(self.folder, self.pattern)
        extra = {n: p for n, p in self._map.items() if os.path.isfile(p) and p not in files}
        self._map = {os.path.basename(p): p for p in files}
        self._map.update(extra)
        self.combo["values"] = list(self._map.keys())
        cur = self.path
        if cur and os.path.isfile(cur):
            self._map.setdefault(os.path.basename(cur), cur)
            self.combo["values"] = list(self._map.keys())
            self.var.set(os.path.basename(cur))
        elif files:
            self.ctx.set(self.key, files[0])      # plus récent par défaut
            self.var.set(os.path.basename(files[0]))
        else:
            self.var.set("")
            self.ctx.set(self.key, "")

    def select_latest(self):
        files = list_files(self.folder, self.pattern)
        if files:
            self.refresh()
            self.ctx.set(self.key, files[0])

    def _picked(self):
        path = self._map.get(self.var.get(), "")
        self.ctx.set(self.key, path)

    def _browse(self):
        p = filedialog.askopenfilename(initialdir=self.folder, filetypes=self.filetypes)
        if p:
            p = os.path.normpath(p)
            self._map[os.path.basename(p)] = p
            self.combo["values"] = list(self._map.keys())
            self.ctx.set(self.key, p)

    def _external_change(self, path: str):
        if path and os.path.basename(path) not in self._map:
            self._map[os.path.basename(path)] = path
            self.combo["values"] = list(self._map.keys())
        self.var.set(os.path.basename(path) if path else "")
        if self.on_change:
            self.on_change(path)


def require_file(path: str, what: str) -> bool:
    """Avertit et renvoie False si le fichier requis est absent."""
    from tkinter import messagebox
    if path and os.path.isfile(path):
        return True
    messagebox.showwarning("Fichier requis", f"Veuillez sélectionner un fichier valide : {what}")
    return False
