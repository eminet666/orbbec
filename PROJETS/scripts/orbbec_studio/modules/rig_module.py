r"""Onglet 4 : squelette 3D nettoyé (.npz) -> mouvement sur un modèle (Blender en arrière-plan).

- Mannequin par défaut : make_blend.py  <npz> [--blender EXE]            -> .blend
- Modèle personnalisé  : make_model.py  <npz> --model <fichier .fbx / .blend> [--lift m] [--person i]
                         [--no-scale] [--fbx] [--glb] [--blender EXE]   -> .blend (+ .fbx / .glb au choix)

Les modèles se rangent dans  <PROJETS>\assets\3Dmodels\  (Y_Bot.fbx, lowpoly_character.blend...).
"""
import os
import shutil
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from ..module import Module
from ..paths import DIR_CAPTURES_NPX, PROJETS_DIR, find_blender_executable, list_files
from ..theme import (BTN_BLUE, BTN_GREY, C_BG_INPUT, C_TEXT_MUTED, StudioButton, make_card, make_check,
                     make_entry, make_label, make_radio, make_row)
from ..scroll import ScrollArea
from ..widgets import FilePicker, require_file

DIR_MODELS = os.path.join(PROJETS_DIR, "assets", "3Dmodels")
MODEL_PATTERNS = ("*.fbx", "*.blend")
BLENDER_DEFAULT_DIR = r"C:\Program Files\Blender Foundation"


class RigModule(Module):
    title = "4. Models 3D Rig (.blend / .fbx / .glb)"

    def build(self, parent):
        self.scroll = ScrollArea(parent, parent["bg"])          # contenu plus haut que la fenêtre : défilement
        box = tk.Frame(self.scroll.inner, bg=parent["bg"], padx=10, pady=8)
        box.pack(fill=tk.BOTH, expand=True)

        # -- squelette
        c = make_card(box, "Squelette 3D (.npz)", "captures\\npx\\", pady=(0, 6))
        self.skel_picker = FilePicker(c, self.ctx, "skel", DIR_CAPTURES_NPX, "skeleton_3d_*.npz",
                                      filetypes=[("Squelette NPZ", "*.npz"), ("Tous", "*.*")])
        self.skel_picker.pack(fill=tk.X, pady=(2, 4))
        make_label(c, "Prenez de préférence le squelette nettoyé (_clean) produit par l'onglet 2.",
                   dim=True, anchor="w").pack(fill=tk.X)
        StudioButton(make_row(c), "▶ Générer le modèle animé", self.run, color=BTN_BLUE).pack(side=tk.LEFT)

        # -- modèle
        m = make_card(box, "Modèle à animer", "assets\\3Dmodels\\")
        self.v_mode = tk.StringVar(value="default")
        self._models: dict[str, str] = {}
        self.v_model = tk.StringVar()
        r = make_row(m)
        make_radio(r, "Mannequin par défaut (make_blend.py → scène .blend)", self.v_mode, "default",
                   self._mode_changed).pack(side=tk.LEFT)
        r = make_row(m)
        make_radio(r, "Modèle personnalisé (make_model.py) :", self.v_mode, "custom",
                   self._mode_changed).pack(side=tk.LEFT, padx=(0, 8))
        self.combo = ttk.Combobox(r, textvariable=self.v_model, state="readonly", width=40)
        self.combo.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 8))
        self.btn_browse = StudioButton(r, "Parcourir...", self._browse_model, color=BTN_GREY)
        self.btn_browse.pack(side=tk.LEFT, padx=(0, 6))
        self.btn_refresh = StudioButton(r, "↻ Actualiser", self._refresh_models, color=BTN_GREY)
        self.btn_refresh.pack(side=tk.LEFT)

        self.v_lift = tk.StringVar(value="0.05")
        r = make_row(m)
        make_label(r, "Correction hauteur caméra (--lift, m) :").pack(side=tk.LEFT)
        self.ent_lift = make_entry(r, self.v_lift, width=6)
        self.ent_lift.configure(disabledbackground=C_BG_INPUT, disabledforeground=C_TEXT_MUTED)
        self.ent_lift.pack(side=tk.LEFT, padx=(4, 8))
        make_label(r, "0,05 = valeur utilisée avec Y_Bot ; vide = aucune correction", dim=True).pack(side=tk.LEFT)
        # exports et options propres à make_model.py (make_blend.py ne produit que le .blend)
        self.v_fbx, self.v_glb, self.v_noscale = (tk.BooleanVar(value=False) for _ in range(3))
        self.v_person = tk.StringVar(value="")
        r = make_row(m)
        make_label(r, "Exports :").pack(side=tk.LEFT, padx=(0, 8))
        make_label(r, ".blend (toujours)", dim=True).pack(side=tk.LEFT, padx=(0, 10))
        self.chk_fbx = make_check(r, ".fbx (--fbx)", self.v_fbx)
        self.chk_fbx.pack(side=tk.LEFT, padx=(0, 10))
        self.chk_glb = make_check(r, ".glb (--glb)", self.v_glb)
        self.chk_glb.pack(side=tk.LEFT, padx=(0, 18))
        make_label(r, "Personne n° (--person) :").pack(side=tk.LEFT)
        self.ent_person = make_entry(r, self.v_person, width=4)
        self.ent_person.configure(disabledbackground=C_BG_INPUT, disabledforeground=C_TEXT_MUTED)
        self.ent_person.pack(side=tk.LEFT, padx=(4, 14))
        self.chk_noscale = make_check(r, "Sans mise à l'échelle (--no-scale)", self.v_noscale)
        self.chk_noscale.pack(side=tk.LEFT)
        make_label(m, "Les membres reprennent les directions du danseur ; le tronc garde la posture du modèle "
                      "plus l'écart mesuré. Rig Mixamo par défaut. Déposez vos modèles .fbx / .blend dans "
                      "assets\\3Dmodels\\ puis « Actualiser ». Le mannequin par défaut ne produit que le .blend ; "
                      "« Personne n° » : 0, 1... (vide = défaut du script).",
                   dim=True, justify=tk.LEFT, wraplength=880, anchor="w").pack(fill=tk.X, pady=(2, 0))

        # -- blender
        b = make_card(box, "Blender", "mode silencieux (--background)")
        self.v_exe = tk.StringVar(value=find_blender_executable())
        r = make_row(b)
        make_label(r, "blender.exe :").pack(side=tk.LEFT)
        make_entry(r, self.v_exe, width=60).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=6)
        StudioButton(r, "Détecter", self._detect_blender, color=BTN_GREY).pack(side=tk.LEFT, padx=(0, 6))
        StudioButton(r, "Parcourir...", self._browse_blender, color=BTN_GREY).pack(side=tk.LEFT)
        self.lbl_blender = tk.Label(b, text="", bg=b["bg"], font=("Segoe UI", 9), anchor="w")
        self.lbl_blender.pack(fill=tk.X)
        self.v_exe.trace_add("write", lambda *_: self._check_blender())

        self._refresh_models()
        self._mode_changed()
        self._check_blender()

    def on_show(self):
        self.scroll.enable_wheel()
        self.skel_picker.refresh()
        self._refresh_models()

    def on_hide(self):
        self.scroll.disable_wheel()

    # ------------------------------------------------------------------ modèles
    def _refresh_models(self):
        scanned = {os.path.basename(p): p for pat in MODEL_PATTERNS for p in list_files(DIR_MODELS, pat)}
        extra = {n: p for n, p in self._models.items() if n not in scanned and os.path.isfile(p)}  # parcourus à la main
        merged = {**scanned, **extra}
        self._models = dict(sorted(merged.items(), key=lambda kv: kv[0].lower()))
        names = list(self._models)
        self.combo["values"] = names
        cur = self.v_model.get()
        if cur not in self._models:
            self.v_model.set("Y_Bot.fbx" if "Y_Bot.fbx" in self._models else (names[0] if names else ""))

    def _browse_model(self):
        p = filedialog.askopenfilename(title="Choisir un modèle 3D",
                                       initialdir=DIR_MODELS if os.path.isdir(DIR_MODELS) else PROJETS_DIR,
                                       filetypes=[("Modèles 3D", "*.fbx *.blend"), ("Tous", "*.*")])
        if p:
            p = os.path.normpath(p)
            self._models[os.path.basename(p)] = p
            self._refresh_models()
            self.v_model.set(os.path.basename(p))

    def _mode_changed(self):
        custom = self.v_mode.get() == "custom"
        self.combo.configure(state="readonly" if custom else "disabled")
        self.ent_lift.configure(state="normal" if custom else "disabled")
        self.ent_person.configure(state="normal" if custom else "disabled")
        for btn in (self.btn_browse, self.btn_refresh, self.chk_fbx, self.chk_glb, self.chk_noscale):
            btn.configure(state=tk.NORMAL if custom else tk.DISABLED)

    # ------------------------------------------------------------------ blender
    @staticmethod
    def _blender_ok(path: str) -> bool:
        return bool(path) and (os.path.isfile(path) or shutil.which(path) is not None)

    def _check_blender(self):
        if self._blender_ok(self.v_exe.get().strip()):
            self.lbl_blender.configure(text="✔ Blender trouvé", fg="#34d399")
        else:
            self.lbl_blender.configure(text="⚠ Blender introuvable : « Parcourir... » pour choisir blender.exe",
                                       fg="#f59e0b")

    def _detect_blender(self):
        self.v_exe.set(find_blender_executable())

    def _browse_blender(self):
        opts = {"initialdir": BLENDER_DEFAULT_DIR} if os.path.isdir(BLENDER_DEFAULT_DIR) else {}
        p = filedialog.askopenfilename(title="Sélectionner blender.exe",
                                       filetypes=[("Blender", "blender.exe"), ("Exécutables", "*.exe"),
                                                  ("Tous", "*.*")], **opts)
        if p:
            self.v_exe.set(os.path.normpath(p))

    # ------------------------------------------------------------------ exécution
    def run(self):
        skel = self.ctx.get("skel")
        if not require_file(skel, "squelette skeleton_3d_*.npz"):
            return
        exe = self.v_exe.get().strip()
        if not self._blender_ok(exe):
            messagebox.showwarning("Blender introuvable",
                                   "Indiquez l'emplacement de blender.exe (bouton « Parcourir... »).")
            return
        if self.v_mode.get() == "default":
            self.ctx.runner.launch("make_blend.py", [skel, "--blender", exe])
            return
        model = self._models.get(self.v_model.get(), "")
        if not require_file(model, "modèle .fbx / .blend (dossier assets\\3Dmodels)"):
            return
        args = [skel, "--blender", exe, "--model", model]
        lift = self.v_lift.get().strip()
        if lift:
            try:
                args += ["--lift", f"{float(lift.replace(',', '.')):g}"]
            except ValueError:
                messagebox.showwarning("Valeur invalide", f"Correction hauteur caméra : « {lift} » n'est pas un nombre.")
                return
        person = self.v_person.get().strip()
        if person:
            if not person.isdigit():
                messagebox.showwarning("Valeur invalide", "Personne n° : entrez un entier (0, 1...).")
                return
            args += ["--person", person]
        if self.v_noscale.get():
            args.append("--no-scale")
        if self.v_fbx.get():
            args.append("--fbx")
        if self.v_glb.get():
            args.append("--glb")
        self.ctx.runner.launch("make_model.py", args)
