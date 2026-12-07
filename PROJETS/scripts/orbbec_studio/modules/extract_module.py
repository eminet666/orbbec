"""Onglet 2 : .bag -> squelette 3D brut -> contrôle -> nettoyage (extract_skeleton / check_capture / clean_skeleton).

Clés du contexte : "bag" (partagée avec l'onglet 1), "skel" (.npz brut), "clean" (.npz nettoyé, lu par l'onglet 3 Rig).
Chaque étape se lance par un clic : extraction, puis contrôle (facultatif), puis nettoyage.
"""
import os
import tkinter as tk
from tkinter import messagebox, ttk

from ..module import Module
from ..paths import DIR_CAPTURES_BAG, DIR_CAPTURES_NPX, list_files
from ..theme import (BTN_BLUE, BTN_GREY, C_BG_CARD, C_BG_INPUT, C_BORDER, C_TEXT, StudioButton, labeled_entry,
                     make_card, make_check, make_entry, make_label, make_radio, make_row)
from ..widgets import CleanCard, Collapsible, FilePicker, VerdictCard, require_file


class ExtractModule(Module):
    title = "2. Data (.txt / .npz)"

    # ------------------------------------------------------------------ interface
    def build(self, parent):
        # Onglet défilable : la fenêtre est souvent trop basse pour 2A + 2B + carte verdict.
        self._canvas = canvas = tk.Canvas(parent, bg=parent["bg"], highlightthickness=0)
        sb = ttk.Scrollbar(parent, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=sb.set)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        box = tk.Frame(canvas, bg=parent["bg"], padx=10, pady=8)
        win = canvas.create_window((0, 0), window=box, anchor="nw")
        box.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(win, width=e.width))
        canvas.bind_all("<MouseWheel>", self._wheel, add="+")

        card = make_card(box, "Fichier .bag actif (partagé avec 1. Captures)", "captures\\bag\\", pady=(0, 6))
        FilePicker(card, self.ctx, "bag", DIR_CAPTURES_BAG, "*.bag",
                   filetypes=[("ROSBAG Orbbec", "*.bag"), ("Tous", "*.*")]).pack(fill=tk.X)

        # -- 2A extraction : deux boîtes (une par détecteur) + paramètres communs --
        ex = make_card(box, "2A. Extraction du squelette 3D brut", "extract_skeleton.py")
        self.v_det = tk.StringVar(value="mediapipe")
        self.v_max, self.v_model, self.v_conf = tk.StringVar(value="4"), tk.StringVar(value="yolo11m.pt"), tk.StringVar(value="0.5")
        self.v_cam, self.v_start = tk.StringVar(), tk.StringVar()
        self.v_end, self.v_step = tk.StringVar(), tk.StringVar(value="1")
        self.v_preview = tk.BooleanVar(value=False)
        self.v_rigid = tk.BooleanVar(value=False)

        det = tk.Frame(ex, bg=C_BG_CARD)
        det.pack(fill=tk.X, pady=(2, 6))
        det.columnconfigure((0, 1), weight=1, uniform="det")
        self.box_mp = self._det_box(det, 0, "mediapipe", "MediaPipe — 1 corps (validé)",
                                    "Rapide, suivi temporel natif. Aucun réglage spécifique.")
        self.box_yolo = self._det_box(det, 1, "yolo", "YOLO + BoT-SORT + MediaPipe — 1 à 4 corps (à tester)",
                                      "Garde l'identité de chaque personne après un croisement.")
        r = make_row(self.box_yolo)
        make_label(r, "Max pers. :").pack(side=tk.LEFT)
        self.spin = tk.Spinbox(r, from_=1, to=4, width=3, textvariable=self.v_max, bg=C_BG_INPUT, fg=C_TEXT)
        self.spin.pack(side=tk.LEFT, padx=(4, 12))
        make_label(r, "Modèle :").pack(side=tk.LEFT)
        self.combo = ttk.Combobox(r, textvariable=self.v_model, state="readonly", width=11,
                                  values=["yolo11m.pt", "yolo11s.pt", "yolo11n.pt"])
        self.combo.pack(side=tk.LEFT, padx=(4, 12))
        make_label(r, "Confiance :").pack(side=tk.LEFT)
        self.conf = make_entry(r, self.v_conf, 6)
        self.conf.pack(side=tk.LEFT, padx=(4, 0))

        make_label(ex, "Paramètres communs", dim=True).pack(anchor="w")
        r = make_row(ex)
        labeled_entry(r, "Début (s) :", self.v_start, 6)
        labeled_entry(r, "Fin (s) :", self.v_end, 6)
        labeled_entry(r, "Hauteur caméra (m, vide = auto) :", self.v_cam, 6)
        adv = Collapsible(ex, "Options avancées (1 trame sur N, vidéo de contrôle, pose rigide)")
        adv.pack(fill=tk.X)
        r = make_row(adv.body)
        labeled_entry(r, "1 trame sur :", self.v_step, 4)
        make_check(r, "Vidéo de contrôle (.mp4)", self.v_preview).pack(side=tk.LEFT, padx=(0, 14))
        make_check(r, "Pose rigide (--rigid-fit, expérimental : os raccourcis, non recommandé)", self.v_rigid).pack(side=tk.LEFT)
        r = make_row(ex)
        StudioButton(r, "▶ Extraire (.npz brut)", self.run_extract, color=BTN_BLUE).pack(side=tk.LEFT)
        self._detector_changed()

        # -- 2B contrôle + nettoyage --
        cl = make_card(box, "2B. Contrôle et nettoyage", "check_capture.py / clean_skeleton.py")
        FilePicker(cl, self.ctx, "skel", DIR_CAPTURES_NPX, "skeleton_3d_*.npz",
                   filetypes=[("Squelette NPZ", "*.npz"), ("Tous", "*.*")]).pack(fill=tk.X, pady=(2, 6))
        self.v_notpose, self.v_level = tk.BooleanVar(value=False), tk.BooleanVar(value=False)   # T-pose présumée (guide de tournage)
        self.v_cutoff, self.v_height = tk.StringVar(value="1.0"), tk.StringVar()
        self.v_cstart, self.v_cend, self.v_zmin = tk.StringVar(), tk.StringVar(), tk.StringVar(value="1.2")
        r = make_row(cl)
        labeled_entry(r, "Taille réelle du danseur (m, facultatif) :", self.v_height, 5)
        make_label(r, "sert au contrôle d'échelle", dim=True).pack(side=tk.LEFT)
        r = make_row(cl)
        StudioButton(r, "✔ Vérifier la capture (brut)", self.run_check, color=BTN_GREY).pack(side=tk.LEFT, padx=(0, 10))
        StudioButton(r, "▶ Nettoyer (_clean.npz)", self.run_clean, color=BTN_BLUE).pack(side=tk.LEFT)
        adv = Collapsible(cl, "Réglages avancés du nettoyage (T-pose, niveau, lissage, plage conservée)")
        adv.pack(fill=tk.X, pady=(6, 0))
        r = make_row(adv.body)
        make_check(r, "Sans T-pose (--no-tpose)", self.v_notpose).pack(side=tk.LEFT, padx=(0, 14))
        make_check(r, "Caméra de niveau (--assume-level)", self.v_level).pack(side=tk.LEFT)
        make_label(adv.body, "Cochez « Sans T-pose » seulement si le clip n'en contient pas (os des jambes moins bien calibrés).",
                   dim=True).pack(anchor="w")
        r = make_row(adv.body)
        labeled_entry(r, "Lissage (--cutoff-scale) :", self.v_cutoff, 5)
        labeled_entry(r, "Garder de (s) :", self.v_cstart, 6)
        labeled_entry(r, "à (s) :", self.v_cend, 6)
        labeled_entry(r, "Écarter si hanches plus près que (m) :", self.v_zmin, 5)
        make_label(adv.body, "Lissage : > 1 = plus léger (gestes rapides), < 1 = plus fort. "
                             "Garder de/à : coupe le début ou la fin du clip (ex. sortie de champ).", dim=True).pack(anchor="w")
        self.verdict = VerdictCard(cl)                       # carte verdict de « Vérifier », affichée après le contrôle
        self.clean_card = CleanCard(cl)                      # résumé du nettoyage, affiché après « Nettoyer »
        self.ctx.on("skel_changed", lambda _p: (self.verdict.clear(), self.clean_card.clear()))
        make_label(box, "Le squelette nettoyé est repris par l'onglet 3 (Rig). "
                        "Nuages de points (.txt / séquence) : onglet 4, à venir.", dim=True,
                   bg=parent["bg"]).pack(anchor="w", padx=4, pady=(4, 0))

    def _wheel(self, ev):
        """Molette : fait défiler l'onglet seulement si la souris est sur l'un de ses widgets."""
        if str(ev.widget).startswith(str(self._canvas)):
            self._canvas.yview_scroll(-1 if ev.delta > 0 else 1, "units")

    def _show_verdict(self, rc, lines):
        self._show_card(self.verdict, rc, lines)

    def _show_clean(self, rc, lines):
        self._show_card(self.clean_card, rc, lines)

    def _show_card(self, card, rc, lines):
        """Affiche une carte (verdict ou résumé du nettoyage) puis fait défiler l'onglet jusqu'à elle."""
        try:
            card.show(rc, lines)
            self._canvas.after_idle(lambda: (self._canvas.update_idletasks(), self._canvas.yview_moveto(1.0)))
        except Exception as exc:                      # ne jamais rester muet : l'erreur va dans la console
            self.ctx.runner.log(f"[ERREUR carte verdict] {exc!r}\n", "err")

    def _det_box(self, parent, col: int, value: str, title: str, desc: str) -> tk.Frame:
        """Boîte d'un détecteur : bordure bleue quand elle est active ; un clic dessus la sélectionne."""
        b = tk.Frame(parent, bg=C_BG_CARD, highlightbackground=C_BORDER, highlightthickness=2, padx=10, pady=8)
        b.grid(row=0, column=col, sticky="nsew", padx=(0, 8) if col == 0 else (0, 0))
        make_radio(b, title, self.v_det, value, self._detector_changed).pack(anchor="w")
        lbl = make_label(b, desc, dim=True, wraplength=480, justify="left")
        lbl.pack(anchor="w", pady=(2, 4))
        for w in (b, lbl):
            w.bind("<Button-1>", lambda _e, v=value: (self.v_det.set(v), self._detector_changed()))
        return b

    def _detector_changed(self):
        yolo = self.v_det.get() == "yolo"
        self.spin.configure(state="normal" if yolo else "disabled")
        self.combo.configure(state="readonly" if yolo else "disabled")
        self.conf.configure(state="normal" if yolo else "disabled")
        self.box_mp.configure(highlightbackground=C_BORDER if yolo else BTN_BLUE)
        self.box_yolo.configure(highlightbackground=BTN_BLUE if yolo else C_BORDER)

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
        if "_clean" in os.path.basename(raw).lower():
            messagebox.showwarning("Fichier déjà nettoyé", "Sélectionnez le .npz BRUT (sans _clean dans le nom) pour cette étape.")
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
        if self.v_rigid.get():
            args.append("--rigid-fit")
        return args

    def _extract_ok(self) -> bool:
        return self._numbers_ok([(self.v_conf, "Confiance"), (self.v_start, "Début"), (self.v_end, "Fin"),
                                 (self.v_step, "1 trame sur"), (self.v_cam, "Hauteur caméra")])

    def run_extract(self):
        bag = self._bag()
        if bag and self._extract_ok():
            self.ctx.runner.launch("extract_skeleton.py", self._extract_args(bag), self._select_raw)

    def _clean_ok(self) -> bool:
        return self._numbers_ok([(self.v_cutoff, "Lissage"), (self.v_cam, "Hauteur caméra"), (self.v_cstart, "Garder de"),
                                 (self.v_cend, "à"), (self.v_zmin, "Écarter si hanches plus près que")])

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
        self._opt(args, "--start", self.v_cstart)
        self._opt(args, "--end", self.v_cend)
        self._opt(args, "--z-min", self.v_zmin)
        self.ctx.runner.launch("clean_skeleton.py", args, self._select_clean, on_done=self._show_clean)

    def run_check(self):
        raw = self._raw()
        if not (raw and self._numbers_ok([(self.v_height, "Taille danseur"), (self.v_cam, "Hauteur caméra")])):
            return
        args = [raw]
        self._opt(args, "--height", self.v_height)
        self._opt(args, "--camera-height", self.v_cam)
        # --soft-exit : « avec réserves » = code 0 (pas d'erreur rouge) ; « à refaire » = code 2. Le verdict
        # détaillé est lu dans la sortie par la carte verdict (on_done).
        self.ctx.runner.launch("check_capture.py", args + ["--soft-exit"], on_done=self._show_verdict)
