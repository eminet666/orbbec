"""Zone défilante pour un onglet dont le contenu dépasse la hauteur de la fenêtre."""
import tkinter as tk
from tkinter import ttk

from .theme import BTN_BLUE, C_BG_CARD, C_BG_INPUT, C_TEXT


class ScrollArea:
    """Place un Canvas + barre de défilement dans `parent` ; construire l'onglet dans `.inner`.
    Appeler enable_wheel() dans on_show() et disable_wheel() dans on_hide()."""

    def __init__(self, parent, bg):
        style = ttk.Style(parent)
        style.configure("Studio.Vertical.TScrollbar", background=C_BG_INPUT, troughcolor=C_BG_CARD,
                        bordercolor=C_BG_CARD, arrowcolor=C_TEXT, lightcolor=C_BG_INPUT, darkcolor=C_BG_INPUT)
        style.map("Studio.Vertical.TScrollbar", background=[("active", BTN_BLUE)])
        self.canvas = tk.Canvas(parent, bg=bg, highlightthickness=0, bd=0)
        self.vsb = ttk.Scrollbar(parent, orient="vertical", command=self.canvas.yview,
                                 style="Studio.Vertical.TScrollbar")
        self.canvas.configure(yscrollcommand=self.vsb.set)
        self.vsb.pack(side=tk.RIGHT, fill=tk.Y)
        self.canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.inner = tk.Frame(self.canvas, bg=bg)
        self._win = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", lambda _e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self._win, width=e.width))

    def enable_wheel(self):
        self.canvas.bind_all("<MouseWheel>", self._wheel)

    def disable_wheel(self):
        self.canvas.unbind_all("<MouseWheel>")

    def _wheel(self, event):
        step = int(-event.delta / 120) or (-1 if event.delta > 0 else 1)
        self.canvas.yview_scroll(step, "units")
