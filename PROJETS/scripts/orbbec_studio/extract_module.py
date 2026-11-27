"""Onglet 2 : extraction .bag -> squelette 3D (.npz), trame (.txt) ou séquence (.npz)."""
import tkinter as tk
from tkinter import ttk

from ..module import Module
from ..paths import DIR_CAPTURES_BAG, DIR_CAPTURES_NPX, DIR_CAPTURES_TXT, find_latest_file
from ..theme import (BTN_BLUE, BTN_GREEN, C_BG_CARD, C_BG_INPUT, StudioButton, labeled_entry, make_card,
                     make_check, make_label, make_radio, make_row)
from ..widgets import FilePicker, require_file


class ExtractModule(Module):
    title = "2. Data (.txt / .npz)"

    def build(self, parent):
        box = tk.Frame(parent, bg=parent["bg"], padx=10, pady=8)
        box.pack(fill=tk.BOTH, expand=True)

        card = make_card(box, "Fichier .bag actif (partagé avec 1. Captures)", "captures\\bag\\", pady=(0, 6))
        FilePicker(card, self.ctx, "bag", DIR_CAPTURES_BAG, "*.bag",
                   filetypes=[("ROSBAG Orbbec", "*.bag"), ("Tous", "*.*")]).pack(fill=tk.X)

        # -- 2A squelette 3D --
        sk = make_card(box, "2A. Squelette 3D (33 points)", "orbbec_extract_skeleton_3d.py")
        self.v_det = tk.StringVar(value="mediapipe")
        self.v_max = tk.StringVar(value="4")
        self.v_model = tk.StringVar(value="yolo11m.pt")
        self.v_conf = tk.StringVar(value="0.45")
        self.v_auto = tk.BooleanVar(value=True)
        r = make_row(sk)
        make_radio(r, "100% MediaPipe (1 corps)", self.v_det, "mediapipe", self._detector_changed).pack(side=tk.LEFT, padx=(0, 16))
        make_radio(r, "YOLO + MediaPipe + BoT-SORT (1–4 corps)", self.v_det, "yolo", self._detector_changed).pack(side=tk.LEFT)
        r = make_row(sk)
        make_label(r, "Max pers. :").pack(side=tk.LEFT)
        self.spin = tk.Spinbox(r, from_=1, to=4, width=3, textvariable=self.v_max, bg=C_BG_INPUT, fg="#f1f5f9")
        self.spin.pack(side=tk.LEFT, padx=(4, 14))
        make_label(r, "Modèle :").pack(side=tk.LEFT)
        self.combo = ttk.Combobox(r, textvariable=self.v_model, state="readonly", width=12,
                                  values=["yolo11m.pt", "yolo11s.pt", "yolo11n.pt"])
        self.combo.pack(side=tk.LEFT, padx=(4, 14))
        make_label(r, "Confiance :").pack(side=tk.LEFT)
        self.conf = tk.Entry(r, textvariable=self.v_conf, width=6, bg=C_BG_INPUT, fg="#f1f5f9", relief=tk.FLAT)
        self.conf.pack(side=tk.LEFT, padx=(4, 14))
        make_check(r, "Auto-record (.bag complet)", self.v_auto).pack(side=tk.LEFT)
        StudioButton(make_row(sk), "▶ Extraire Squelette 3D (.npz)", self.run_skeleton, color=BTN_BLUE).pack(side=tk.LEFT)
        self._detector_changed()

        # -- 2B nuages de points --
        pc = make_card(box, "2B. Nuage de points isolé (fond soustrait)",
                       "orbbec_capture_moving_body_3d.py / orbbec_record_sequence_5s.py")
        r = make_row(pc)
        StudioButton(r, "▶ Trame unique (.txt)", self.run_frame, color=BTN_GREEN).pack(side=tk.LEFT, padx=(0, 20))
        self.v_dur, self.v_cd = tk.StringVar(value="5.0"), tk.StringVar(value="3.0")
        self.v_seq_auto = tk.BooleanVar(value=False)
        labeled_entry(r, "Durée (s) :", self.v_dur)
        labeled_entry(r, "Compte à rebours (s) :", self.v_cd)
        make_check(r, "Auto-record", self.v_seq_auto).pack(side=tk.LEFT, padx=(0, 14))
        StudioButton(r, "▶ Séquence animée (.npz)", self.run_sequence, color=BTN_BLUE).pack(side=tk.LEFT)

    def _detector_changed(self):
        yolo = self.v_det.get() == "yolo"
        self.spin.configure(state="normal" if yolo else "disabled")
        self.combo.configure(state="readonly" if yolo else "disabled")
        self.conf.configure(state="normal" if yolo else "disabled")

    def _bag(self):
        bag = self.ctx.get("bag")
        return bag if require_file(bag, "fichier .bag (onglet 1 ou ci-dessus)") else None

    def _select_latest(self, key: str, folder: str, pattern: str):
        def cb():
            latest = find_latest_file(folder, pattern)
            if latest:
                self.ctx.set(key, latest)
        return cb

    def run_skeleton(self):
        bag = self._bag()
        if not bag:
            return
        args = ["--bag", bag, "--detector", self.v_det.get()]
        if self.v_det.get() == "yolo":
            args += ["--max-persons", self.v_max.get().strip(), "--yolo-model", self.v_model.get().strip(),
                     "--conf", self.v_conf.get().strip()]
        if self.v_auto.get():
            args.append("--auto-record")
        self.ctx.runner.launch("orbbec_extract_skeleton_3d.py", args,
                               self._select_latest("skel", DIR_CAPTURES_NPX, "skeleton_3d_*.npz"))

    def run_frame(self):
        bag = self._bag()
        if bag:
            self.ctx.runner.launch("orbbec_capture_moving_body_3d.py", ["--bag", bag],
                                   self._select_latest("txt", DIR_CAPTURES_TXT, "*.txt"))

    def run_sequence(self):
        bag = self._bag()
        if not bag:
            return
        args = ["--bag", bag, "--duration", self.v_dur.get().strip(), "--countdown", self.v_cd.get().strip()]
        if self.v_seq_auto.get():
            args.append("--auto-record")
        self.ctx.runner.launch("orbbec_record_sequence_5s.py", args,
                               self._select_latest("seq", DIR_CAPTURES_NPX, "seq_3d_*.npz"))
