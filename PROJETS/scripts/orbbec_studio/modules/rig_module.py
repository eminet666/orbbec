"""Onglet 3 : squelette nettoyé (.npz) -> .blend animé (mannequin ou modèle .fbx/.blend), via Blender en arrière-plan ; export BVH.

Mannequin : make_blend.py (npz_to_blend.py).  Modèle : make_model.py (npz_to_model.py, rig Mixamo par défaut).
Outils modèle : modeles3d\\check_model.py (diagnostic), modeles3d\\correct_model.py (normalisation Mixamo).  BVH : export_bvh.py.
Écrit dans le contexte : clé « bvh » (dernier .bvh exporté).
"""
import os
import subprocess
import sys
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from ..module import Module
from ..paths import (DIR_CAPTURES_NPX, DIR_EXPORTS_BLEND, DIR_EXPORTS_BVH, DIR_MODELS, find_blender_executable,
                     list_files, open_path_in_os)
from ..theme import (BTN_BLUE, BTN_GREEN, BTN_GREY, StudioButton, labeled_entry, make_card, make_check, make_entry,
                     make_label, make_radio, make_row)
from ..widgets import FilePicker, require_file


class _Tip:
    """Bulle d'aide au survol (locale à l'onglet : theme.py / widgets.py sont partagés). `text` : chaîne ou fonction sans argument.
    Les liaisons sont ajoutées (add="+") : l'effet de survol des StudioButton est conservé."""

    def __init__(self, widget, text, delay=450):
        self.w, self.text, self.delay, self.tw, self.job = widget, text, delay, None, None
        widget.bind("<Enter>", self._enter, add="+")
        widget.bind("<Leave>", self._leave, add="+")
        widget.bind("<ButtonPress>", self._leave, add="+")

    def _enter(self, _event=None):
        self._cancel()
        self.job = self.w.after(self.delay, self._show)

    def _show(self):
        self.job = None
        if self.tw is not None:
            return
        text = self.text() if callable(self.text) else self.text
        x, y = self.w.winfo_rootx() + 12, self.w.winfo_rooty() + self.w.winfo_height() + 4
        self.tw = tw = tk.Toplevel(self.w)
        tw.wm_overrideredirect(True)
        tw.wm_geometry(f"+{x}+{y}")
        tk.Label(tw, text=text, justify=tk.LEFT, wraplength=420, bg="#0f172a", fg="#f1f5f9", relief=tk.SOLID, bd=1,
                 padx=8, pady=5, font=("Segoe UI", 9)).pack()

    def _leave(self, _event=None):
        self._cancel()
        if self.tw is not None:
            self.tw.destroy()
            self.tw = None

    def _cancel(self):
        if self.job is not None:
            self.w.after_cancel(self.job)
            self.job = None


TIPS = {
    "exe": "Chemin de blender.exe. Blender tourne en arrière-plan (sans fenêtre) pour construire le modèle animé, et en fenêtre pour "
           "« Ouvrir dans Blender ». Inutile pour l'export BVH.",
    "mode_model": "Transfère le mouvement sur un modèle riggé au format Mixamo (.fbx ou .blend). Les membres reprennent les directions "
                  "du danseur, la taille du modèle est conservée. Produit un .blend (+ .fbx / .glb en option).",
    "mode_mannequin": "Anime un mannequin simple généré aux proportions mesurées sur le danseur (gauche bleu, droite orange). "
                      "Sans modèle : pratique pour contrôler la capture.",
    "mode_bvh": "Écrit uniquement le mouvement : un fichier .bvh dans exports\\bvh, sans Blender. Squelette aux longueurs d'os du danseur, "
                "pour d'autres logiciels de mocap.",
    "combo": "Modèles trouvés dans assets\\3Dmodels (.fbx / .blend). Un rig Rigify perso : le vérifier, puis le normaliser (boutons ci-dessous).",
    "browse": "Choisir un modèle situé ailleurs.",
    "refresh": "Relire le dossier assets\\3Dmodels.",
    "person": "Numéro de la personne à animer (0 = la première) quand le squelette contient plusieurs corps. (--person)",
    "lift": "Relève toute la scène de ce montant, en mètres, pour recaler les pieds sur le sol. 0.05 = 5 cm (valeur utilisée avec Y_Bot). "
            "Vide = aucune correction. (--lift)",
    "cam": "Mannequin seulement : hauteur de l'objectif en mètres. Vide = valeur enregistrée dans le .npz. À renseigner si les pieds "
           "sortaient du cadre. (--camera-height)",
    "fbx": "Écrit aussi un .fbx dans exports\\fbx (Unity, Unreal, TouchDesigner). Le .blend est toujours produit. (--fbx)",
    "glb": "Écrit aussi un .glb dans exports\\glb. Le .blend est toujours produit. (--glb)",
    "adv": "Réglages rarement nécessaires. Les valeurs modifiées restent appliquées même repliées (le bouton l'indique).",
    "noscale": "Par défaut, les déplacements du bassin sont mis à l'échelle de la taille du modèle (jambe du modèle / jambe du danseur). "
               "Cochée : on garde la taille du danseur (le modèle peut glisser si les tailles diffèrent). (--no-scale)",
    "hand": "Multiplie la taille des mains du modèle (souvent trop grosses sur les personnages stylisés). 1.0 = inchangé, "
            "0.8 = 20 % plus petites. (--hand-scale)",
    "foot": "Idem pour les pieds : 1.0 = inchangé, 0.8 = 20 % plus petits. (--foot-scale)",
    "level": "Corrige l'inclinaison avant-arrière du haut du corps mesurée sur le clip (caméra légèrement penchée). "
             "La console indique l'inclinaison avant / après.",
    "pitch": "Degrés d'inclinaison avant à retirer. Vide = automatique (médiane du clip). Exemple : 5 pour redresser de 5°.",
    "check": "Diagnostic en lecture seule du modèle choisi : profil d'os reconnu, T-pose, orientation, échelle, maillage lié à "
             "l'armature, accessoires. Ne modifie aucun fichier.",
    "norm": "Convertit un rig Rigify généré (os DEF-*) en convention Mixamo (mixamorig:*). Écrit <nom>_mixamo.blend dans assets\\3Dmodels ; "
            "l'original n'est jamais modifié.",
}


class RigModule(Module):
    title = "3. Models 3D Rig (.blend / .fbx / .glb)"

    def _tip(self, widget, key_or_text):
        _Tip(widget, TIPS.get(key_or_text, key_or_text))
        return widget

    def _labeled(self, row, text, var, width, tip):
        """labeled_entry + bulle d'aide sur l'étiquette et le champ."""
        labeled_entry(row, text, var, width)
        for w in row.winfo_children()[-2:]:
            self._tip(w, tip)

    def build(self, parent):
        self._last_blend = None
        box = tk.Frame(parent, bg=parent["bg"], padx=10, pady=8)
        box.pack(fill=tk.BOTH, expand=True)

        c = make_card(box, "Squelette nettoyé (_clean.npz)", "issu de l'onglet 2")
        FilePicker(c, self.ctx, "clean", DIR_CAPTURES_NPX, "*_clean.npz",
                   filetypes=[("Squelette nettoyé", "*_clean.npz"), ("Tous", "*.*")]).pack(fill=tk.X, pady=(2, 6))
        self.v_exe = tk.StringVar(value=find_blender_executable())
        r = make_row(c)
        self._tip(make_label(r, "Moteur Blender :"), "exe").pack(side=tk.LEFT)
        self._tip(make_entry(r, self.v_exe, width=60), "exe").pack(side=tk.LEFT, fill=tk.X, expand=True, padx=6)
        StudioButton(r, "Parcourir...", self._browse_blender, color=BTN_GREY).pack(side=tk.LEFT)

        m = make_card(box, "Cible", "make_model.py / make_blend.py")
        self.v_mode = tk.StringVar(value="model")
        r = make_row(m)
        self._tip(make_radio(r, "Modèle (.fbx / .blend, rig Mixamo)", self.v_mode, "model", self._mode_changed), "mode_model").pack(side=tk.LEFT, padx=(0, 16))
        self._tip(make_radio(r, "Mannequin (sans modèle)", self.v_mode, "mannequin", self._mode_changed), "mode_mannequin").pack(side=tk.LEFT, padx=(0, 16))
        self._tip(make_radio(r, "Export BVH (sans Blender)", self.v_mode, "bvh", self._mode_changed), "mode_bvh").pack(side=tk.LEFT)
        self.v_model = tk.StringVar()
        self._models: dict[str, str] = {}
        r = make_row(m)
        make_label(r, "Modèle :").pack(side=tk.LEFT)
        self.combo = ttk.Combobox(r, textvariable=self.v_model, state="readonly", width=50)
        self.combo.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=6)
        self._tip(self.combo, "combo")
        self.btn_browse = StudioButton(r, "Parcourir...", self._browse_model, color=BTN_GREY)
        self.btn_browse.pack(side=tk.LEFT, padx=(0, 6))
        self._tip(self.btn_browse, "browse")
        self.btn_refresh = StudioButton(r, "↻", self._refresh_models, color=BTN_GREY)
        self.btn_refresh.pack(side=tk.LEFT)
        self._tip(self.btn_refresh, "refresh")

        o = make_card(box, "Options")
        self.v_person, self.v_lift, self.v_cam = tk.StringVar(value="0"), tk.StringVar(value="0.05"), tk.StringVar()
        self.v_noscale = tk.BooleanVar(value=False)
        self.v_hand, self.v_foot = tk.StringVar(value="1.0"), tk.StringVar(value="1.0")
        self.v_level, self.v_pitch = tk.BooleanVar(value=False), tk.StringVar()
        self.v_fbx, self.v_glb = tk.BooleanVar(value=False), tk.BooleanVar(value=False)
        r = make_row(o)
        self._labeled(r, "Personne (--person) :", self.v_person, 4, "person")
        self._labeled(r, "Décalage vertical (--lift, m) :", self.v_lift, 6, "lift")
        self.cam_entry = make_entry(r, self.v_cam, 6)
        self._tip(make_label(r, "Hauteur caméra (mannequin) :"), "cam").pack(side=tk.LEFT)
        self.cam_entry.pack(side=tk.LEFT, padx=(4, 14))
        self._tip(self.cam_entry, "cam")
        r = make_row(o)
        make_label(r, "Exports en plus du .blend :").pack(side=tk.LEFT, padx=(0, 8))
        self._tip(make_check(r, ".fbx (--fbx)", self.v_fbx), "fbx").pack(side=tk.LEFT, padx=(0, 10))
        self._tip(make_check(r, ".glb (--glb)", self.v_glb), "glb").pack(side=tk.LEFT)
        # options avancées : repliées par défaut (leurs valeurs restent appliquées même repliées ; le bouton signale « modifiées »)
        self.row_adv = make_row(o)
        self.btn_adv = StudioButton(self.row_adv, "▸ Options avancées", self._toggle_adv, color=BTN_GREY)
        self.btn_adv.pack(side=tk.LEFT)
        self._tip(self.btn_adv, "adv")
        self.adv = tk.Frame(o, bg=o["bg"])
        r = make_row(self.adv)
        self.chk_noscale = make_check(r, "Sans mise à l'échelle (--no-scale)", self.v_noscale)
        self.chk_noscale.pack(side=tk.LEFT)
        self._tip(self.chk_noscale, "noscale")
        r = make_row(self.adv)
        self._labeled(r, "Échelle mains (--hand-scale) :", self.v_hand, 5, "hand")
        self._labeled(r, "Échelle pieds (--foot-scale) :", self.v_foot, 5, "foot")
        make_label(r, "(modèle seulement ; 1.0 = inchangé, essayez 0.8)", dim=True).pack(side=tk.LEFT)
        r = make_row(self.adv)
        self._tip(make_check(r, "Redresser le haut du corps (inclinaison avant-arrière)", self.v_level), "level").pack(side=tk.LEFT, padx=(0, 10))
        self._labeled(r, "Valeur (°, vide = auto) :", self.v_pitch, 5, "pitch")
        for v in (self.v_noscale, self.v_level, self.v_hand, self.v_foot):
            v.trace_add("write", lambda *_: self._adv_label())
        r = make_row(o)
        self.btn_run = StudioButton(r, "▶ Générer le modèle animé", self.run, color=BTN_BLUE)
        self.btn_run.pack(side=tk.LEFT, padx=(0, 10))
        self._tip(self.btn_run, self._run_tip)
        self.btn_check = StudioButton(r, "Vérifier le modèle", self.check_model, color=BTN_GREY)
        self.btn_check.pack(side=tk.LEFT, padx=(0, 10))
        self._tip(self.btn_check, "check")
        self.btn_norm = StudioButton(r, "Normaliser (Mixamo)", self.normalize_model, color=BTN_BLUE)
        self.btn_norm.pack(side=tk.LEFT, padx=(0, 10))
        self._tip(self.btn_norm, "norm")
        self.btn_open = StudioButton(r, "Ouvrir dans Blender", self.open_result, color=BTN_GREEN)
        self.btn_open.pack(side=tk.LEFT)
        self._tip(self.btn_open, self._open_tip)

        self._refresh_models()
        self._mode_changed()

    # ------------------------------------------------------------------ bulles dépendant du mode
    def _run_tip(self):
        mode = self.v_mode.get()
        if mode == "bvh":
            return "Écrit le mouvement du squelette nettoyé en .bvh dans exports\\bvh (sans Blender). Le chemin est mémorisé pour les autres outils."
        if mode == "mannequin":
            return "Anime le mannequin avec le squelette nettoyé et écrit le .blend dans exports\\blend. Un seul traitement à la fois."
        return "Transfère le mouvement du squelette nettoyé sur le modèle choisi et écrit le .blend dans exports\\blend. Un seul traitement à la fois."

    def _open_tip(self):
        if self.v_mode.get() == "bvh":
            return "Ouvre le dossier exports\\bvh."
        return "Ouvre dans Blender le dernier .blend généré (sinon le plus récent d'exports\\blend) pour le vérifier. Espace = lecture de l'animation."

    # ------------------------------------------------------------------ options avancées repliables
    def _toggle_adv(self):
        if self.adv.winfo_manager():
            self.adv.pack_forget()
        else:
            self.adv.pack(fill=tk.X, after=self.row_adv)
        self._adv_label()

    def _adv_changed(self) -> bool:
        def off(var):
            try:
                return abs(float(var.get().strip().replace(",", ".")) - 1.0) > 1e-6
            except ValueError:
                return bool(var.get().strip())
        return bool(self.v_noscale.get() or self.v_level.get() or off(self.v_hand) or off(self.v_foot))

    def _adv_label(self):
        opened = bool(self.adv.winfo_manager())
        txt = ("▾ " if opened else "▸ ") + "Options avancées"
        if not opened and self._adv_changed():
            txt += " (modifiées)"
        self.btn_adv.configure(text=txt)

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
        mode = self.v_mode.get()
        model, mannequin = mode == "model", mode == "mannequin"
        self.combo.configure(state="readonly" if model else "disabled")
        for b in (self.btn_browse, self.btn_refresh):
            b.configure(state="normal" if model else "disabled")
        self.chk_noscale.configure(state="normal" if model else "disabled")
        self.btn_check.configure(state="normal" if model else "disabled")
        self.btn_norm.configure(state="normal" if model else "disabled")
        self.cam_entry.configure(state="normal" if mannequin else "disabled")
        self.btn_run.configure(text="▶ Exporter en BVH" if mode == "bvh" else "▶ Générer le modèle animé")
        self.btn_open.configure(text="Ouvrir exports\\bvh" if mode == "bvh" else "Ouvrir dans Blender")
        self.v_lift.set("0.05" if model else "")        # mannequin : vide = valeur par défaut du script ; BVH : vide = 0

    # ------------------------------------------------------------------ diagnostic du modèle (lecture seule)
    def check_model(self):
        if self.v_mode.get() != "model":                    # garde-fou : ne dépend pas de l'état grisé du bouton
            messagebox.showinfo("Vérifier le modèle", "Disponible uniquement en mode « Modèle ».")
            return
        model = self._models.get(self.v_model.get(), "")
        if not require_file(model, "modèle .fbx / .blend"):
            return
        args = [os.path.abspath(model)]
        exe = self.v_exe.get().strip()
        if os.path.isfile(exe):
            args += ["--blender", exe]
        self.ctx.runner.launch(os.path.join("modeles3d", "check_model.py"), args)

    # ------------------------------------------------------------------ normalisation Mixamo (rig Rigify généré -> mixamorig:*)
    def normalize_model(self):
        if self.v_mode.get() != "model":
            messagebox.showinfo("Normaliser", "Disponible uniquement en mode « Modèle ».")
            return
        model = self._models.get(self.v_model.get(), "")
        if not require_file(model, "modèle .fbx / .blend"):
            return
        out = os.path.join(DIR_MODELS, os.path.splitext(os.path.basename(model))[0] + "_mixamo.blend")
        args = [os.path.abspath(model), "--out", out]
        exe = self.v_exe.get().strip()
        if os.path.isfile(exe):
            args += ["--blender", exe]
        self.ctx.runner.launch(os.path.join("modeles3d", "correct_model.py"), args, on_success=lambda: self._select_model(out))

    def _select_model(self, path):
        """Après normalisation : relit assets\\3Dmodels et sélectionne le modèle produit (s'il a été écrit)."""
        self._refresh_models()
        if os.path.isfile(path):
            self._models[os.path.basename(path)] = path
            self.combo["values"] = list(self._models)
            self.v_model.set(os.path.basename(path))

    # ------------------------------------------------------------------ ouvrir le résultat
    def _log(self, text, tag=None):
        log = getattr(self.ctx.runner, "log", None)
        if callable(log):
            log(text, tag)

    def open_result(self):
        """Modes Modèle / Mannequin : ouvre dans Blender (fenêtre) le dernier .blend généré. Mode BVH : ouvre exports\\bvh."""
        if self.v_mode.get() == "bvh":
            open_path_in_os(DIR_EXPORTS_BVH)
            return
        path = self._last_blend if self._last_blend and os.path.isfile(self._last_blend) else None
        if path is None:                                    # repli : le .blend le plus récent d'exports\blend
            files = list_files(DIR_EXPORTS_BLEND, "*.blend")
            path = max(files, key=os.path.getmtime) if files else None
        if path is None:
            messagebox.showinfo("Ouvrir dans Blender", "Aucun .blend généré pour l'instant : lancez d'abord « Générer le modèle animé ».")
            return
        exe = self.v_exe.get().strip()
        if not os.path.isfile(exe):
            messagebox.showwarning("Blender introuvable", "Indiquez blender.exe dans « Moteur Blender » (bouton Parcourir...).")
            return
        flags = (getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)) if sys.platform.startswith("win") else 0
        try:
            subprocess.Popen([exe, os.path.abspath(path)], creationflags=flags, close_fds=True)
        except OSError as exc:
            messagebox.showerror("Blender", f"Lancement impossible : {exc}")
            return
        self._log(f"\n$ {exe} {path}\n", "cmd")

    # ------------------------------------------------------------------ exécution
    def run(self):
        clean = self.ctx.get("clean")
        if not require_file(clean, "*_clean.npz (onglet 2)"):
            return
        for var, label in ((self.v_person, "Personne"), (self.v_lift, "Décalage vertical"), (self.v_cam, "Hauteur caméra"),
                           (self.v_hand, "Échelle mains"), (self.v_foot, "Échelle pieds"),
                           (self.v_pitch, "Redressement")):
            v = var.get().strip().replace(",", ".")
            if v:
                try:
                    float(v)
                except ValueError:
                    messagebox.showwarning("Valeur invalide", f"« {label} » doit être un nombre (reçu : {v!r}).")
                    return
        level = (self.v_pitch.get().strip().replace(",", ".") or "auto") if self.v_level.get() else None
        stem = os.path.splitext(os.path.basename(clean))[0].replace("_clean", "")
        person, lift = self.v_person.get().strip(), self.v_lift.get().strip().replace(",", ".")
        if self.v_mode.get() == "bvh":                      # export BVH : script numpy autonome, sans Blender
            suffix = f"_p{person}" if person not in ("", "0") else ""
            out = os.path.join(DIR_EXPORTS_BVH, f"{stem}{suffix}.bvh")
            args = [clean, "-o", out]
            if level:
                args += ["--pitch", level]
            if person:
                args += ["--person", person]
            if lift:
                args += ["--lift", lift]
            self.ctx.runner.launch("export_bvh.py", args, on_success=lambda: self.ctx.set("bvh", out))
            return
        env = {"ORBBEC_PITCH": level or ""}                 # lu par rigmotion.prepare ; "" = aucune correction (neutralise une variable héritée)
        args = [clean]
        exe = self.v_exe.get().strip()
        if os.path.isfile(exe):
            args += ["--blender", exe]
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
            blend = os.path.join(DIR_EXPORTS_BLEND, f"{stem}_{os.path.splitext(os.path.basename(model))[0]}.blend")   # nom écrit par npz_to_model.py
            self.ctx.runner.launch("make_model.py", args, env=env, on_success=lambda: self._remember_blend(blend))
        else:
            cam = self.v_cam.get().strip().replace(",", ".")
            if cam:
                args += ["--camera-height", cam]
            blend = os.path.join(DIR_EXPORTS_BLEND, f"{stem}.blend")                                                   # nom écrit par npz_to_blend.py
            self.ctx.runner.launch("make_blend.py", args, env=env, on_success=lambda: self._remember_blend(blend))

    def _remember_blend(self, path):
        self._last_blend = path
