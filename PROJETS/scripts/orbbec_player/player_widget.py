# -*- coding: utf-8 -*-
"""
player_widget.py
----------------
Widget Tk de lecture d'un .bag : panneaux Color / Depth / IR, barre de temps, commandes.
Prend un BagReader déjà prêt : intégrable tel quel dans une interface plus grande
(PlayerWidget(parent, reader).pack(...), puis bind_keys(toplevel) pour les raccourcis).
"""

import tkinter as tk
from tkinter import ttk

import cv2
import numpy as np
from PIL import Image, ImageTk

from .timeline import Timeline

TITLES = {"color": "RVB (COLOR)", "depth": "DEPTH", "ir": "IR"}
GAP = 3


def fmt_time(ms: float) -> str:
    s = max(0.0, ms) / 1000.0
    return f"{int(s // 60):02d}:{s % 60:05.2f}"


def badge(img, text: str, x: int, y: int, scale: float = 0.5):
    (tw, th), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, scale, 1)
    cv2.rectangle(img, (x, y), (x + tw + 14, y + th + 12), (20, 24, 32), -1)
    cv2.putText(img, text, (x + 7, y + th + 6), cv2.FONT_HERSHEY_SIMPLEX, scale, (245, 248, 255), 1, cv2.LINE_AA)


class PlayerWidget(ttk.Frame):
    def __init__(self, master, reader):
        super().__init__(master)
        self.reader = reader
        self._seq = -1
        self._frame = None
        self._photo = None
        self._was_playing = False

        self.canvas = tk.Canvas(self, bg="#0f1117", highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.timeline = Timeline(self, on_seek=self._on_timeline)
        self.timeline.pack(fill="x")
        self.timeline.set_duration(reader.duration_ms)

        bar = ttk.Frame(self)
        bar.pack(fill="x", padx=6, pady=4)
        self.btn_play = ttk.Button(bar, text="▶ Lecture", width=11, takefocus=False, command=reader.toggle)
        self.btn_play.pack(side="left")
        ttk.Button(bar, text="◀ -1", width=6, takefocus=False, command=lambda: reader.step(-1)).pack(side="left", padx=3)
        ttk.Button(bar, text="+1 ▶", width=6, takefocus=False, command=lambda: reader.step(1)).pack(side="left")
        self.loop_var = tk.BooleanVar(value=reader.loop)
        ttk.Checkbutton(bar, text="Boucle", variable=self.loop_var, takefocus=False,
                        command=lambda: reader.set_loop(self.loop_var.get())).pack(side="left", padx=10)
        self.status = ttk.Label(bar, text="", anchor="e")
        self.status.pack(side="right", fill="x", expand=True)

        self.canvas.bind("<Configure>", lambda e: self._render())
        self.after(15, self._poll)

    # ------------------------------------------------------------------ clavier
    def bind_keys(self, widget):
        r = self.reader

        def on(fn):  # ignore les touches tapées dans un champ de saisie (chemin de sortie, listes...)
            def handler(event):
                if not isinstance(event.widget, (tk.Entry, ttk.Entry)):
                    fn()
            return handler

        widget.bind("<space>", on(r.toggle))
        widget.bind("<Left>", on(lambda: r.step(-1)))
        widget.bind("<Right>", on(lambda: r.step(1)))
        widget.bind("<Shift-Left>", on(lambda: r.step(-10)))
        widget.bind("<Shift-Right>", on(lambda: r.step(10)))
        widget.bind("<Home>", on(lambda: r.seek_ms(0)))
        widget.bind("<l>", on(lambda: (self.loop_var.set(not self.loop_var.get()), r.set_loop(self.loop_var.get()))))

    def current_ms(self) -> float:
        frame = self.reader.snapshot()[1]
        return frame.ms if frame else 0.0

    # ------------------------------------------------------------------ souris sur la timeline
    def _on_timeline(self, ms: float, phase: str):
        if phase == "press":
            self._was_playing = self.reader.playing
        self.reader.seek_ms(ms)  # le lecteur se met en pause et ne garde que la dernière cible
        if phase == "release" and self._was_playing:
            self._was_playing = False
            self.reader.play()

    # ------------------------------------------------------------------ boucle d'affichage
    def _poll(self):
        r = self.reader
        seq, frame = r.snapshot()
        if seq != self._seq:
            self._seq, self._frame = seq, frame
            self._render()
        ms = frame.ms if frame else 0.0
        self.timeline.set_position(ms)
        self.btn_play.config(text="⏸ Pause" if r.playing else "▶ Lecture")
        idx = int(round(ms / r.period_ms)) + 1
        txt = f"{fmt_time(ms)} / {fmt_time(r.duration_ms)}   trame ~{idx}/{r.total_frames}   {r.fps:.1f} fps"
        if r.eof:
            txt += "   — fin du fichier"
        self.status.config(text=f"Erreur : {r.error}" if r.error else txt)
        self.after(15, self._poll)

    def _render(self):
        f, kinds = self._frame, self.reader.kinds
        cw, ch = self.canvas.winfo_width(), self.canvas.winfo_height()
        if f is None or not kinds or cw < 20 or ch < 20:
            return
        ars = [f.panels[k].shape[1] / f.panels[k].shape[0] if k in f.panels else 640 / 576 for k in kinds]
        h = max(40, min(ch, int((cw - GAP * (len(kinds) - 1)) / sum(ars))))
        parts = []
        for i, (k, ar) in enumerate(zip(kinds, ars)):
            w = max(40, int(h * ar))
            src = f.panels.get(k)
            tile = np.zeros((h, w, 3), np.uint8) if src is None else cv2.resize(src, (w, h), interpolation=cv2.INTER_AREA)
            res = f"{src.shape[1]}x{src.shape[0]}" if src is not None else "?"
            badge(tile, f"{TITLES[k]} | {res} @ {self.reader.fps:.0f} fps", 8, 8)
            if k == "depth" and f.center_mm is not None:
                cv2.circle(tile, (w // 2, h // 2), 4, (255, 255, 255), -1)
                badge(tile, f"Centre : {f.center_mm} mm ({f.center_mm / 1000.0:.2f} m)", 8, h - 32)
            parts.append(tile)
            if i < len(kinds) - 1:
                parts.append(np.full((h, GAP, 3), 60, np.uint8))
        rgb = cv2.cvtColor(np.hstack(parts), cv2.COLOR_BGR2RGB)
        self._photo = ImageTk.PhotoImage(Image.fromarray(rgb))
        self.canvas.delete("all")
        self.canvas.create_image(cw // 2, ch // 2, image=self._photo)
