# -*- coding: utf-8 -*-
"""
export_panel.py
---------------
Panneau d'extraction : repères IN / OUT sur la barre de temps, choix des flux, FPS, échelle, compression,
fichier de sortie, export en tâche de fond avec barre de progression et annulation.
S'ajoute à un PlayerWidget (ExportPanel(parent, player_widget)) ; l'export lui-même est dans orbbec_export.
"""

import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, ttk

from orbbec_export.bag_trim import ExportCancelled, trim_bag

from .player_widget import fmt_time

KIND_LABELS = {"color": "Color", "depth": "Depth", "ir": "IR"}
SCALES = {"100 %": 1.0, "75 %": 0.75, "50 %": 0.5, "25 %": 0.25}


class ExportPanel(ttk.LabelFrame):
    def __init__(self, master, player_widget):
        super().__init__(master, text="Extraction")
        self.pw = player_widget
        self.reader = player_widget.reader
        self.in_ms: float | None = None
        self.out_ms: float | None = None
        self._user_path = False
        self._preview = False
        self._q: queue.Queue = queue.Queue()
        self._cancel = threading.Event()
        self._thread: threading.Thread | None = None

        r1 = ttk.Frame(self)
        r1.pack(fill="x", padx=6, pady=(4, 2))
        ttk.Button(r1, text="[ IN", width=6, takefocus=False, command=self.set_in).pack(side="left")
        self.lbl_in = ttk.Label(r1, text="début", width=10)
        self.lbl_in.pack(side="left", padx=(4, 10))
        ttk.Button(r1, text="] OUT", width=6, takefocus=False, command=self.set_out).pack(side="left")
        self.lbl_out = ttk.Label(r1, text="fin", width=10)
        self.lbl_out.pack(side="left", padx=(4, 10))
        ttk.Button(r1, text="⏵ Lire IN→OUT", takefocus=False, command=self.preview).pack(side="left")
        ttk.Button(r1, text="Effacer", takefocus=False, command=self.clear).pack(side="left", padx=6)
        self.lbl_sel = ttk.Label(r1, text="")
        self.lbl_sel.pack(side="left", padx=8)

        r2 = ttk.Frame(self)
        r2.pack(fill="x", padx=6, pady=2)
        self.kind_vars = {}
        for kind in self.reader.kinds:
            var = tk.BooleanVar(value=True)
            self.kind_vars[kind] = var
            ttk.Checkbutton(r2, text=KIND_LABELS[kind], variable=var, takefocus=False,
                            command=self._refresh).pack(side="left", padx=(0, 8))
        src_fps = int(round(self.reader.fps))
        fps_values = ["Source"] + [str(v) for v in (30, 15, 10, 5) if v < src_fps]
        self.fps_var = tk.StringVar(value="Source")
        self.scale_var = tk.StringVar(value="100 %")
        self.comp_var = tk.StringVar(value="lz4")
        for text, var, values, width in (("FPS", self.fps_var, fps_values, 7),
                                         ("Échelle", self.scale_var, list(SCALES), 7),
                                         ("Compression", self.comp_var, ["lz4", "bz2", "none"], 6)):
            ttk.Label(r2, text=text).pack(side="left", padx=(10, 3))
            box = ttk.Combobox(r2, textvariable=var, values=values, width=width, state="readonly", takefocus=False)
            box.pack(side="left")
            box.bind("<<ComboboxSelected>>", lambda e: self._refresh())

        r3 = ttk.Frame(self)
        r3.pack(fill="x", padx=6, pady=(2, 2))
        self.path_var = tk.StringVar()
        entry = ttk.Entry(r3, textvariable=self.path_var)
        entry.pack(side="left", fill="x", expand=True)
        entry.bind("<Key>", lambda e: setattr(self, "_user_path", True))
        ttk.Button(r3, text="…", width=3, takefocus=False, command=self.browse).pack(side="left", padx=3)
        self.btn_export = ttk.Button(r3, text="Exporter", takefocus=False, command=self.export)
        self.btn_export.pack(side="left")
        self.btn_cancel = ttk.Button(r3, text="Annuler", takefocus=False, state="disabled", command=self._cancel.set)
        self.btn_cancel.pack(side="left", padx=3)

        r4 = ttk.Frame(self)
        r4.pack(fill="x", padx=6, pady=(0, 4))
        self.bar = ttk.Progressbar(r4, maximum=1.0, length=220)
        self.bar.pack(side="left")
        self.status = ttk.Label(r4, text="", anchor="w")
        self.status.pack(side="left", padx=8, fill="x", expand=True)

        self.pw.timeline.on_mark = self._on_mark
        self._refresh()
        self.after(60, self._poll)

    # ------------------------------------------------------------------ clavier
    def bind_keys(self, widget):
        def on(fn):
            return lambda e: None if isinstance(e.widget, (tk.Entry, ttk.Entry)) else fn()
        widget.bind("<bracketleft>", on(self.set_in))
        widget.bind("<bracketright>", on(self.set_out))
        widget.bind("<e>", on(self.export))

    # ------------------------------------------------------------------ repères
    def set_in(self):
        self.in_ms = self.pw.current_ms()
        if self.out_ms is not None and self.out_ms <= self.in_ms:
            self.out_ms = None
        self._refresh()

    def set_out(self):
        self.out_ms = self.pw.current_ms()
        if self.in_ms is not None and self.in_ms >= self.out_ms:
            self.in_ms = None
        self._refresh()

    def _on_mark(self, which: str, ms: float, phase: str):
        """Poignée IN/OUT déplacée à la souris : le lecteur suit, puis le repère se cale sur la trame affichée."""
        gap = self.reader.period_ms
        if which == "in":
            limit = (self.out_ms if self.out_ms is not None else self.reader.duration_ms) - gap
            self.in_ms = max(0.0, min(ms, limit))
        else:
            self.out_ms = min(self.reader.duration_ms, max(ms, (self.in_ms or 0.0) + gap))
        self._preview = False
        self.reader.seek_ms(self.in_ms if which == "in" else self.out_ms)
        self._refresh()
        if phase == "release":
            self.after(150, lambda: self._snap(which, 8))

    def _snap(self, which: str, tries: int):
        cur, target = self.pw.current_ms(), self.in_ms if which == "in" else self.out_ms
        if target is not None and abs(cur - target) <= self.reader.period_ms:
            if which == "in":
                self.in_ms = cur
            else:
                self.out_ms = cur
            self._refresh()
        elif tries > 0:
            self.after(100, lambda: self._snap(which, tries - 1))

    def clear(self):
        self.in_ms = self.out_ms = None
        self._preview = False
        self._refresh()

    def preview(self):
        self._preview = True
        self.reader.seek_ms(self.in_ms or 0.0)
        self.reader.play()

    # ------------------------------------------------------------------ options
    def _fps(self) -> float | None:
        v = self.fps_var.get()
        return None if v == "Source" else float(v)

    def _scale(self) -> float:
        return SCALES.get(self.scale_var.get(), 1.0)

    def _streams(self) -> list:
        return [k for k, v in self.kind_vars.items() if v.get()]

    def _suggest_path(self) -> str:
        src = self.reader.bag_path
        s = (self.in_ms or 0.0) / 1000.0
        end = f"{self.out_ms / 1000.0:.1f}s" if self.out_ms is not None else "fin"
        fps = f"_{int(self._fps())}fps" if self._fps() else ""
        scale = f"_x{self._scale():g}" if self._scale() < 0.999 else ""
        return str(src.with_name(f"{src.stem}_trim_{s:.1f}s_{end}{fps}{scale}.bag"))

    def _refresh(self):
        self.lbl_in.config(text=fmt_time(self.in_ms) if self.in_ms is not None else "début")
        self.lbl_out.config(text=fmt_time(self.out_ms) if self.out_ms is not None else "fin")
        self.pw.timeline.set_marks(self.in_ms, self.out_ms)
        a = self.in_ms or 0.0
        b = self.out_ms if self.out_ms is not None else self.reader.duration_ms
        fps = self._fps() or self.reader.fps
        self.lbl_sel.config(text=f"sélection {max(0.0, b - a) / 1000.0:.2f} s  ≈ {int(round(max(0.0, b - a) / 1000.0 * fps))} trames/flux")
        if not self._user_path:
            self.path_var.set(self._suggest_path())

    def browse(self):
        p = filedialog.asksaveasfilename(defaultextension=".bag", filetypes=[("Orbbec bag", "*.bag")],
                                         initialfile=Path(self.path_var.get()).name,
                                         initialdir=str(self.reader.bag_path.parent))
        if p:
            self._user_path = True
            self.path_var.set(p)

    # ------------------------------------------------------------------ export
    def export(self):
        if self._thread and self._thread.is_alive():
            return
        streams = self._streams()
        if not streams:
            return self._say("Choisis au moins un flux.", error=True)
        out = self.path_var.get().strip()
        if not out:
            return self._say("Indique le fichier de sortie.", error=True)
        args = dict(start_sec=(self.in_ms or 0.0) / 1000.0,
                    end_sec=(self.out_ms / 1000.0) if self.out_ms is not None else None,
                    keep_streams=streams, compression=self.comp_var.get(), target_fps=self._fps(),
                    scale=self._scale())
        self._cancel.clear()
        self.btn_export.config(state="disabled")
        self.btn_cancel.config(state="normal")
        self.bar.config(value=0.0)
        self._say("Export en cours…")
        self._thread = threading.Thread(target=self._work, args=(out, args), daemon=True)
        self._thread.start()

    def _work(self, out: str, args: dict):
        try:
            res = trim_bag(self.reader.bag_path, out, progress=lambda f, t: self._q.put(("progress", f, t)),
                           cancel=self._cancel.is_set, t0_ns=int(self.reader.reader.t0_ns), **args)
            from orbbec_core import BagReader                       # relecture de contrôle du fichier produit
            self._q.put(("done", res, BagReader(out).info.summary()))
        except ExportCancelled:
            self._q.put(("cancel",))
        except Exception as exc:  # noqa: BLE001
            self._q.put(("error", f"{type(exc).__name__}: {exc}"))

    def shutdown(self):
        self._cancel.set()
        if self._thread:
            self._thread.join(timeout=3.0)

    # ------------------------------------------------------------------ boucle UI
    def _say(self, text: str, error: bool = False):
        self.status.config(text=text, foreground="#c0392b" if error else "")

    def _poll(self):
        try:
            while True:
                msg = self._q.get_nowait()
                if msg[0] == "progress":
                    self.bar.config(value=msg[1])
                elif msg[0] == "done":
                    res = msg[1]
                    self.bar.config(value=1.0)
                    self._say(f"Terminé : {res['out_mb']:.1f} Mo, {res['frames']} | {msg[2]}")
                    self._finish()
                elif msg[0] == "cancel":
                    self._say("Export annulé.")
                    self._finish()
                elif msg[0] == "error":
                    self._say(msg[1], error=True)
                    self._finish()
        except queue.Empty:
            pass
        if self._preview and self.out_ms is not None:
            if self.pw.current_ms() >= self.out_ms or self.reader.eof:
                self._preview = False
                self.reader.pause()
        self.after(60, self._poll)

    def _finish(self):
        self.btn_export.config(state="normal")
        self.btn_cancel.config(state="disabled")

