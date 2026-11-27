"""Onglet 4 : squelette .npz -> mannequin riggé et animé (Blender en arrière-plan)."""
import tkinter as tk
from tkinter import filedialog, messagebox

from ..module import Module
from ..paths import DIR_CAPTURES_NPX, find_blender_executable
from ..theme import BTN_BLUE, BTN_GREY, StudioButton, labeled_entry, make_card, make_check, make_entry, make_label, make_radio, make_row
from ..widgets import FilePicker, require_file


class RigModule(Module):
    title = "4. Models 3D Rig (.blend / .fbx / .glb)"

    def build(self, parent):
        box = tk.Frame(parent, bg=parent["bg"], padx=10, pady=8)
        box.pack(fill=tk.BOTH, expand=True)

        c = make_card(box, "Squelette 3D (.npz)", "orbbec_skeleton_to_rigged_model.py")
        FilePicker(c, self.ctx, "skel", DIR_CAPTURES_NPX, "skeleton_3d_*.npz",
                   filetypes=[("Squelette NPZ", "*.npz"), ("Tous", "*.*")]).pack(fill=tk.X, pady=(2, 6))
        self.v_exe = tk.StringVar(value=find_blender_executable())
        r = make_row(c)
        make_label(r, "Moteur Blender :").pack(side=tk.LEFT)
        make_entry(r, self.v_exe, width=60).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=6)
        StudioButton(r, "Parcourir...", self._browse_blender, color=BTN_GREY).pack(side=tk.LEFT)

        o = make_card(box, "Options")
        self.v_blend, self.v_fbx, self.v_glb = (tk.BooleanVar(value=True) for _ in range(3))
        r = make_row(o)
        make_label(r, "Formats :").pack(side=tk.LEFT, padx=(0, 8))
        for text, var in ((".blend", self.v_blend), (".fbx", self.v_fbx), (".glb", self.v_glb)):
            make_check(r, text, var).pack(side=tk.LEFT, padx=(0, 10))
        self.v_mode = tk.StringVar(value="grouped")
        r = make_row(o)
        make_label(r, "Multi-corps :").pack(side=tk.LEFT, padx=(0, 8))
        for text, val in (("grouped (une scène)", "grouped"), ("individual (un fichier par ID)", "individual"),
                          ("both", "both")):
            make_radio(r, text, self.v_mode, val).pack(side=tk.LEFT, padx=(0, 10))
        self.v_detail = tk.StringVar(value="simple_rig")
        r = make_row(o)
        make_label(r, "Rig :").pack(side=tk.LEFT, padx=(0, 8))
        for text, val in (("Tête + mains 1 pt (--simple-rig)", "simple_rig"),
                          ("Mains 1 pt (--simple-hands)", "simple_hands"), ("Complet", "full")):
            make_radio(r, text, self.v_detail, val).pack(side=tk.LEFT, padx=(0, 10))
        self.v_foot, self.v_ik = tk.BooleanVar(value=True), tk.BooleanVar(value=True)
        self.v_smooth = tk.StringVar(value="1.5")
        r = make_row(o)
        make_check(r, "Verrouillage pieds/sol (--foot-lock)", self.v_foot).pack(side=tk.LEFT, padx=(0, 14))
        make_check(r, "Cinématique inverse (--ik)", self.v_ik).pack(side=tk.LEFT, padx=(0, 14))
        labeled_entry(r, "Lissage σ (--smooth) :", self.v_smooth, width=6)
        StudioButton(make_row(o), "▶ Générer Modèle(s) Riggé(s)", self.run, color=BTN_BLUE).pack(side=tk.LEFT)

    def _browse_blender(self):
        p = filedialog.askopenfilename(title="Sélectionner blender.exe",
                                       filetypes=[("Blender", "blender.exe;blender"), ("Tous", "*.*")])
        if p:
            self.v_exe.set(p)

    def run(self):
        skel = self.ctx.get("skel")
        if not require_file(skel, "skeleton_3d_*.npz"):
            return
        if not (self.v_blend.get() or self.v_fbx.get() or self.v_glb.get()):
            messagebox.showwarning("Format requis", "Cochez au moins un format d'export.")
            return
        args = [skel, "--blender", self.v_exe.get().strip(), "--export-mode", self.v_mode.get(),
                "--smooth", self.v_smooth.get().strip()]
        if self.v_detail.get() == "simple_rig":
            args.append("--simple-rig")
        elif self.v_detail.get() == "simple_hands":
            args.append("--simple-hands")
        for var, flag in ((self.v_glb, "--no-glb"), (self.v_fbx, "--no-fbx"), (self.v_blend, "--no-blend")):
            if not var.get():
                args.append(flag)
        if self.v_foot.get():
            args.append("--foot-lock")
        if self.v_ik.get():
            args.append("--ik")
        self.ctx.runner.launch("orbbec_skeleton_to_rigged_model.py", args)
