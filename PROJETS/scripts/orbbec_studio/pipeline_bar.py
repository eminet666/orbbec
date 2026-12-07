"""Bandeau d'étapes : ① .bag → ② Brut → ③ Nettoyé → ④ Export.
Affiche l'état de chaque étape (✔ présent, ○ absent, ⚠ périmé, ⚙ en cours). Ne lance rien ;
cliquer une pastille ouvre l'onglet correspondant. Pleine largeur, pastilles de même taille."""
import glob
import os
import tkinter as tk

from .paths import DIR_EXPORTS_BLEND, DIR_EXPORTS_BVH, DIR_EXPORTS_FBX, DIR_EXPORTS_GLB
from .theme import C_BG_CARD, C_BG_MAIN, C_BORDER, C_TEXT_DIM, C_TEXT_MUTED

OK, STALE, RUN, NONE = "#34d399", "#fbbf24", "#38bdf8", "#64748b"
ICON = {OK: "✔", STALE: "⚠", RUN: "⚙", NONE: "○"}
# (numéro, nom, préfixe du titre de l'onglet à ouvrir)
STEPS = [("①", ".bag", "1."), ("②", "Brut", "2."), ("③", "Nettoyé", "2."), ("④", "Export", "3.")]
# script lancé par le runner -> index de l'étape en cours
RUNNING = {"extract_skeleton.py": 1, "clean_skeleton.py": 2,
           "make_model.py": 3, "make_blend.py": 3, "export_bvh.py": 3}
EXPORTS = [(DIR_EXPORTS_BLEND, "*.blend"), (DIR_EXPORTS_FBX, "*.fbx"),
           (DIR_EXPORTS_GLB, "*.glb"), (DIR_EXPORTS_BVH, "*.bvh")]


def _mtime(path: str):
    return os.path.getmtime(path) if path and os.path.isfile(path) else None


def latest_export() -> str:
    files = [f for d, pat in EXPORTS for f in glob.glob(os.path.join(d, pat))]
    return max(files, key=os.path.getmtime) if files else ""


def _fit(text: str, n: int) -> str:
    """Raccourcit au milieu en gardant la fin (extension, durée)."""
    if len(text) <= n:
        return text
    tail = 8
    return text[:max(1, n - 3 - tail)] + "..." + text[-tail:]


class PipelineBar(tk.Frame):
    def __init__(self, parent, ctx, goto):
        """goto(prefixe_titre) : ouvre l'onglet dont le titre commence par ce préfixe."""
        super().__init__(parent, bg=C_BG_MAIN)
        self.ctx = ctx
        self._pills = []                    # (cadre, titre, sous-titre)
        self._names = ["—"] * len(STEPS)
        for i, (num, name, tab) in enumerate(STEPS):
            col = 2 * i
            if i:
                tk.Label(self, text="→", bg=C_BG_MAIN, fg=C_TEXT_MUTED,
                         font=("Segoe UI", 11)).grid(row=0, column=col - 1, padx=8)
            pill = tk.Frame(self, bg=C_BG_CARD, highlightbackground=C_BORDER, highlightthickness=1,
                            padx=10, pady=4, cursor="hand2")
            pill.grid(row=0, column=col, sticky="ew")
            self.columnconfigure(col, weight=1, uniform="pill")
            top = tk.Label(pill, bg=C_BG_CARD, anchor="w", font=("Segoe UI", 9, "bold"), cursor="hand2")
            sub = tk.Label(pill, bg=C_BG_CARD, anchor="w", width=1, fg=C_TEXT_MUTED,
                           font=("Consolas", 8), cursor="hand2")      # width=1 : la pastille impose sa largeur
            top.pack(fill=tk.X)
            sub.pack(fill=tk.X)
            for w in (pill, top, sub):
                w.bind("<Button-1>", lambda _e, t=tab: goto(t))
            self._pills.append((pill, top, sub))
        self.bind("<Configure>", lambda _e: self._render())
        for ev in ("bag_changed", "skel_changed", "clean_changed", "refresh"):
            ctx.on(ev, lambda *_a: self.update_state())
        self.update_state()
        self._tick()

    def _tick(self):                        # ⚙ en cours et dates de fichiers : relecture légère
        self.update_state()
        self.after(700, self._tick)

    def _render(self):
        for (pill, _top, sub), name in zip(self._pills, self._names):
            w = pill.winfo_width()
            n = max(12, (w - 24) // 7) if w > 1 else 30      # Consolas 8 ≈ 7 px / caractère
            sub.configure(text=_fit(name, n))

    def update_state(self):
        bag, skel, clean = (self.ctx.get(k) for k in ("bag", "skel", "clean"))
        exp = latest_export()
        m = {k: _mtime(p) for k, p in (("bag", bag), ("skel", skel), ("clean", clean), ("exp", exp))}
        states = [
            OK if m["bag"] else NONE,
            NONE if not m["skel"] else (STALE if m["bag"] and m["bag"] > m["skel"] else OK),
            NONE if not m["clean"] else (STALE if m["skel"] and m["skel"] > m["clean"] else OK),
            NONE if not m["exp"] else (STALE if m["clean"] and m["clean"] > m["exp"] else OK),
        ]
        runner = getattr(self.ctx, "runner", None)
        if runner is not None and runner.busy and runner.name in RUNNING:
            states[RUNNING[runner.name]] = RUN
        for (pill, top, _sub), (num, name, _t), st in zip(self._pills, STEPS, states):
            top.configure(text=f"{num} {name}  {ICON[st]}", fg=st if st != NONE else C_TEXT_DIM)
            pill.configure(highlightbackground=st if st != NONE else C_BORDER)
        self._names = [os.path.basename(f) if f and st != NONE else "—"
                       for f, st in zip((bag, skel, clean, exp), states)]
        self._render()
