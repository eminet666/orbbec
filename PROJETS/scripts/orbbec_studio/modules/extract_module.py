r"""Onglet 2 : .bag -> squelette 3D brut -> squelette nettoyé -> verdict d'exploitabilité.

Chaîne : extract_skeleton.py -> check_capture.py (brut) -> clean_skeleton.py
Carte 2B : extract_cloud.py -> séquence de nuages de points (cloud_3d_*.npz), pour l'onglet 3.
Chaque étape peut être lancée seule, ou toute la chaîne d'un coup (arrêt à la première erreur :
ScriptRunner n'appelle le « on_success » que si le code retour est 0).

Les sorties reçoivent un nom explicite (-o) pour que l'étape suivante sache quoi lire :
    captures\npx\skeleton_3d_<bag>_<detecteur>.npz          (brut)
    captures\npx\skeleton_3d_<bag>_<detecteur>_clean.npz    (nettoyé)
"""
import os
import tkinter as tk
from tkinter import messagebox, ttk

from ..module import Module
from ..paths import DIR_CAPTURES_BAG, DIR_CAPTURES_NPX, find_latest_file
from ..theme import (BTN_BLUE, BTN_GREY, C_BG_INPUT, C_TEXT_MUTED, StudioButton, labeled_entry, make_card,
                     make_check, make_entry, make_label, make_radio, make_row)
from ..scroll import ScrollArea
from ..widgets import FilePicker, require_file

# YOLO + BoT-SORT n'est pas encore validé sur de vrais clips : grisé dans l'interface.
# Passer à True pour l'activer (le code de commande est déjà prêt).
YOLO_ENABLED = False


class ExtractModule(Module):
    title = "2. Data (.txt / .npz)"

    # ------------------------------------------------------------------ interface
    def build(self, parent):
        self.scroll = ScrollArea(parent, parent["bg"])          # contenu plus haut que la fenêtre : défilement
        box = tk.Frame(self.scroll.inner, bg=parent["bg"], padx=10, pady=8)
        box.pack(fill=tk.BOTH, expand=True)

        card = make_card(box, "Fichier .bag", "captures\\bag\\", pady=(0, 6))
        self.bag_picker = FilePicker(card, self.ctx, "bag", DIR_CAPTURES_BAG, "*.bag",
                                     filetypes=[("ROSBAG Orbbec", "*.bag"), ("Tous", "*.*")])
        self.bag_picker.pack(fill=tk.X)

        # -- actions
        act = make_card(box, "Squelette 3D (.npz) et actions", "captures\\npx\\")
        self.skel_picker = FilePicker(act, self.ctx, "skel", DIR_CAPTURES_NPX, "skeleton_3d_*.npz",
                                      filetypes=[("Squelette NPZ", "*.npz"), ("Tous", "*.*")])
        self.skel_picker.pack(fill=tk.X, pady=(2, 6))
        r = make_row(act)
        StudioButton(r, "▶▶ Tout enchaîner : extraire → vérifier → nettoyer", self.run_all,
                     color=BTN_BLUE).pack(side=tk.LEFT, padx=(0, 18))
        StudioButton(r, "1. Extraire", self.run_extract, color=BTN_GREY).pack(side=tk.LEFT, padx=(0, 6))
        StudioButton(r, "2. Vérifier", self.run_check, color=BTN_GREY).pack(side=tk.LEFT, padx=(0, 6))
        StudioButton(r, "3. Nettoyer", self.run_clean, color=BTN_GREY).pack(side=tk.LEFT)
        make_label(act, "1. extrait le .bag ; 2. donne le verdict sur le .npz brut sélectionné (« à refaire » arrête la chaîne) ; "
                        "3. nettoie (le fichier _clean est repris par l'onglet 4).",
                   dim=True, justify=tk.LEFT, wraplength=880, anchor="w").pack(fill=tk.X)

        opt = make_card(box, "Options de la chaîne", "extract_skeleton → check_capture → clean_skeleton")
        make_label(opt, "Extraction du squelette 3D (33 points MediaPipe, profondeur de la Femto Bolt), verdict sur "
                        "le squelette brut (la capture est-elle exploitable ?), puis nettoyage (trames invalides, "
                        "lissage, verticale). Les fichiers sont écrits dans captures\\npx\\.",
                   dim=True, justify=tk.LEFT, wraplength=880, anchor="w").pack(fill=tk.X, pady=(0, 4))

        # -- détecteur
        self._section(opt, "Détecteur")
        self.v_det = tk.StringVar(value="mediapipe")
        r = make_row(opt)
        make_radio(r, "MediaPipe (1 corps)", self.v_det, "mediapipe", self._detector_changed
                   ).pack(side=tk.LEFT, padx=(0, 16))
        self.rb_yolo = make_radio(r, "YOLO + BoT-SORT + MediaPipe (1–4 corps) — expérimental, pas encore testé",
                                  self.v_det, "yolo", self._detector_changed)
        self.rb_yolo.pack(side=tk.LEFT)
        if not YOLO_ENABLED:
            self.rb_yolo.configure(state=tk.DISABLED, disabledforeground=C_TEXT_MUTED)

        self.v_max, self.v_model, self.v_conf = tk.StringVar(value="4"), tk.StringVar(value="yolo11m.pt"), \
            tk.StringVar(value="0.45")
        r = make_row(opt)
        make_label(r, "Max pers. :").pack(side=tk.LEFT)
        self.spin = tk.Spinbox(r, from_=1, to=4, width=3, textvariable=self.v_max, bg=C_BG_INPUT, fg="#f1f5f9",
                               relief=tk.FLAT, disabledbackground=C_BG_INPUT, disabledforeground=C_TEXT_MUTED)
        self.spin.pack(side=tk.LEFT, padx=(4, 14))
        make_label(r, "Modèle :").pack(side=tk.LEFT)
        self.combo = ttk.Combobox(r, textvariable=self.v_model, state="readonly", width=12,
                                  values=["yolo11m.pt", "yolo11s.pt", "yolo11n.pt"])
        self.combo.pack(side=tk.LEFT, padx=(4, 14))
        make_label(r, "Confiance :").pack(side=tk.LEFT)
        self.conf = make_entry(r, self.v_conf, width=6)
        self.conf.configure(disabledbackground=C_BG_INPUT, disabledforeground=C_TEXT_MUTED)
        self.conf.pack(side=tk.LEFT, padx=(4, 0))
        self._detector_changed()

        # -- extraction
        self._section(opt, "Extraction")
        self.v_cam, self.v_preview = tk.StringVar(value=""), tk.BooleanVar(value=False)
        r = make_row(opt)
        make_label(r, "Hauteur caméra (m) :").pack(side=tk.LEFT)
        make_entry(r, self.v_cam, width=6).pack(side=tk.LEFT, padx=(4, 4))
        make_label(r, "vide = automatique (appliquée aux 3 étapes)", dim=True).pack(side=tk.LEFT, padx=(0, 16))
        make_check(r, "Vidéo de contrôle (--preview)", self.v_preview).pack(side=tk.LEFT)

        # -- vérification
        self._section(opt, "Vérification")
        self.v_heights = tk.StringVar(value="")
        r = make_row(opt)
        make_label(r, "Taille(s) réelle(s) (m) :").pack(side=tk.LEFT)
        make_entry(r, self.v_heights, width=14).pack(side=tk.LEFT, padx=(4, 4))
        make_label(r, "optionnel ; une par personne, séparées par un espace", dim=True).pack(side=tk.LEFT)

        # -- nettoyage
        self._section(opt, "Nettoyage")
        self.v_notpose, self.v_figure = tk.BooleanVar(value=True), tk.BooleanVar(value=True)
        r = make_row(opt)
        make_check(r, "Pas de T-pose dans le clip (--no-tpose)", self.v_notpose).pack(side=tk.LEFT, padx=(0, 14))
        make_check(r, "Figure de contrôle", self.v_figure).pack(side=tk.LEFT)

        # -- 2B nuages de points
        pc = make_card(box, "2B. Nuage de points du corps en mouvement", "extract_cloud.py")
        make_label(pc, "Soustrait le décor fixe (mémorisé sur les premières trames : le champ doit être VIDE au "
                       "début du .bag) et enregistre, trame par trame, les points 3D du corps. Un point par voxel : "
                       "plus la taille est grande, moins il y a de points.",
                   dim=True, justify=tk.LEFT, wraplength=880, anchor="w").pack(fill=tk.X, pady=(0, 4))
        self.v_vox, self.v_bgn, self.v_thr, self.v_stepc = (tk.StringVar(value=v) for v in ("10", "20", "120", "1"))
        r = make_row(pc)
        labeled_entry(r, "Voxel (mm) :", self.v_vox, width=5)
        labeled_entry(r, "Trames de décor :", self.v_bgn, width=5)
        labeled_entry(r, "Seuil décor (mm) :", self.v_thr, width=5)
        labeled_entry(r, "1 trame sur :", self.v_stepc, width=4)
        self.cloud_picker = FilePicker(pc, self.ctx, "seq", DIR_CAPTURES_NPX, "cloud_3d_*.npz",
                                       filetypes=[("Nuages NPZ", "*.npz"), ("Tous", "*.*")])
        self.cloud_picker.pack(fill=tk.X, pady=(2, 6))
        StudioButton(make_row(pc), "▶ Extraire le nuage de points (.npz)", self.run_cloud,
                     color=BTN_BLUE).pack(side=tk.LEFT)

    @staticmethod
    def _section(parent, text: str):
        tk.Label(parent, text=text, bg=parent["bg"], fg="#60a5fa", font=("Segoe UI", 9, "bold"),
                 anchor="w").pack(fill=tk.X, pady=(6, 0))

    def on_show(self):
        self.scroll.enable_wheel()
        self.bag_picker.refresh()
        self.skel_picker.refresh()
        self.cloud_picker.refresh()

    def on_hide(self):
        self.scroll.disable_wheel()

    def _detector_changed(self):
        yolo = YOLO_ENABLED and self.v_det.get() == "yolo"
        if not YOLO_ENABLED:
            self.v_det.set("mediapipe")
        self.spin.configure(state="normal" if yolo else "disabled")
        self.combo.configure(state="readonly" if yolo else "disabled")
        self.conf.configure(state="normal" if yolo else "disabled")

    # ------------------------------------------------------------------ utilitaires
    def _bag(self):
        bag = self.ctx.get("bag")
        return bag if require_file(bag, "fichier .bag (onglet 1 ou carte ci-dessus)") else None

    def _skel(self):
        skel = self.ctx.get("skel")
        return skel if require_file(skel, "squelette skeleton_3d_*.npz") else None

    def _select(self, path: str):
        """Callback de fin d'étape : sélectionne le .npz produit (visible aussi dans l'onglet 4)."""
        def cb():
            if os.path.isfile(path):
                self.ctx.set("skel", path)
        return cb

    @staticmethod
    def _clean_path(npz: str) -> str:
        return os.path.splitext(npz)[0] + "_clean.npz"

    @staticmethod
    def _opt_float(text: str, label: str):
        """(ok, valeur) ; accepte la virgule décimale. Champ vide -> (True, None)."""
        t = text.strip()
        if not t:
            return True, None
        try:
            return True, f"{float(t.replace(',', '.')):g}"
        except ValueError:
            messagebox.showwarning("Valeur invalide", f"{label} : « {t} » n'est pas un nombre.")
            return False, None

    def _cam_args(self):
        ok, h = self._opt_float(self.v_cam.get(), "Hauteur caméra")
        return ok, (["--camera-height", h] if h else [])

    # ------------------------------------------------------------------ construction des étapes
    # Chaque fonction renvoie (script, arguments, callback_de_fin) ou None si une saisie est invalide.
    def _extract_step(self, bag: str):
        ok, cam = self._cam_args()
        if not ok:
            return None
        det = self.v_det.get()
        raw = os.path.join(DIR_CAPTURES_NPX, f"skeleton_3d_{os.path.splitext(os.path.basename(bag))[0]}_{det}.npz")
        args = [bag, "-o", raw, "--detector", det] + cam      # le .bag d'abord : --preview accepte une valeur optionnelle
        if det == "yolo":
            ok, conf = self._opt_float(self.v_conf.get(), "Confiance")
            if not ok:
                return None
            args += ["--max-persons", self.v_max.get().strip(), "--yolo-model", self.v_model.get().strip()]
            if conf:
                args += ["--conf", conf]
        if self.v_preview.get():
            args.append("--preview")                          # en dernier, sans valeur
        return "extract_skeleton.py", args, self._select(raw)

    def _clean_step(self, npz: str):
        if os.path.splitext(npz)[0].endswith("_clean"):
            messagebox.showwarning("Déjà nettoyé", "Ce fichier est déjà un squelette nettoyé (_clean).\n"
                                   "Sélectionnez le .npz brut pour relancer le nettoyage.")
            return None
        ok, cam = self._cam_args()
        if not ok:
            return None
        out = self._clean_path(npz)
        args = [npz, "-o", out]
        if self.v_notpose.get():
            args.append("--no-tpose")
        if not self.v_figure.get():
            args.append("--no-figure")
        return "clean_skeleton.py", args + cam, self._select(out)

    def _check_step(self, npz: str):
        ok, cam = self._cam_args()
        if not ok:
            return None
        heights = []
        for tok in self.v_heights.get().replace(";", " ").split():
            ok, val = self._opt_float(tok, "Taille")
            if not ok:
                return None
            heights.append(val)
        args = [npz, "--soft-exit"] + (["--height"] + heights if heights else []) + cam
        return "check_capture.py", args, None

    def _chain(self, steps):
        """Lance les étapes l'une après l'autre ; une erreur (code ≠ 0) arrête la suite."""
        if not steps:
            return
        script, args, after = steps[0]
        rest = steps[1:]

        def done():
            if after:
                after()
            self._chain(rest)
        self.ctx.runner.launch(script, args, done)

    # ------------------------------------------------------------------ boutons
    def run_extract(self):
        bag = self._bag()
        step = self._extract_step(bag) if bag else None
        if step:
            self._chain([step])

    def run_clean(self):
        npz = self._skel()
        step = self._clean_step(npz) if npz else None
        if step:
            self._chain([step])

    def run_check(self):
        npz = self._skel()
        step = self._check_step(npz) if npz else None
        if step:
            self._chain([step])

    def run_all(self):
        bag = self._bag()
        if not bag:
            return
        extract = self._extract_step(bag)
        if not extract:
            return
        raw = extract[1][2]                                    # valeur de -o
        check = self._check_step(raw)                          # verdict sur le brut, avant nettoyage
        clean = self._clean_step(raw)
        if check and clean:
            self._chain([extract, check, clean])

    def _num(self, var, label: str, integer: bool = False):
        """Valeur obligatoire (virgule acceptée) ; renvoie le texte à passer au script, ou None si invalide."""
        ok, v = self._opt_float(var.get(), label)
        if not ok:
            return None
        if v is None:
            messagebox.showwarning("Valeur requise", f"{label} : renseignez une valeur.")
            return None
        if integer:
            if float(v) != int(float(v)) or float(v) < 1:
                messagebox.showwarning("Valeur invalide", f"{label} : entier >= 1 attendu.")
                return None
            return str(int(float(v)))
        return v

    def run_cloud(self):
        bag = self._bag()
        if not bag:
            return
        vox = self._num(self.v_vox, "Voxel (mm)")
        bgn = self._num(self.v_bgn, "Trames de décor", integer=True)
        thr = self._num(self.v_thr, "Seuil décor (mm)")
        stp = self._num(self.v_stepc, "1 trame sur", integer=True)
        if None in (vox, bgn, thr, stp):
            return
        args = [bag, "--voxel", vox, "--bg-frames", bgn, "--bg-threshold", thr, "--step", stp]
        latest = self._select_latest("seq", DIR_CAPTURES_NPX, "cloud_3d_*.npz")
        self.ctx.runner.launch("extract_cloud.py", args, latest)

    def _select_latest(self, key: str, folder: str, pattern: str):
        """Fin d'étape : sélectionne le fichier le plus récent du dossier."""
        def cb():
            f = find_latest_file(folder, pattern)
            if f:
                self.ctx.set(key, f)
        return cb
