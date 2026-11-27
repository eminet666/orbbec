"""Onglet 0 : explorateur des dossiers du projet + guides Markdown/PDF."""
import glob
import os
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

from ..markdown_viewer import MarkdownViewerWindow
from ..module import Module
from ..paths import (ALL_PROJECT_DIRS, DIR_ARCHIVES, DIR_EXPORTS_BLEND, DIR_EXPORTS_FBX, DIR_EXPORTS_GLB,
                     DIR_EXPORTS_OBJ, PROJETS_DIR, open_path_in_os)
from ..theme import BTN_GREEN, C_BG_CARD, C_BG_MAIN, C_BG_SUBCARD, StudioButton, make_card

EXPORTS = [(DIR_EXPORTS_BLEND, "*.blend"), (DIR_EXPORTS_FBX, "*.fbx"),
           (DIR_EXPORTS_GLB, "*.glb"), (DIR_EXPORTS_OBJ, "*.obj")]


class GuidesModule(Module):
    title = "0. Guides & Dossiers"

    def build(self, parent):
        box = tk.Frame(parent, bg=C_BG_MAIN, padx=8, pady=8)
        box.pack(fill=tk.BOTH, expand=True)

        left = make_card(box, "Explorateur — PROJETS\\", "Dossiers & résultats", side=tk.LEFT,
                         fill=tk.BOTH, expand=True, padx=(0, 6), pady=0)
        tf = tk.Frame(left, bg=C_BG_SUBCARD)
        tf.pack(fill=tk.BOTH, expand=True, pady=(2, 8))
        self.tree_dirs = ttk.Treeview(tf, columns=("count", "desc"), show="tree headings", height=11)
        self.tree_dirs.heading("#0", text="Dossier", anchor="w")
        self.tree_dirs.heading("count", text="Fichiers", anchor="center")
        self.tree_dirs.heading("desc", text="Contenu", anchor="w")
        self.tree_dirs.column("#0", width=155, stretch=False)
        self.tree_dirs.column("count", width=68, anchor="center", stretch=False)
        self.tree_dirs.column("desc", width=250, stretch=True)
        self.tree_dirs.pack(fill=tk.BOTH, expand=True)
        self.tree_dirs.bind("<Double-1>", lambda _e: self._open_dir())
        row = tk.Frame(left, bg=C_BG_CARD)
        row.pack(fill=tk.X)
        StudioButton(row, "↻ Actualiser", self.refresh).pack(side=tk.LEFT, padx=(0, 6))
        StudioButton(row, "Ouvrir dernier export 3D", self._open_latest_export,
                     color=BTN_GREEN).pack(side=tk.LEFT)

        right = make_card(box, "Guides & Tutoriels (.md / .pdf)", "PROJETS\\archives\\", side=tk.LEFT,
                          fill=tk.BOTH, expand=True, padx=(6, 0), pady=0)
        gf = tk.Frame(right, bg=C_BG_SUBCARD)
        gf.pack(fill=tk.BOTH, expand=True, pady=(2, 8))
        self.tree_guides = ttk.Treeview(gf, columns=("type", "size"), show="tree headings", height=11)
        self.tree_guides.heading("#0", text="Document", anchor="w")
        self.tree_guides.heading("type", text="Format", anchor="center")
        self.tree_guides.heading("size", text="Taille", anchor="e")
        self.tree_guides.column("#0", width=270, stretch=True)
        self.tree_guides.column("type", width=75, anchor="center", stretch=False)
        self.tree_guides.column("size", width=80, anchor="e", stretch=False)
        self.tree_guides.pack(fill=tk.BOTH, expand=True)
        self.tree_guides.bind("<Double-1>", lambda _e: self._open_guide())
        row = tk.Frame(right, bg=C_BG_CARD)
        row.pack(fill=tk.X)
        StudioButton(row, "📖 Ouvrir dans une fenêtre séparée", self._open_guide).pack(side=tk.LEFT, padx=(0, 6))
        StudioButton(row, "📂 Ouvrir archives\\", lambda: open_path_in_os(DIR_ARCHIVES)).pack(side=tk.LEFT)

        self.ctx.on("refresh", self.refresh)
        self.refresh()

    def on_show(self):
        self.refresh()

    def refresh(self):
        self.tree_dirs.delete(*self.tree_dirs.get_children())
        for rel, full, desc in ALL_PROJECT_DIRS:
            n = sum(1 for e in os.scandir(full) if e.is_file()) if os.path.isdir(full) else 0
            self.tree_dirs.insert("", tk.END, iid=full, text=f"📁 {rel}", values=(f"{n} fich.", desc))

        self.tree_guides.delete(*self.tree_guides.get_children())
        found, seen = [], set()
        for d in (DIR_ARCHIVES, PROJETS_DIR):
            for ext in ("*.md", "*.pdf"):
                found += glob.glob(os.path.join(d, ext))
        for g in sorted(found, key=lambda p: os.path.basename(p).lower()):
            norm = os.path.normcase(os.path.abspath(g))
            if norm in seen:
                continue
            seen.add(norm)
            ext = Path(g).suffix.upper().lstrip(".")
            kb = max(1, os.path.getsize(g) // 1024)
            self.tree_guides.insert("", tk.END, iid=g, text=f"{'📘' if ext == 'MD' else '📕'} {os.path.basename(g)}",
                                    values=(ext, f"{kb} Ko"))

    def _open_dir(self):
        sel = self.tree_dirs.selection()
        open_path_in_os(sel[0] if sel else PROJETS_DIR)

    def _open_guide(self):
        sel = self.tree_guides.selection()
        if not sel:
            messagebox.showinfo("Guides", "Sélectionnez un fichier .md ou .pdf dans la liste de droite.")
            return
        if sel[0].lower().endswith(".md"):
            MarkdownViewerWindow(self.ctx.root, sel[0])
        else:
            open_path_in_os(sel[0])

    def _open_latest_export(self):
        files = [f for d, pat in EXPORTS for f in glob.glob(os.path.join(d, pat))]
        if not files:
            messagebox.showinfo("Exports", "Aucun export 3D trouvé dans exports\\.")
            return
        open_path_in_os(max(files, key=os.path.getmtime))
