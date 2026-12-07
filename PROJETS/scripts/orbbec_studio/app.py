"""Fenêtre principale : en-tête, bandeau d'étapes, onglets (un module par onglet), console."""
import tkinter as tk
from tkinter import messagebox, ttk

from .context import Context
from .paths import ensure_project_folders
from .pipeline_bar import PipelineBar
from .runner import ScriptRunner
from .theme import BTN_RED, C_BG_CARD, C_BG_MAIN, C_TEXT, C_TEXT_DIM, StudioButton, setup_styles


class StudioApp(tk.Tk):
    def __init__(self):
        super().__init__()
        ensure_project_folders()
        self.title("Orbbec Studio — Femto Bolt")
        self.geometry("1280x900")
        self.minsize(1020, 720)
        self.configure(bg=C_BG_MAIN)
        setup_styles(self)

        self.ctx = Context(self)
        self.modules = []
        self._current = None
        self.var_status = tk.StringVar(value="● Prêt")

        self._build_header()
        self.bar = PipelineBar(self, self.ctx, self.select_title)      # lit ctx.runner à la demande
        self.bar.pack(fill=tk.X, padx=10, pady=(8, 2))
        self._build_console()          # packé en bas avant le notebook (side=BOTTOM)
        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill=tk.BOTH, expand=True, padx=10, pady=(4, 6))
        self.notebook.bind("<<NotebookTabChanged>>", self._tab_changed)

        self.ctx.runner = ScriptRunner(self.ctx, self.log, self._set_status)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    # ---- modules ------------------------------------------------------------
    def add(self, module_cls):
        m = module_cls(self.ctx, self.notebook)
        self.notebook.add(m.frame, text=m.title)
        self.modules.append(m)

    def select(self, index: int):
        self.notebook.select(index)

    def select_title(self, prefix: str):
        """Ouvre le premier onglet dont le titre commence par prefix (ex. « 2. »)."""
        for i, m in enumerate(self.modules):
            if m.title.startswith(prefix):
                self.select(i)
                return

    def _tab_changed(self, _evt):
        idx = self.notebook.index(self.notebook.select())
        if self._current is not None:
            self._current.on_hide()
        self._current = self.modules[idx]
        self._current.on_show()

    # ---- en-tête / console --------------------------------------------------
    def _build_header(self):
        header = tk.Frame(self, bg=C_BG_CARD, padx=16, pady=10)
        header.pack(fill=tk.X)
        left = tk.Frame(header, bg=C_BG_CARD)
        left.pack(side=tk.LEFT)
        tk.Label(left, text="ORBBEC STUDIO — FEMTO BOLT", bg=C_BG_CARD, fg=C_TEXT,
                 font=("Segoe UI", 13, "bold")).pack(anchor="w")
        right = tk.Frame(header, bg=C_BG_CARD)
        right.pack(side=tk.RIGHT)
        self.lbl_status = tk.Label(right, textvariable=self.var_status, bg="#1e293b", fg="#34d399",
                                   padx=12, pady=5, font=("Segoe UI", 9, "bold"))
        self.btn_stop = StudioButton(right, "■ Arrêt d'urgence", self._stop, color=BTN_RED, state=tk.DISABLED)
        self.btn_stop.pack(side=tk.LEFT)       # l'étiquette d'état n'apparaît que pendant un script ou une erreur

    def _build_console(self):
        frame = tk.Frame(self, bg=C_BG_CARD, padx=10, pady=8)
        frame.pack(fill=tk.X, side=tk.BOTTOM, padx=10, pady=(0, 10))
        bar = tk.Frame(frame, bg=C_BG_CARD)
        bar.pack(fill=tk.X, pady=(0, 4))
        tk.Label(bar, text="CONSOLE D'EXÉCUTION", bg=C_BG_CARD, fg=C_TEXT_DIM,
                 font=("Segoe UI", 8, "bold")).pack(side=tk.LEFT)
        StudioButton(bar, "Effacer la console", self._clear, font=("Segoe UI", 8, "bold"),
                     padx=8, pady=2).pack(side=tk.RIGHT)
        wrap = tk.Frame(frame, bg="#0b0e14")
        wrap.pack(fill=tk.X)
        sb = ttk.Scrollbar(wrap)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        self.console = tk.Text(wrap, height=8, bg="#0b0e14", fg="#e2e8f0", font=("Consolas", 9),
                               relief=tk.FLAT, padx=8, pady=6, yscrollcommand=sb.set)
        self.console.pack(side=tk.LEFT, fill=tk.X, expand=True)
        sb.config(command=self.console.yview)
        for tag, color in (("cmd", "#38bdf8"), ("ok", "#34d399"), ("err", "#f87171"), ("warn", "#fbbf24")):
            self.console.tag_configure(tag, foreground=color)
        self.console.configure(state=tk.DISABLED)

    def log(self, text: str, tag: str | None = None):
        self.console.configure(state=tk.NORMAL)
        self.console.insert(tk.END, text, tag) if tag else self.console.insert(tk.END, text)
        self.console.see(tk.END)
        self.console.configure(state=tk.DISABLED)

    def _clear(self):
        self.console.configure(state=tk.NORMAL)
        self.console.delete("1.0", tk.END)
        self.console.configure(state=tk.DISABLED)

    def _set_status(self, text: str, color: str, stop_enabled: bool):
        self.var_status.set(text)
        self.lbl_status.configure(fg=color)
        if stop_enabled or color == "#f87171":
            self.lbl_status.pack(side=tk.LEFT, padx=(0, 10), before=self.btn_stop)
        else:
            self.lbl_status.pack_forget()
        self.btn_stop.configure(state=tk.NORMAL if stop_enabled else tk.DISABLED)

    def _stop(self):
        self.ctx.runner.stop()

    # ---- fermeture ----------------------------------------------------------
    def _on_close(self):
        if self.ctx.runner.busy:
            if not messagebox.askyesno("Quitter", "Un script tourne encore. L'arrêter et quitter ?"):
                return
            self.ctx.runner.stop()
        self.ctx.runner.close()
        for m in self.modules:
            m.close()
        self.destroy()
