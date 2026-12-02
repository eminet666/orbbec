"""Onglet 4 : squelette nettoyé (.npz) -> .blend animé (mannequin ou modèle .fbx/.blend), via Blender en arrière-plan.

Mannequin : make_blend.py (npz_to_blend.py).  Modèle : make_model.py (npz_to_model.py, rig Mixamo par défaut).
"""
import os
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from ..module import Module
from ..paths import DIR_CAPTURES_NPX, DIR_EXPORTS_BLEND, PROJETS_DIR, find_blender_executable, list_files, open_path_in_os
from ..theme import (BTN_BLUE, BTN_GREEN, BTN_GREY, StudioButton, labeled_entry, make_card, make_check, make_entry,
                     make_label, make_radio, make_row)
from ..widgets import FilePicker, require_file

DIR_MODELS = os.path.join(PROJETS_DIR, "assets", "3Dmodels")


class RigModule(Module):
    title = "4. Models 3D Rig (.blend / .fbx / .glb)"

    def build(self, parent):
        box = tk.Frame(parent, bg=parent["bg"], padx=10, pady=8)
        box.pack(fill=tk.BOTH, expand=True)

        c = make_card(box, "Squelette nettoyé (_clean.npz)", "issu de l'onglet 2")
        FilePicker(c, self.ctx, "clean", DIR_CAPTURES_NPX, "*_clean.npz",
                   filetypes=[("Squelette nettoyé", "*_clean.npz"), ("Tous", "*.*")]).pack(fill=tk.X, pady=(2, 6))
        self.v_exe = tk.StringVar(value=find_blender_executable())
        r = make_row(c)
        make_label(r, "Moteur Blender :").pack(side=tk.LEFT)
        make_entry(r, self.v_exe, width=60).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=6)
        StudioButton(r, "Parcourir...", self._browse_blender, color=BTN_GREY).pack(side=tk.LEFT)

        m = make_card(box, "Cible", "make_model.py / make_blend.py")
        self.v_mode = tk.StringVar(value="model")
        r = make_row(m)
        make_radio(r, "Modèle (.fbx / .blend, rig Mixamo)", self.v_mode, "model", self._mode_changed).pack(side=tk.LEFT, padx=(0, 16))
        make_radio(r, "Mannequin (sans modèle)", self.v_mode, "mannequin", self._mode_changed).pack(side=tk.LEFT, padx=(0, 16))
        make_radio(r, "Export BVH (sans Blender)", self.v_mode, "bvh", self._mode_changed).pack(side=tk.LEFT)
        self.v_model = tk.StringVar()
        self._models: dict[str, str] = {}
        r = make_row(m)
        make_label(r, "Modèle :").pack(side=tk.LEFT)
        self.combo = ttk.Combobox(r, textvariable=self.v_model, state="readonly", width=50)
        self.combo.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=6)
        self.btn_browse = StudioButton(r, "Parcourir...", self._browse_model, color=BTN_GREY)
        self.btn_browse.pack(side=tk.LEFT, padx=(0, 6))
        self.btn_refresh = StudioButton(r, "↻", self._refresh_models, color=BTN_GREY)
        self.btn_refresh.pack(side=tk.LEFT)

        o = make_card(box, "Options")
        self.v_person, self.v_lift, self.v_cam = tk.StringVar(value="0"), tk.StringVar(value="0.05"), tk.StringVar()
        self.v_noscale = tk.BooleanVar(value=False)
        self.v_hand, self.v_foot = tk.StringVar(value="1.0"), tk.StringVar(value="1.0")
        self.v_fbx, self.v_glb = tk.BooleanVar(value=False), tk.BooleanVar(value=False)
        r = make_row(o)
        labeled_entry(r, "Personne (--person) :", self.v_person, 4)
        labeled_entry(r, "Décalage vertical (--lift, m) :", self.v_lift, 6)
        self.cam_entry = make_entry(r, self.v_cam, 6)
        make_label(r, "Hauteur caméra (mannequin) :").pack(side=tk.LEFT)
        self.cam_entry.pack(side=tk.LEFT, padx=(4, 14))
        self.chk_noscale = make_check(r, "Sans mise à l'échelle (--no-scale)", self.v_noscale)
        self.chk_noscale.pack(side=tk.LEFT)
        r = make_row(o)
        labeled_entry(r, "Échelle mains (--hand-scale) :", self.v_hand, 5)
        labeled_entry(r, "Échelle pieds (--foot-scale) :", self.v_foot, 5)
        make_label(r, "(modèle seulement ; 1.0 = inchangé, essayez 0.8)", dim=True).pack(side=tk.LEFT)
        r = make_row(o)
        make_label(r, "Exports en plus du .blend :").pack(side=tk.LEFT, padx=(0, 8))
        make_check(r, ".fbx (--fbx)", self.v_fbx).pack(side=tk.LEFT, padx=(0, 10))
        make_check(r, ".glb (--glb)", self.v_glb).pack(side=tk.LEFT)
        r = make_row(o)
        self.btn_run = StudioButton(r, "▶ Générer le modèle animé", self.run, color=BTN_BLUE)
        self.btn_run.pack(side=tk.LEFT, padx=(0, 10))
        StudioButton(r, "Ouvrir exports\\blend", lambda: open_path_in_os(DIR_EXPORTS_BLEND), color=BTN_GREEN).pack(side=tk.LEFT)

        self._refresh_models()
        self._mode_changed()

    # ------------------------------------------------------------------ modèles
    def _refresh_models(self):
        files = []
        for pat in ("*.fbx", "*.blend"):
            files += list_files(DIR_MODELS, pat)
        extra = {n: p for n, p in self._models.items() if os.path.isfile(p) and p not in files}
        self._models = {os.path.basename(p): p for p in files}
        self._models.update(extra)
        self.combo["values"] = list(self._models)
        if self.v_model.get() not in self._models:
            pref = next((n for n in self._models if n.lower().startswith("y_bot")), None)
            self.v_model.set(pref or next(iter(self._models), ""))

    def _browse_model(self):
        p = filedialog.askopenfilename(title="Modèle 3D", initialdir=DIR_MODELS if os.path.isdir(DIR_MODELS) else None,
                                       filetypes=[("Modèles", "*.fbx *.blend"), ("Tous", "*.*")])
        if p:
            p = os.path.normpath(p)
            self._models[os.path.basename(p)] = p
            self.combo["values"] = list(self._models)
            self.v_model.set(os.path.basename(p))

    def _browse_blender(self):
        p = filedialog.askopenfilename(title="Sélectionner blender.exe",
                                       filetypes=[("Blender", "blender.exe;blender"), ("Tous", "*.*")])
        if p:
            self.v_exe.set(p)

    def _mode_changed(self):
        model = self.v_mode.get() == "model"
        mannequin = self.v_mode.get() == "mannequin"
        self.combo.configure(state="readonly" if model else "disabled")
        for b in (self.btn_browse, self.btn_refresh):
            b.configure(state="normal" if model else "disabled")
        self.chk_noscale.configure(state="normal" if model else "disabled")
        self.cam_entry.configure(state="normal" if mannequin else "disabled")
        self.btn_run.configure(text="▶ Exporter en BVH" if self.v_mode.get() == "bvh" else "▶ Générer le modèle animé")
        self.v_lift.set("0.05" if model else "")        # mannequin : vide = valeur par défaut du script ; BVH : vide = 0

    # ------------------------------------------------------------------ exécution
    def run(self):
        clean = self.ctx.get("clean")
        if not require_file(clean, "*_clean.npz (onglet 2)"):
            return
        for var, label in ((self.v_person, "Personne"), (self.v_lift, "Décalage vertical"), (self.v_cam, "Hauteur caméra"),
                           (self.v_hand, "Échelle mains"), (self.v_foot, "Échelle pieds")):
            v = var.get().strip().replace(",", ".")
            if v:
                try:
                    float(v)
                except ValueError:
                    messagebox.showwarning("Valeur invalide", f"« {label} » doit être un nombre (reçu : {v!r}).")
                    return
        if self.v_mode.get() == "bvh":                      # export BVH : script numpy autonome, sans Blender
            args = [clean]
            person, lift = self.v_person.get().strip(), self.v_lift.get().strip().replace(",", ".")
            if person:
                args += ["--person", person]
            if lift:
                args += ["--lift", lift]
            self.ctx.runner.launch("export_bvh.py", args)
            return
        args = [clean]
        exe = self.v_exe.get().strip()
        if os.path.isfile(exe):
            args += ["--blender", exe]
        person, lift = self.v_person.get().strip(), self.v_lift.get().strip().replace(",", ".")
        if person:
            args += ["--person", person]
        if lift:
            args += ["--lift", lift]
        if self.v_fbx.get():
            args.append("--fbx")
        if self.v_glb.get():
            args.append("--glb")

        if self.v_mode.get() == "model":
            model = self._models.get(self.v_model.get(), "")
            if not require_file(model, "modèle .fbx / .blend"):
                return
            args += ["--model", os.path.abspath(model)]
            if self.v_noscale.get():
                args.append("--no-scale")
            for var, flag in ((self.v_hand, "--hand-scale"), (self.v_foot, "--foot-scale")):
                v = var.get().strip().replace(",", ".")
                if v and abs(float(v) - 1.0) > 1e-6:
                    args += [flag, v]
            self.ctx.runner.launch("make_model.py", args)
        else:
            cam = self.v_cam.get().strip().replace(",", ".")
            if cam:
                args += ["--camera-height", cam]
            self.ctx.runner.launch("make_blend.py", args)
