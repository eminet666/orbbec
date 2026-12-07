"""Explorateur de fichiers avec sous-dossiers (navigation limitée au dossier racine).
Liste triable (nom / taille / date), sélection multiple.
Double-clic ou Entrée = ouvrir un dossier ; Retour arrière = dossier parent ; Suppr = supprimer ;
F2 = renommer ; Ctrl+A = tout sélectionner. Lié à une clé du contexte (comme FilePicker) :
sélectionner UN fichier l'active ; les dossiers ne changent jamais le contexte."""
import os
import tkinter as tk
from datetime import datetime
from tkinter import messagebox, simpledialog, ttk

from .context import Context
from .paths import list_files
from .theme import C_BG_CARD, C_BG_SUBCARD, C_TEXT_DIM, C_TEXT_MUTED, StudioButton

try:                                    # corbeille Windows si `pip install send2trash`, sinon suppression définitive
    from send2trash import send2trash
except ImportError:
    send2trash = None

_BAD_CHARS = set('<>:"/\\|?*')
_UP = "<up>"                            # ligne « dossier parent »
_COLS = {"name": ("Nom", 330, "w"), "size": ("Taille", 80, "e"), "date": ("Modifié", 130, "center")}


def _size(n: float) -> str:
    for unit in ("o", "Ko", "Mo", "Go"):
        if n < 1024 or unit == "Go":
            return f"{n:.0f} {unit}" if unit in ("o", "Ko") else f"{n:.1f} {unit}"
        n /= 1024


def _date(ts: float) -> str:
    return datetime.fromtimestamp(ts).strftime("%d/%m/%Y %H:%M")


class FileExplorer(tk.Frame):
    def __init__(self, parent, ctx: Context, key: str, folder: str, pattern: str, bg=C_BG_CARD, height=10):
        super().__init__(parent, bg=bg)
        self.ctx, self.key, self.pattern = ctx, key, pattern
        self.root = os.path.normpath(os.path.abspath(folder))
        self.cwd = self.root                                 # dossier affiché
        self.sort_col, self.sort_rev = "date", True
        self._busy = False                                   # évite la boucle sélection <-> contexte

        self.lbl_path = tk.Label(self, bg=bg, fg=C_TEXT_DIM, anchor="w", font=("Consolas", 9))
        self.lbl_path.pack(fill=tk.X, pady=(0, 4))
        wrap = tk.Frame(self, bg=C_BG_SUBCARD)
        wrap.pack(fill=tk.BOTH, expand=True)
        self.tree = ttk.Treeview(wrap, columns=tuple(_COLS), show="headings", height=height, selectmode="extended")
        for c, (label, width, anchor) in _COLS.items():
            self.tree.heading(c, text=label, command=lambda c=c: self._sort(c))
            self.tree.column(c, width=width, anchor=anchor, stretch=(c == "name"))
        sb = ttk.Scrollbar(wrap, command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.tree.bind("<<TreeviewSelect>>", lambda _e: self._on_select())
        self.tree.bind("<Double-1>", self._on_double)
        self.tree.bind("<Return>", lambda _e: self._open())
        self.tree.bind("<BackSpace>", lambda _e: self.up())
        self.tree.bind("<Delete>", lambda _e: self.delete_selected())
        self.tree.bind("<F2>", lambda _e: self.rename_selected())
        self.tree.bind("<Control-a>", lambda _e: self.select_all() or "break")

        bar = tk.Frame(self, bg=bg)
        bar.pack(fill=tk.X, pady=(6, 0))
        StudioButton(bar, "Tout sélectionner", self.select_all).pack(side=tk.LEFT, padx=(0, 6))
        StudioButton(bar, "↻ Actualiser", self.refresh).pack(side=tk.LEFT, padx=(0, 6))
        StudioButton(bar, "📁+ Nouveau dossier", self.new_folder).pack(side=tk.LEFT, padx=(0, 10))
        self.lbl = tk.Label(bar, bg=bg, fg=C_TEXT_MUTED, font=("Segoe UI", 8))
        self.lbl.pack(side=tk.LEFT)
        StudioButton(bar, "🗑 Supprimer", self.delete_selected).pack(side=tk.RIGHT)
        tk.Label(bar, text="F2 renommer · Suppr supprimer · ⌫ dossier parent", bg=bg, fg=C_TEXT_MUTED,
                 font=("Segoe UI", 8)).pack(side=tk.RIGHT, padx=10)

        ctx.on(f"{key}_changed", self._external)
        ctx.on("refresh", self.refresh)
        self.refresh()

    # ---- utilitaires --------------------------------------------------------
    def _inside(self, path: str) -> bool:
        p, r = os.path.normcase(os.path.abspath(path)), os.path.normcase(self.root)
        return p == r or p.startswith(r + os.sep)

    @staticmethod
    def _real(items):
        return [p for p in items if p != _UP]

    # ---- liste --------------------------------------------------------------
    def refresh(self):
        if not os.path.isdir(self.cwd):
            self.cwd = self.root
        keep = list(self.tree.selection())
        self.tree.delete(*self.tree.get_children())
        if self.cwd != self.root:
            self.tree.insert("", tk.END, iid=_UP, values=("📁 ..  (dossier parent)", "", ""))
        try:
            dirs = sorted((e.path for e in os.scandir(self.cwd) if e.is_dir() and not e.name.startswith(".")),
                          key=lambda p: os.path.basename(p).lower())
        except OSError:
            dirs = []
        for d in dirs:
            self.tree.insert("", tk.END, iid=d, values=("📁 " + os.path.basename(d), "", _date(os.path.getmtime(d))))
        rows = []
        for p in list_files(self.cwd, self.pattern):
            st = os.stat(p)
            rows.append((p, os.path.basename(p), st.st_size, st.st_mtime))
        col = {"name": 1, "size": 2, "date": 3}[self.sort_col]
        rows.sort(key=(lambda r: r[1].lower()) if col == 1 else (lambda r: r[col]), reverse=self.sort_rev)
        for p, name, size, mt in rows:
            self.tree.insert("", tk.END, iid=p, values=(name, _size(size), _date(mt)))
        cur = self.ctx.get(self.key)
        self._select([p for p in keep if self.tree.exists(p)] or ([cur] if cur and self.tree.exists(cur) else []))
        rel = os.path.relpath(self.cwd, self.root)
        self.lbl_path.configure(text="📂 " + os.path.basename(self.root) + ("" if rel == "." else "\\" + rel))
        self.lbl.configure(text=f"{len(rows)} fichier(s), {len(dirs)} dossier(s)")

    def _sort(self, col: str):
        self.sort_rev = not self.sort_rev if col == self.sort_col else (col != "name")
        self.sort_col = col
        self.refresh()

    def _select(self, paths):
        self._busy = True
        self.tree.selection_set(paths)
        if paths:
            self.tree.see(paths[0])
        self._busy = False

    def select_all(self):
        self.tree.selection_set([i for i in self.tree.get_children() if i != _UP and not os.path.isdir(i)])

    def _on_select(self):
        sel = self.tree.selection()
        if not self._busy and len(sel) == 1 and sel[0] != _UP and not os.path.isdir(sel[0]):
            self.ctx.set(self.key, sel[0])

    def _external(self, path: str):
        """Le contexte a changé ailleurs : aller dans le dossier du fichier s'il est sous la racine."""
        if not path:
            return
        d = os.path.dirname(path)
        if self._inside(d) and os.path.normcase(os.path.abspath(d)) != os.path.normcase(self.cwd):
            self.cwd = os.path.abspath(d)
            self.refresh()
        elif self.tree.exists(path) and self.tree.selection() != (path,):
            self._select([path])

    # ---- navigation ---------------------------------------------------------
    def _on_double(self, event):
        if self.tree.identify_region(event.x, event.y) == "cell":
            self._open()

    def _open(self):
        sel = self.tree.selection()
        if len(sel) != 1:
            return
        if sel[0] == _UP:
            self.up()
        elif os.path.isdir(sel[0]):
            self.cwd = sel[0]
            self.refresh()

    def up(self):
        if self.cwd == self.root:
            return
        left = self.cwd
        self.cwd = os.path.dirname(self.cwd)
        self.refresh()
        if self.tree.exists(left):
            self._select([left])

    # ---- actions ------------------------------------------------------------
    def new_folder(self):
        name = simpledialog.askstring("Nouveau dossier", "Nom du dossier :", parent=self)
        name = (name or "").strip()
        if not name:
            return
        if any(c in _BAD_CHARS for c in name):
            messagebox.showwarning("Nom invalide", "Le nom contient un caractère interdit : < > : \" / \\ | ? *", parent=self)
            return
        path = os.path.join(self.cwd, name)
        try:
            os.mkdir(path)
        except OSError as exc:
            messagebox.showerror("Création impossible", str(exc), parent=self)
            return
        self.refresh()
        self._select([path])

    def delete_selected(self):
        sel = self._real(self.tree.selection())
        if not sel:
            return
        names = "\n".join(os.path.basename(p) for p in sel[:8]) + ("\n…" if len(sel) > 8 else "")
        how = "à la corbeille" if send2trash else "DÉFINITIVEMENT"
        note = "\n(un dossier n'est supprimé que s'il est vide)" if any(os.path.isdir(p) for p in sel) else ""
        if not messagebox.askyesno("Supprimer", f"Supprimer {how} {len(sel)} élément(s) ?\n\n{names}{note}", parent=self):
            return
        errors = []
        for p in sel:
            try:
                if os.path.isdir(p):
                    os.rmdir(p)
                elif send2trash:
                    send2trash(os.path.normpath(p))
                else:
                    os.remove(p)
            except OSError as exc:
                errors.append(f"{os.path.basename(p)} : {'dossier non vide' if os.path.isdir(p) else exc}")
        if self.ctx.get(self.key) in sel:
            self.ctx.set(self.key, "")
        if errors:
            messagebox.showerror("Suppression impossible", "\n".join(errors), parent=self)
        self.ctx.emit("refresh")

    def rename_selected(self):
        sel = self._real(self.tree.selection())
        if len(sel) != 1:
            messagebox.showinfo("Renommer", "Sélectionnez un seul fichier ou dossier.", parent=self)
            return
        old = sel[0]
        is_dir = os.path.isdir(old)
        stem, ext = (os.path.basename(old), "") if is_dir else os.path.splitext(os.path.basename(old))
        new = simpledialog.askstring("Renommer", "Nouveau nom" + (f" (extension {ext} conservée)" if ext else "") + " :",
                                     initialvalue=stem, parent=self)
        if not new:
            return
        new = new.strip()
        if ext and new.lower().endswith(ext.lower()):
            new = new[:-len(ext)]
        if not new or any(c in _BAD_CHARS for c in new):
            messagebox.showwarning("Nom invalide", "Nom vide ou contenant l'un de : < > : \" / \\ | ? *", parent=self)
            return
        dst = os.path.join(os.path.dirname(old), new + ext)
        if os.path.exists(dst) and os.path.normcase(dst) != os.path.normcase(old):
            messagebox.showwarning("Nom déjà pris", f"{os.path.basename(dst)} existe déjà.", parent=self)
            return
        try:
            os.rename(old, dst)
        except OSError as exc:
            messagebox.showerror("Renommage impossible", str(exc), parent=self)
            return
        cur = self.ctx.get(self.key)
        if cur == old:
            self.ctx.set(self.key, dst)
        elif is_dir and cur.startswith(old + os.sep):         # fichier actif dans le dossier renommé
            self.ctx.set(self.key, dst + cur[len(old):])
        self.ctx.emit("refresh")
        if self.tree.exists(dst):
            self._select([dst])
