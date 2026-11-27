# -*- coding: utf-8 -*-
"""
timeline.py
-----------
Barre de temps Tk : tête de lecture, graduations, zone IN/OUT (pour l'étape d'export).
Le glisser reste capturé par le canvas même quand la souris sort de la fenêtre :
plus de tête de lecture « collée ».
"""

import tkinter as tk

PAD = 14
STEPS_S = (0.5, 1, 2, 5, 10, 30, 60, 120, 300, 600)


class Timeline(tk.Canvas):
    def __init__(self, master, on_seek=None, height: int = 46, **kw):
        super().__init__(master, height=height, highlightthickness=0, bg="#181b22", **kw)
        self.on_seek = on_seek  # on_seek(ms, phase) avec phase = "press" | "drag" | "release"
        self.duration = 1.0
        self.pos = 0.0
        self.marks: tuple = (None, None)
        self.dragging = False
        self.bind("<Configure>", lambda e: self.redraw())
        self.bind("<ButtonPress-1>", lambda e: self._mouse(e, "press"))
        self.bind("<B1-Motion>", lambda e: self._mouse(e, "drag"))
        self.bind("<ButtonRelease-1>", lambda e: self._mouse(e, "release"))

    def set_duration(self, ms: float):
        self.duration = max(1.0, float(ms))
        self.redraw()

    def set_position(self, ms: float):
        if self.dragging or abs(ms - self.pos) < 0.5:
            return
        self.pos = float(ms)
        self.redraw()

    def set_marks(self, in_ms, out_ms):
        self.marks = (in_ms, out_ms)
        self.redraw()

    def _x(self, ms: float) -> float:
        w = max(1, self.winfo_width()) - 2 * PAD
        return PAD + w * min(1.0, max(0.0, ms / self.duration))

    def _ms(self, x: float) -> float:
        w = max(1, self.winfo_width()) - 2 * PAD
        return min(1.0, max(0.0, (x - PAD) / w)) * self.duration

    def _mouse(self, event, phase: str):
        if phase == "press":
            self.dragging = True
        ms = self._ms(event.x)
        self.pos = ms
        if phase == "release":
            self.dragging = False
        self.redraw()
        if self.on_seek:
            self.on_seek(ms, phase)

    def _tick_step(self) -> float:
        px_per_s = (max(1, self.winfo_width()) - 2 * PAD) / (self.duration / 1000.0)
        return next((s for s in STEPS_S if s * px_per_s >= 70), STEPS_S[-1])

    def redraw(self):
        self.delete("all")
        w = self.winfo_width()
        if w < 2 * PAD + 10:
            return
        y1, y2 = 8, 20
        self.create_rectangle(PAD, y1, w - PAD, y2, fill="#262b36", outline="#4a5262")
        in_ms, out_ms = self.marks
        if in_ms is not None or out_ms is not None:
            a = self._x(in_ms if in_ms is not None else 0.0)
            b = self._x(out_ms if out_ms is not None else self.duration)
            if b > a:
                self.create_rectangle(a, y1 + 1, b, y2 - 1, fill="#2a9662", outline="")
        step = self._tick_step()
        for i in range(int(self.duration / 1000.0 / step) + 1):
            x = self._x(i * step * 1000.0)
            self.create_line(x, y2 + 3, x, y2 + 8, fill="#6b7587")
            self.create_text(x, y2 + 18, text=f"{i * step:g}s", fill="#8a94a6", font=("Segoe UI", 8))
        xh = self._x(self.pos)
        self.create_line(xh, 3, xh, y2 + 4, fill="white", width=2)
        self.create_oval(xh - 6, (y1 + y2) // 2 - 6, xh + 6, (y1 + y2) // 2 + 6, fill="#f6823b", outline="white")
