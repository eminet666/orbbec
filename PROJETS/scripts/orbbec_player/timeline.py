# -*- coding: utf-8 -*-
"""
timeline.py
-----------
Barre de temps Tk : tête de lecture, graduations, zone IN/OUT avec poignées déplaçables.
Le glisser reste capturé par le canvas même quand la souris sort de la fenêtre : rien ne reste « collé ».

  on_seek(ms, phase)        clic / glisser dans la barre        phase = "press" | "drag" | "release"
  on_mark(which, ms, phase) glisser d'une poignée               which = "in" | "out"
Les poignées sont toujours visibles : pleines si le repère est posé, pâles sinon (début / fin du fichier) ;
on peut aussi bien déplacer une poignée pâle pour poser le repère.
"""

import tkinter as tk

PAD = 14
HANDLE_PX = 9            # distance de capture d'une poignée
STEPS_S = (0.5, 1, 2, 5, 10, 30, 60, 120, 300, 600)
ON, DIM = "#2fd08a", "#4b6b5e"


class Timeline(tk.Canvas):
    def __init__(self, master, on_seek=None, on_mark=None, height: int = 50, **kw):
        super().__init__(master, height=height, highlightthickness=0, bg="#181b22", **kw)
        self.on_seek = on_seek
        self.on_mark = on_mark
        self.duration = 1.0
        self.pos = 0.0
        self.marks: tuple = (None, None)
        self.dragging = False
        self._grab: str | None = None          # "head" | "in" | "out"
        self.bind("<Configure>", lambda e: self.redraw())
        self.bind("<ButtonPress-1>", lambda e: self._mouse(e, "press"))
        self.bind("<B1-Motion>", lambda e: self._mouse(e, "drag"))
        self.bind("<ButtonRelease-1>", lambda e: self._mouse(e, "release"))
        self.bind("<Motion>", self._hover)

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

    def _handles(self) -> dict:
        a, b = self.marks
        return {"in": 0.0 if a is None else a, "out": self.duration if b is None else b}

    def _hit(self, x: float) -> str | None:
        """Poignée la plus proche du pointeur (dans HANDLE_PX), sinon None."""
        near = [(abs(x - self._x(ms)), which) for which, ms in self._handles().items()
                if abs(x - self._x(ms)) <= HANDLE_PX]
        if not near:
            return None
        near.sort()
        if len(near) == 2 and near[0][0] == near[1][0]:     # poignées confondues : on choisit selon le côté
            return "out" if x >= self._x(self._handles()["in"]) else "in"
        return near[0][1]

    def _hover(self, event):
        if not self.dragging:
            self.config(cursor="sb_h_double_arrow" if self._hit(event.x) else "")

    def _mouse(self, event, phase: str):
        if phase == "press":
            self.dragging = True
            self._grab = self._hit(event.x) or "head"
        ms = self._ms(event.x)
        self.pos = ms
        if self._grab == "head":
            if self.on_seek:
                self.on_seek(ms, phase)
        elif self.on_mark:
            self.on_mark(self._grab, ms, phase)
        if phase == "release":
            self.dragging = False
            self._grab = None
        self.redraw()

    def _tick_step(self) -> float:
        px_per_s = (max(1, self.winfo_width()) - 2 * PAD) / (self.duration / 1000.0)
        return next((s for s in STEPS_S if s * px_per_s >= 70), STEPS_S[-1])

    def _flag(self, which: str):
        x = self._x(self._handles()[which])
        solid = self.marks[0 if which == "in" else 1] is not None
        color = ON if solid else DIM
        d = 9 if which == "in" else -9
        self.create_line(x, 2, x, 30, fill=color, width=2)
        self.create_polygon(x, 2, x + d, 7, x, 12, fill=color if solid else "", outline=color, width=1)

    def redraw(self):
        self.delete("all")
        w = self.winfo_width()
        if w < 2 * PAD + 10:
            return
        y1, y2 = 14, 24
        self.create_rectangle(PAD, y1, w - PAD, y2, fill="#262b36", outline="#4a5262")
        if self.marks != (None, None):
            h = self._handles()
            if h["out"] > h["in"]:
                self.create_rectangle(self._x(h["in"]), y1 + 1, self._x(h["out"]), y2 - 1, fill="#2a9662", outline="")
        step = self._tick_step()
        for i in range(int(self.duration / 1000.0 / step) + 1):
            x = self._x(i * step * 1000.0)
            self.create_line(x, y2 + 3, x, y2 + 8, fill="#6b7587")
            self.create_text(x, y2 + 18, text=f"{i * step:g}s", fill="#8a94a6", font=("Segoe UI", 8))
        self._flag("in")
        self._flag("out")
        xh = self._x(self.pos)
        self.create_line(xh, 6, xh, y2 + 4, fill="white", width=2)
        self.create_oval(xh - 6, (y1 + y2) // 2 - 6, xh + 6, (y1 + y2) // 2 + 6, fill="#f6823b", outline="white")
