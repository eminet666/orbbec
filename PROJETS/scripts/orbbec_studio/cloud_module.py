"""Onglet 3 : nuages de points -> maillages (.obj) ou animations (.glb / .fbx)."""
import tkinter as tk

from ..module import Module
from ..paths import DIR_CAPTURES_NPX, DIR_CAPTURES_TXT
from ..theme import BTN_BLUE, StudioButton, labeled_entry, make_card, make_check, make_radio, make_row
from ..widgets import FilePicker, require_file


class CloudModule(Module):
    title = "3. Point Cloud (.obj / .glb / .fbx)"

    def build(self, parent):
        box = tk.Frame(parent, bg=parent["bg"], padx=10, pady=8)
        box.pack(fill=tk.BOTH, expand=True)

        a = make_card(box, "3A. Trame .txt -> maillage statique .obj", "orbbec_txt_to_obj.py")
        FilePicker(a, self.ctx, "txt", DIR_CAPTURES_TXT, "frame_3d_points_*.txt",
                   filetypes=[("Nuage XYZRGB", "*.txt"), ("Tous", "*.*")]).pack(fill=tk.X, pady=(2, 6))
        self.v_mode = tk.StringVar(value="surface")
        self.v_cube = tk.StringVar(value="0.004")
        r = make_row(a)
        make_radio(r, "Triangulation 2.5D", self.v_mode, "surface").pack(side=tk.LEFT, padx=(0, 14))
        make_radio(r, "Surface étendue (--bpa)", self.v_mode, "bpa").pack(side=tk.LEFT, padx=(0, 14))
        make_radio(r, "Micro-cubes (--cubes)", self.v_mode, "cubes").pack(side=tk.LEFT, padx=(0, 6))
        labeled_entry(r, "Taille (m) :", self.v_cube, width=7)
        StudioButton(make_row(a), "▶ Générer .OBJ", self.run_obj, color=BTN_BLUE).pack(side=tk.LEFT)

        b = make_card(box, "3B. Séquence .npz -> animation .glb / .fbx", "orbbec_seq_to_glb.py / orbbec_seq_to_fbx.py")
        FilePicker(b, self.ctx, "seq", DIR_CAPTURES_NPX, "seq_3d_*.npz",
                   filetypes=[("Séquence NPZ", "*.npz"), ("Tous", "*.*")]).pack(fill=tk.X, pady=(2, 6))
        self.v_mesh = tk.BooleanVar(value=True)
        self.v_blend = tk.BooleanVar(value=False)
        r = make_row(b)
        make_check(r, "Surface triangulée (--mesh)", self.v_mesh).pack(side=tk.LEFT, padx=(0, 14))
        make_check(r, "Garder aussi le .blend (--save-blend)", self.v_blend).pack(side=tk.LEFT)
        r = make_row(b)
        StudioButton(r, "▶ Générer .GLB", self.run_glb, color=BTN_BLUE).pack(side=tk.LEFT, padx=(0, 8))
        StudioButton(r, "▶ Générer .FBX", self.run_fbx, color=BTN_BLUE).pack(side=tk.LEFT)

    def run_obj(self):
        txt = self.ctx.get("txt")
        if not require_file(txt, "frame_3d_points_*.txt"):
            return
        args = [txt]
        if self.v_mode.get() == "bpa":
            args.append("--bpa")
        elif self.v_mode.get() == "cubes":
            args += ["--cubes", "--size", self.v_cube.get().strip()]
        self.ctx.runner.launch("orbbec_txt_to_obj.py", args)

    def run_glb(self):
        seq = self.ctx.get("seq")
        if require_file(seq, "seq_3d_body_*.npz"):
            self.ctx.runner.launch("orbbec_seq_to_glb.py", [seq] + (["--mesh"] if self.v_mesh.get() else []))

    def run_fbx(self):
        seq = self.ctx.get("seq")
        if require_file(seq, "seq_3d_body_*.npz"):
            self.ctx.runner.launch("orbbec_seq_to_fbx.py", [seq] + (["--save-blend"] if self.v_blend.get() else []))
