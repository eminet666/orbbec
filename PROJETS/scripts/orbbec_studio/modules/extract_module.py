"""Onglet 2 : .bag -> squelette 3D brut -> contrôle -> nettoyage (extract_skeleton / check_capture / clean_skeleton).

Clés du contexte : "bag" (partagée avec l'onglet 1), "skel" (.npz brut), "clean" (.npz nettoyé, lu par l'onglet 4).
"""
import tkinter as tk
from tkinter import messagebox, ttk

from ..module import Module
from ..paths import DIR_CAPTURES_BAG, DIR_CAPTURES_NPX, list_files
from ..theme import (BTN_BLUE, BTN_GREY, C_BG_INPUT, C_TEXT, StudioButton, labeled_entry, make_card,
                     make_check, make_entry, make_label, make_radio, make_row)
from ..widgets import FilePicker, require_file


class ExtractModule(Module):
    title = "2. Data (.txt / .npz)"

    # ------------------------------------------------------------------ interface
    def build(self, parent):
        box = tk.Frame(parent, bg=parent["bg"], padx=10, pady=8)
        box.pack(fill=tk.BOTH, expand=True)

        card = make_card(box, "Fichier .bag actif (partagé avec 1. Captures)", "captures\\bag\\", pady=(0, 6))
        FilePicker(card, self.ctx, "bag", DIR_CAPTURES_BAG, "*.bag",
                   filetypes=[("ROSBAG Orbbec", "*.bag"), ("Tous", "*.*")]).pack(fill=tk.X)

        # -- 2A extraction --
        ex = make_card(box, "2A. Extraction du squelette 3D brut", "extract_skeleton.py")
        self.v_det = tk.StringVar(value="mediapipe")
        self.v_max, self.v_model, self.v_conf = tk.StringVar(value="4"), tk.StringVar(value="yolo11m.pt"), tk.StringVar(value="0.5")
        self.v_cam, self.v_start = tk.StringVar(), tk.StringVar()
        self.v_end, self.v_step = tk.StringVar(), tk.StringVar(value="1")
        self.v_preview = tk.BooleanVar(value=False)

        r = make_row(ex)
        make_radio(r, "MediaPipe (1 corps, validé)", self.v_det, "mediapipe", self._detector_changed).pack(side=tk.LEFT, padx=(0, 16))
        make_radio(r, "YOLO + BoT-SORT + MediaPipe (1–4 corps, à tester)", self.v_det, "yolo", self._detector_changed).pack(side=tk.LEFT)
        r = make_row(ex)
        make_label(r, "Max pers. :").pack(side=tk.LEFT)
        self.spin = tk.Spinbox(r, from_=1, to=4, width=3, textvariable=self.v_max, bg=C_BG_INPUT, fg=C_TEXT)
        self.spin.pack(side=tk.LEFT, padx=(4, 14))
        make_label(r, "Modèle :").pack(side=tk.LEFT)
        self.combo = ttk.Combobox(r, textvariable=self.v_model, state="readonly", width=12,
                                  values=["yolo11m.pt", "yolo11s.pt", "yolo11n.pt"])
        self.combo.pack(side=tk.LEFT, padx=(4, 14))
        make_label(r, "Confiance :").pack(side=tk.LEFT)
        self.conf = make_entry(r, self.v_conf, 6)
        self.conf.pack(side=tk.LEFT, padx=(4, 14))
        r = make_row(ex)
        labeled_entry(r, "Début (s) :", self.v_start, 6)
        labeled_entry(r, "Fin (s) :", self.v_end, 6)
        labeled_entry(r, "1 trame sur :", self.v_step, 4)
        labeled_entry(r, "Hauteur caméra (m, vide = auto) :", self.v_cam, 6)
        make_check(r, "Vidéo de contrôle (.mp4)", self.v_preview).pack(side=tk.LEFT)
        r = make_row(ex)
        StudioButton(r, "▶ Extraire (.npz brut)", self.run_extract, color=BTN_BLUE).pack(side=tk.LEFT, padx=(0, 10))
        StudioButton(r, "▶▶ Extraire + Nettoyer", self.run_chain, color=BTN_BLUE).pack(side=tk.LEFT)
        self._detector_changed()

        # -- 2B contrôle + nettoyage --
        cl = make_card(box, "2B. Contrôle et nettoyage", "check_capture.py / clean_skeleton.py")
        FilePicker(cl, self.ctx, "skel", DIR_CAPTURES_NPX, "skeleton_3d_*.npz",
                   filetypes=[("Squelette NPZ", "*.npz"), ("Tous", "*.*")]).pack(fill=tk.X, pady=(2, 6))
        self.v_notpose, self.v_level = tk.BooleanVar(value=True), tk.BooleanVar(value=False)
        self.v_cutoff, self.v_height = tk.StringVar(value="1.0"), tk.StringVar()
        r = make_row(cl)
        make_check(r, "Sans T-pose (--no-tpose)", self.v_notpose).pack(side=tk.LEFT, padx=(0, 14))
        make_check(r, "Caméra de niveau (--assume-level)", self.v_level).pack(side=tk.LEFT, padx=(0, 14))
        labeled_entry(r, "Lissage (--cutoff-scale) :", self.v_cutoff, 5)
        labeled_entry(r, "Taille danseur (m, contrôle) :", self.v_height, 5)
        r = make_row(cl)
        StudioButton(r, "✔ Vérifier la capture (brut)", self.run_check, color=BTN_GREY).pack(side=tk.LEFT, padx=(0, 10))
        StudioButton(r, "▶ Nettoyer (_clean.npz)", self.run_clean, color=BTN_BLUE).pack(side=tk.LEFT)

        out = make_card(box, "Squelette nettoyé (utilisé par l'onglet 4)", "*_clean.npz")
        FilePicker(out, self.ctx, "clean", DIR_CAPTURES_NPX, "*_clean.npz",
                   filetypes=[("Squelette nettoyé", "*_clean.npz"), ("Tous", "*.*")]).pack(fill=tk.X)
        make_label(box, "Nuages de points (.txt / séquence) : module à venir dans l'onglet 3.", dim=True,
                   bg=parent["bg"]).pack(anchor="w", padx=4, pady=(4, 0))

    def _detector_changed(self):
        yolo = self.v_det.get() == "yolo"
        self.spin.configure(state="normal" if yolo else "disabled")
        self.combo.configure(state="readonly" if yolo else "disabled")
        self.conf.configure(state="normal" if yolo else "disabled")

    # ------------------------------------------------------------------ utilitaires
    @staticmethod
    def _num(var) -> str:
        return var.get().strip().replace(",", ".")

    def _numbers_ok(self, pairs) -> bool:
        for var, label in pairs:
            v = self._num(var)
            if v:
                try:
                    float(v)
                except ValueError:
                    messagebox.showwarning("Valeur invalide", f"« {label} » doit être un nombre (reçu : {v!r}).")
                    return False
        return True

    def _opt(self, args, flag, var):
        v = self._num(var)
        if v:
            args += [flag, v]

    def _bag(self):
        bag = self.ctx.get("bag")
        return bag if require_file(bag, "fichier .bag (onglet 1 ou ci-dessus)") else None

    def _raw(self):
        raw = self.ctx.get("skel")
        if not require_file(raw, "skeleton_3d_*.npz (brut)"):
            return None
        if raw.lower().endswith("_clean.npz"):
            messagebox.showwarning("Fichier déjà nettoyé", "Sélectionnez le .npz BRUT (sans _clean) pour cette étape.")
            return None
        return raw

    @staticmethod
    def _latest(pattern, clean: bool):
        files = [f for f in list_files(DIR_CAPTURES_NPX, pattern) if f.lower().endswith("_clean.npz") == clean]
        return files[0] if files else None

    def _select_raw(self):
        f = self._latest("skeleton_3d_*.npz", clean=False)
        if f:
            self.ctx.set("skel", f)

    def _select_clean(self):
        f = self._latest("*_clean.npz", clean=True)
        if f:
            self.ctx.set("clean", f)

    # ------------------------------------------------------------------ actions
    def _extract_args(self, bag):
        args = [bag, "--detector", self.v_det.get()]
        if self.v_det.get() == "yolo":
            args += ["--max-persons", self.v_max.get().strip(), "--yolo-model", self.v_model.get().strip(),
                     "--conf", self._num(self.v_conf)]
        self._opt(args, "--start", self.v_start)
        self._opt(args, "--end", self.v_end)
        step = self._num(self.v_step)
        if step and step != "1":
            args += ["--step", step]
        self._opt(args, "--camera-height", self.v_cam)
        if self.v_preview.get():
            args.append("--preview")
        return args

    def _extract_ok(self) -> bool:
        return self._numbers_ok([(self.v_conf, "Confiance"), (self.v_start, "Début"), (self.v_end, "Fin"),
                                 (self.v_step, "1 trame sur"), (self.v_cam, "Hauteur caméra")])

    def run_extract(self):
        bag = self._bag()
        if bag and self._extract_ok():
            self.ctx.runner.launch("extract_skeleton.py", self._extract_args(bag), self._select_raw)

    def run_chain(self):
        """Extraction puis nettoyage : le nettoyage ne part que si l'extraction a réussi (code 0)."""
        bag = self._bag()
        if not (bag and self._extract_ok() and self._clean_ok()):
            return

        def after_extract():
            self._select_raw()
            self.run_clean()
        self.ctx.runner.launch("extract_skeleton.py", self._extract_args(bag), after_extract)

    def _clean_ok(self) -> bool:
        return self._numbers_ok([(self.v_cutoff, "Lissage"), (self.v_cam, "Hauteur caméra")])

    def run_clean(self):
        raw = self._raw()
        if not (raw and self._clean_ok()):
            return
        args = [raw]
        if self.v_notpose.get():
            args.append("--no-tpose")
        if self.v_level.get():
            args.append("--assume-level")
        self._opt(args, "--cutoff-scale", self.v_cutoff)
        self._opt(args, "--camera-height", self.v_cam)
        self.ctx.runner.launch("clean_skeleton.py", args, self._select_clean)

    def run_check(self):
        raw = self._raw()
        if not (raw and self._numbers_ok([(self.v_height, "Taille danseur"), (self.v_cam, "Hauteur caméra")])):
            return
        args = [raw]
        self._opt(args, "--height", self.v_height)
        self._opt(args, "--camera-height", self.v_cam)
        # Code de sortie : 0 exploitable, 1 avec réserves, 2 à refaire. Le verdict est lu dans le journal.
        self.ctx.runner.launch("check_capture.py", args)
