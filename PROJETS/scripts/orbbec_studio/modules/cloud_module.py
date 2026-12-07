r"""Onglet 3 : séquence de nuages de points (cloud_3d_*.npz) -> animation 3D de petits objets (.glb).

Lance make_cloud.py (lanceur) -> modeles3d\cloud_builder.py. Sorties : exports\glb\, exports\fbx\, exports\blend\
(les options choisies figurent dans le nom du fichier). .fbx et .blend sont construits par Blender.
"""
import os
import re
import shutil
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from ..module import Module
from ..paths import DIR_CAPTURES_NPX, DIR_EXPORTS_BLEND, DIR_EXPORTS_FBX, DIR_EXPORTS_GLB, find_blender_executable, \
    find_latest_file, open_path_in_os
from ..scroll import ScrollArea
from ..theme import (BTN_BLUE, BTN_GREEN, BTN_GREY, C_TEXT_MUTED, StudioButton, make_card, make_check, make_entry,
                     make_label, make_radio, make_row)
from ..widgets import FilePicker, require_file


class CloudModule(Module):
    title = "4. Point Cloud (.obj / .glb / .fbx)"

    def build(self, parent):
        self.scroll = ScrollArea(parent, parent["bg"])          # contenu plus haut que la fenêtre : défilement
        box = tk.Frame(self.scroll.inner, bg=parent["bg"], padx=10, pady=8)
        box.pack(fill=tk.BOTH, expand=True)

        # -- fichier + actions (visibles sans défiler)
        c = make_card(box, "Nuage de points (.npz)", "captures\\npx\\", pady=(0, 6))
        self.picker = FilePicker(c, self.ctx, "seq", DIR_CAPTURES_NPX, "cloud_3d_*.npz",
                                 filetypes=[("Nuages NPZ", "*.npz"), ("Tous", "*.*")])
        self.picker.pack(fill=tk.X, pady=(2, 4))
        make_label(c, "Fichier produit par l'onglet 2 (carte 2B). Chaque point devient un petit cube ou une petite "
                      "sphère ; l'animation affiche une trame à la fois. Formats au choix plus bas (.glb, .fbx, .blend).",
                   dim=True, justify=tk.LEFT, wraplength=880, anchor="w").pack(fill=tk.X)
        r = make_row(c)
        StudioButton(r, "▶ Générer l'animation", self.run, color=BTN_BLUE).pack(side=tk.LEFT, padx=(0, 10))
        StudioButton(r, "Estimer la taille", self.estimate, color=BTN_GREY).pack(side=tk.LEFT, padx=(0, 18))
        StudioButton(r, "Ouvrir le dernier export", self.open_last, color=BTN_GREEN).pack(side=tk.LEFT, padx=(0, 6))
        for text, folder in ((".glb", DIR_EXPORTS_GLB), (".fbx", DIR_EXPORTS_FBX), (".blend", DIR_EXPORTS_BLEND)):
            StudioButton(r, f"Dossier {text}", lambda f=folder: open_path_in_os(f), color=BTN_GREY).pack(side=tk.LEFT, padx=(0, 4))

        # -- formats
        o = make_card(box, "Formats d'export", "--glb / --fbx / --blend")
        self.v_glb, self.v_fbx, self.v_blend = tk.BooleanVar(value=True), tk.BooleanVar(value=False), tk.BooleanVar(value=False)
        self.v_target, self.v_fps = tk.StringVar(value="generic"), tk.StringVar(value="30")
        self.v_exe = tk.StringVar(value=find_blender_executable())
        r = make_row(o)
        make_check(r, ".glb (sans Blender)", self.v_glb).pack(side=tk.LEFT, padx=(0, 14))
        make_check(r, ".fbx (Blender)", self.v_fbx).pack(side=tk.LEFT, padx=(0, 14))
        make_check(r, ".blend (Blender)", self.v_blend).pack(side=tk.LEFT, padx=(0, 24))
        make_label(r, "Logiciel cible .fbx :").pack(side=tk.LEFT)
        ttk.Combobox(r, textvariable=self.v_target, state="readonly", width=14,
                     values=["generic", "unity", "unreal", "touchdesigner"]).pack(side=tk.LEFT, padx=(4, 14))
        make_label(r, "Images/s :").pack(side=tk.LEFT)
        make_entry(r, self.v_fps, width=4).pack(side=tk.LEFT, padx=(4, 0))
        r = make_row(o)
        make_label(r, "blender.exe :").pack(side=tk.LEFT)
        make_entry(r, self.v_exe, width=60).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=6)
        StudioButton(r, "Détecter", lambda: self.v_exe.set(find_blender_executable()), color=BTN_GREY).pack(side=tk.LEFT, padx=(0, 6))
        StudioButton(r, "Parcourir...", self._browse_blender, color=BTN_GREY).pack(side=tk.LEFT)
        make_label(o, "Le .fbx pèse environ 7 fois le .glb (normales et couleurs écrites par sommet de face) : utilisez un "
                      "ratio faible (0,03 à 0,1). L'animation FBX est une échelle 0 / 1 par objet, échantillonnée à « Images/s » ; "
                      "elle est lue par Blender, Unity et TouchDesigner ; Unreal n'importe pas l'animation d'objets statiques "
                      "(préférer Alembic : à venir). Le logiciel cible n'ajuste que l'échelle : à valider chez vous.",
                   dim=True, justify=tk.LEFT, wraplength=880, anchor="w").pack(fill=tk.X)

        # -- forme
        f = make_card(box, "Forme des objets", "--shape / --size / --detail")
        self.v_shape, self.v_size, self.v_detail = tk.StringVar(value="cube"), tk.StringVar(value="0"), tk.StringVar(value="0")
        r = make_row(f)
        make_radio(r, "Cube (8 sommets)", self.v_shape, "cube").pack(side=tk.LEFT, padx=(0, 14))
        make_radio(r, "Sphère (icosphère)", self.v_shape, "sphere").pack(side=tk.LEFT, padx=(0, 24))
        make_label(r, "Taille (mm) :").pack(side=tk.LEFT)
        make_entry(r, self.v_size, width=6).pack(side=tk.LEFT, padx=(4, 4))
        make_label(r, "0 = automatique", dim=True).pack(side=tk.LEFT, padx=(0, 24))
        make_label(r, "Détail sphère :").pack(side=tk.LEFT)
        ttk.Combobox(r, textvariable=self.v_detail, state="readonly", width=3, values=["0", "1", "2"]
                     ).pack(side=tk.LEFT, padx=(4, 4))
        make_label(r, "0 = 12 sommets, 1 = 42, 2 = 162 (fichier plus lourd)", dim=True).pack(side=tk.LEFT)

        # -- densité et temps
        d = make_card(box, "Densité et durée", "--ratio / --frame-step")
        self.v_ratio, self.v_step, self.v_keep = tk.StringVar(value="0.25"), tk.StringVar(value="1"), tk.BooleanVar(value=False)
        r = make_row(d)
        make_label(r, "Ratio de points (0 à 1) :").pack(side=tk.LEFT)
        make_entry(r, self.v_ratio, width=6).pack(side=tk.LEFT, padx=(4, 4))
        make_label(r, "0,25 = environ un quart des points", dim=True).pack(side=tk.LEFT, padx=(0, 24))
        make_label(r, "1 trame sur :").pack(side=tk.LEFT)
        make_entry(r, self.v_step, width=4).pack(side=tk.LEFT, padx=(4, 24))
        make_check(r, "Garder le temps mort (début / fin sans personne)", self.v_keep).pack(side=tk.LEFT)
        make_label(d, "La taille du fichier croît avec le nombre de points, de sommets par objet et de trames : "
                      "« Estimer la taille » l'affiche dans la console sans rien écrire.",
                   dim=True, justify=tk.LEFT, wraplength=880, anchor="w").pack(fill=tk.X)

        # -- couleur
        k = make_card(box, "Couleur", "--color / --tint / --unlit")
        self.v_color, self.v_tint, self.v_unlit = tk.StringVar(value="mono"), tk.StringVar(value="#e6e6e6"), tk.BooleanVar(value=False)
        r = make_row(k)
        make_radio(r, "Monochrome", self.v_color, "mono").pack(side=tk.LEFT, padx=(0, 6))
        make_entry(r, self.v_tint, width=9).pack(side=tk.LEFT, padx=(0, 18))
        make_radio(r, "Gris selon la profondeur", self.v_color, "gray-depth").pack(side=tk.LEFT, padx=(0, 14))
        make_radio(r, "Gris selon la hauteur", self.v_color, "gray-height").pack(side=tk.LEFT, padx=(0, 14))
        rgb = make_radio(r, "Couleurs RVB (pas encore dans le .npz)", self.v_color, "rgb")
        rgb.pack(side=tk.LEFT)
        rgb.configure(state=tk.DISABLED, disabledforeground=C_TEXT_MUTED)
        r = make_row(k)
        make_check(r, ".glb : sans éclairage (unlit), couleurs d'origine sans ombrage", self.v_unlit).pack(side=tk.LEFT)

        # -- position
        p = make_card(box, "Position dans la scène", "--center / --ground / --camera-height")
        self.v_center, self.v_ground, self.v_cam = tk.BooleanVar(value=True), tk.BooleanVar(value=True), tk.StringVar(value="")
        r = make_row(p)
        make_check(r, "Recentrer le sujet (X et Z)", self.v_center).pack(side=tk.LEFT, padx=(0, 14))
        make_check(r, "Poser au sol (Y = 0)", self.v_ground).pack(side=tk.LEFT, padx=(0, 24))
        make_label(r, "Hauteur caméra (m) :").pack(side=tk.LEFT)
        make_entry(r, self.v_cam, width=6).pack(side=tk.LEFT, padx=(4, 4))
        make_label(r, "vide = point le plus bas du nuage", dim=True).pack(side=tk.LEFT)
        make_label(p, "Si les pieds sortent du cadre, le point le plus bas n'est pas le sol : renseignez la hauteur de la "
                      "caméra (celle trouvée par l'extraction du squelette). Repère de sortie glTF : mètres, Y vers le haut, "
                      "sujet face à +Z ; Blender, Unity, Unreal et TouchDesigner convertissent à l'import.",
                   dim=True, justify=tk.LEFT, wraplength=880, anchor="w").pack(fill=tk.X)
        make_label(box, "OBJ (maillage statique) : à venir.", dim=True, anchor="w").pack(fill=tk.X, pady=(4, 0))

    def on_show(self):
        self.scroll.enable_wheel()
        self.picker.refresh()

    def on_hide(self):
        self.scroll.disable_wheel()

    # ------------------------------------------------------------------ commande
    @staticmethod
    def _num(text: str, label: str, lo=None, hi=None, integer=False, allow_empty=False):
        """Nombre avec virgule décimale acceptée ; renvoie son texte, '' si vide autorisé, None si invalide."""
        t = text.strip()
        if not t and allow_empty:
            return ""
        try:
            v = float(t.replace(",", "."))
            if integer and v != int(v):
                raise ValueError
        except ValueError:
            messagebox.showwarning("Valeur invalide", f"{label} : « {t} » n'est pas un nombre{' entier' if integer else ''}.")
            return None
        if (lo is not None and v < lo) or (hi is not None and v > hi):
            messagebox.showwarning("Valeur invalide", f"{label} : valeur hors limites.")
            return None
        return str(int(v)) if integer else f"{v:g}"

    def _args(self, dry_run: bool):
        npz = self.ctx.get("seq")
        if not require_file(npz, "nuage cloud_3d_*.npz (onglet 2, carte 2B)"):
            return None
        ratio = self._num(self.v_ratio.get(), "Ratio", 0.01, 1)
        step = self._num(self.v_step.get(), "1 trame sur", 1, integer=True)
        size = self._num(self.v_size.get(), "Taille (mm)", 0, allow_empty=True)
        cam = self._num(self.v_cam.get(), "Hauteur caméra", 0, allow_empty=True)
        if None in (ratio, step, size, cam):
            return None
        tint = self.v_tint.get().strip()
        if not re.fullmatch(r"#?([0-9a-fA-F]{3}|[0-9a-fA-F]{6})", tint):
            messagebox.showwarning("Valeur invalide", "Couleur monochrome : format #RRGGBB attendu (ex. #e6e6e6).")
            return None
        if not (self.v_glb.get() or self.v_fbx.get() or self.v_blend.get()):
            messagebox.showwarning("Format requis", "Cochez au moins un format d'export (.glb, .fbx ou .blend).")
            return None
        fps = self._num(self.v_fps.get(), "Images/s", 1, 240, integer=True)
        if fps is None:
            return None
        args = [npz, "--shape", self.v_shape.get(), "--ratio", ratio, "--frame-step", step,
                "--color", self.v_color.get(), "--tint", tint if tint.startswith("#") else "#" + tint,
                "--center", "xz" if self.v_center.get() else "none"]
        if self.v_shape.get() == "sphere":
            args += ["--detail", self.v_detail.get()]
        if size and float(size) > 0:
            args += ["--size", size]
        if self.v_unlit.get():
            args.append("--unlit")
        if self.v_keep.get():
            args.append("--keep-empty")
        if not self.v_ground.get():
            args += ["--ground", "none"]
        elif cam:
            args += ["--camera-height", cam]                   # --ground auto -> camera
        for var, flag in ((self.v_glb, "--glb"), (self.v_fbx, "--fbx"), (self.v_blend, "--blend")):
            if var.get():
                args.append(flag)
        if self.v_fbx.get() or self.v_blend.get():
            exe = self.v_exe.get().strip()
            if not dry_run and not (exe and (os.path.isfile(exe) or shutil.which(exe))):
                messagebox.showwarning("Blender introuvable", "Indiquez blender.exe (bouton « Parcourir... ») pour .fbx / .blend.")
                return None
            args += ["--blender", exe, "--fps", fps, "--target", self.v_target.get()]
        if dry_run:
            args.append("--dry-run")
        return args

    def run(self):
        args = self._args(dry_run=False)
        if args:
            self.ctx.runner.launch("make_cloud.py", args)

    def estimate(self):
        args = self._args(dry_run=True)
        if args:
            self.ctx.runner.launch("make_cloud.py", args)

    def _browse_blender(self):
        opts = {"initialdir": r"C:\Program Files\Blender Foundation"} if os.path.isdir(r"C:\Program Files\Blender Foundation") else {}
        path = filedialog.askopenfilename(title="Sélectionner blender.exe", filetypes=[("Blender", "blender.exe"),
                                          ("Exécutables", "*.exe"), ("Tous", "*.*")], **opts)
        if path:
            self.v_exe.set(os.path.normpath(path))

    def open_last(self):
        """Ouvre l'export le plus récent parmi .glb, .fbx et .blend."""
        cands = [f for f in (find_latest_file(DIR_EXPORTS_GLB, "*.glb"), find_latest_file(DIR_EXPORTS_FBX, "*cloud_3d*.fbx"),
                             find_latest_file(DIR_EXPORTS_BLEND, "*cloud_3d*.blend")) if f]
        if cands:
            open_path_in_os(max(cands, key=os.path.getmtime))
        else:
            messagebox.showinfo("Aucun export", "Aucun export de nuage de points trouvé pour l'instant.")
