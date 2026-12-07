"""Widgets réutilisables."""
import os
import re
import tkinter as tk
from tkinter import filedialog, ttk

from .context import Context
from .paths import list_files, open_path_in_os
from .theme import (BTN_BLUE, BTN_GREEN, BTN_RED, C_BG_CARD, C_BG_SUBCARD, C_BORDER, C_TEXT, C_TEXT_DIM, StudioButton)


class FilePicker(tk.Frame):
    """Sélecteur de fichier lié à une clé du contexte.

    - liste le dossier (plus récent en tête), affiche les noms de fichiers ;
    - sélectionne automatiquement le plus récent si rien (ou fichier disparu) ;
    - plusieurs pickers de même clé restent synchronisés ;
    - boutons de tête optionnels (ex. « ▶ Lire ») avant Parcourir ; Actualiser relit le dossier.
    """

    def __init__(self, parent, ctx: Context, key: str, folder: str, pattern: str,
                 filetypes=None, bg=C_BG_CARD, on_change=None, lead_buttons=()):
        super().__init__(parent, bg=bg)
        self.ctx, self.key, self.folder, self.pattern = ctx, key, folder, pattern
        self.filetypes = filetypes or [("Fichiers", pattern), ("Tous", "*.*")]
        self.on_change = on_change
        self._map: dict[str, str] = {}          # nom affiché -> chemin complet
        self.var = tk.StringVar()

        self.combo = ttk.Combobox(self, textvariable=self.var, state="readonly", width=60)
        self.combo.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 8))
        self.combo.bind("<<ComboboxSelected>>", lambda _e: self._picked())
        self.combo.pack_forget()
        for text, command, color in lead_buttons:          # [(texte, commande, couleur), ...]
            StudioButton(self, text, command, color=color).pack(side=tk.LEFT, padx=(0, 8))
        self.combo.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 8))
        StudioButton(self, "Parcourir...", self._browse).pack(side=tk.LEFT, padx=(0, 6))
        StudioButton(self, "↻ Actualiser", self.refresh).pack(side=tk.LEFT)

        ctx.on(f"{key}_changed", self._external_change)
        ctx.on("refresh", self.refresh)
        self.refresh()

    @property
    def path(self) -> str:
        return self.ctx.get(self.key)

    def refresh(self):
        files = list_files(self.folder, self.pattern)
        extra = {n: p for n, p in self._map.items() if os.path.isfile(p) and p not in files}
        self._map = {os.path.basename(p): p for p in files}
        self._map.update(extra)
        self.combo["values"] = list(self._map.keys())
        cur = self.path
        if cur and os.path.isfile(cur):
            self._map.setdefault(os.path.basename(cur), cur)
            self.combo["values"] = list(self._map.keys())
            self.var.set(os.path.basename(cur))
        elif files:
            self.ctx.set(self.key, files[0])      # plus récent par défaut
            self.var.set(os.path.basename(files[0]))
        else:
            self.var.set("")
            self.ctx.set(self.key, "")

    def _picked(self):
        path = self._map.get(self.var.get(), "")
        self.ctx.set(self.key, path)

    def _browse(self):
        # Boîte de dialogue ouverte dans le dossier du pipeline, fichier le plus récent présélectionné.
        latest = list_files(self.folder, self.pattern)[:1]
        p = filedialog.askopenfilename(initialdir=os.path.normpath(self.folder),
                                       initialfile=os.path.basename(latest[0]) if latest else "",
                                       filetypes=self.filetypes)
        if p:
            p = os.path.normpath(p)
            self._map[os.path.basename(p)] = p
            self.combo["values"] = list(self._map.keys())
            self.ctx.set(self.key, p)

    def _external_change(self, path: str):
        if path and os.path.basename(path) not in self._map:
            self._map[os.path.basename(path)] = path
            self.combo["values"] = list(self._map.keys())
        self.var.set(os.path.basename(path) if path else "")
        if self.on_change:
            self.on_change(path)


def require_file(path: str, what: str) -> bool:
    """Avertit et renvoie False si le fichier requis est absent."""
    from tkinter import messagebox
    if path and os.path.isfile(path):
        return True
    messagebox.showwarning("Fichier requis", f"Veuillez sélectionner un fichier valide : {what}")
    return False


class Collapsible(tk.Frame):
    """Section repliable : un clic sur l'en-tête affiche / masque `body`, un cadre que l'appelant remplit.
    Usage : adv = Collapsible(carte, "Options avancées"); adv.pack(fill=tk.X); make_row(adv.body)..."""

    def __init__(self, parent, title: str, opened: bool = False, bg=C_BG_CARD):
        super().__init__(parent, bg=bg)
        self._title = title
        self.head = tk.Label(self, bg=bg, fg=C_TEXT_DIM, font=("Segoe UI", 9, "bold"), cursor="hand2", anchor="w")
        self.head.pack(fill=tk.X, pady=(2, 0))
        self.body = tk.Frame(self, bg=bg, padx=14, pady=4)
        self.head.bind("<Button-1>", lambda _e: self.toggle())
        self.head.bind("<Enter>", lambda _e: self.head.configure(fg=C_TEXT))
        self.head.bind("<Leave>", lambda _e: self.head.configure(fg=C_TEXT_DIM))
        self.opened = False
        self.set_open(opened)

    def set_open(self, opened: bool):
        self.opened = bool(opened)
        self.head.configure(text=("▼ " if self.opened else "▶ ") + self._title)
        if self.opened:
            self.body.pack(fill=tk.X)
        else:
            self.body.pack_forget()

    def toggle(self):
        self.set_open(not self.opened)


# --------------------------------------------------------------------------
# Carte verdict de check_capture.py

C_WARN = "#fbbf24"
C_FAIL = "#f87171"
STATUS_COLOR = {"OK": BTN_GREEN, "ATTENTION": C_WARN, "ÉCHEC": C_FAIL}
VERDICTS = {0: ("EXPLOITABLE", BTN_GREEN), 1: ("EXPLOITABLE AVEC RÉSERVES", C_WARN), 2: ("À REFAIRE", BTN_RED)}
_CHECK = re.compile(r"^\s*\[(OK|ATTENTION|ÉCHEC)\s*\]\s(.{28})\s(.*)$")        # format de check_capture.py


def parse_check_capture(lines) -> dict:
    """Découpe la sortie de check_capture.py : en-tête, personnes (contrôles + correction), cause principale,
    notes et niveau du verdict (0 exploitable, 1 avec réserves, 2 à refaire, None si introuvable)."""
    out = {"header": [], "notes": [], "cause": [], "persons": [], "verdict": "", "level": None}
    cur = None
    for raw in lines:
        line = raw.rstrip()
        txt = line.strip()
        if not txt or set(txt) <= {"=", "-"}:
            continue
        m = _CHECK.match(line)
        if m and cur is not None:
            cur["checks"].append([m.group(1), m.group(2).strip(), m.group(3).strip(), ""])
        elif txt.startswith("->") and cur is not None and cur["checks"]:
            cur["checks"][-1][3] = txt[2:].strip()
        elif txt.startswith("PERSONNE"):
            cur = {"title": txt.capitalize(), "checks": []}
            out["persons"].append(cur)
        elif txt.startswith("VERDICT"):
            out["verdict"] = txt.split(":", 1)[-1].strip()
            v = out["verdict"].upper()
            out["level"] = 2 if "REFAIRE" in v else 1 if "RÉSERVES" in v else 0 if "EXPLOITABLE" in v else None
        elif txt.startswith("CAUSE PRINCIPALE"):
            out["cause"].append(txt)
        elif txt.startswith("ATTENTION verticale"):
            out["notes"].append(txt)
        elif cur is None and (".npz :" in txt or txt.startswith("Hauteur de caméra")):
            out["header"].append(txt)
    return out


class VerdictCard(tk.Frame):
    """Carte colorée (vert / orange / rouge) qui affiche le résultat de check_capture.py.
    Brancher : ctx.runner.launch("check_capture.py", args + ["--soft-exit"], on_done=card.show)."""
    WRAP = 860

    def __init__(self, parent, bg=C_BG_SUBCARD):
        super().__init__(parent, bg=bg, highlightbackground=C_BORDER, highlightthickness=1)
        self._bg = bg

    def clear(self):
        for w in self.winfo_children():
            w.destroy()
        self.pack_forget()

    def show(self, rc, lines):
        for w in self.winfo_children():
            w.destroy()
        res = parse_check_capture(lines)
        level = res["level"]
        label, color = VERDICTS.get(level, ("PAS DE VERDICT (voir la console)", BTN_RED))
        tk.Frame(self, bg=color, width=6).pack(side=tk.LEFT, fill=tk.Y)
        body = tk.Frame(self, bg=self._bg, padx=12, pady=8)
        body.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        tk.Label(body, text=f"VERDICT : {label}", bg=self._bg, fg=color, font=("Segoe UI", 11, "bold")).pack(anchor="w")
        for t in res["header"]:
            tk.Label(body, text=t, bg=self._bg, fg=C_TEXT_DIM, font=("Consolas", 8), anchor="w").pack(anchor="w")
        for t in res["cause"] + res["notes"]:
            tk.Label(body, text="⚠ " + t, bg=self._bg, fg=C_WARN, font=("Segoe UI", 9, "bold"), wraplength=self.WRAP,
                     justify="left").pack(anchor="w", pady=(4, 0))
        if level is None:                                   # script planté ou sortie inattendue : dernières lignes utiles
            tail = [x.strip() for x in lines if x.strip()][-3:]
            for t in tail:
                tk.Label(body, text=t, bg=self._bg, fg=C_TEXT_DIM, font=("Consolas", 8), wraplength=self.WRAP,
                         justify="left").pack(anchor="w")
        for p in res["persons"]:
            tk.Label(body, text=p["title"], bg=self._bg, fg=C_TEXT, font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(8, 2))
            for st, name, msg, fix in p["checks"]:
                row = tk.Frame(body, bg=self._bg)
                row.pack(fill=tk.X, pady=1)
                tk.Label(row, text=st, bg=STATUS_COLOR[st], fg="#0b0e14", width=10,
                         font=("Segoe UI", 8, "bold")).pack(side=tk.LEFT, anchor="n", padx=(0, 8))
                txt = tk.Frame(row, bg=self._bg)
                txt.pack(side=tk.LEFT, fill=tk.X, expand=True)
                tk.Label(txt, text=name, bg=self._bg, fg=C_TEXT, font=("Segoe UI", 9, "bold"), anchor="w").pack(anchor="w")
                tk.Label(txt, text=msg, bg=self._bg, fg=C_TEXT_DIM, font=("Segoe UI", 9), wraplength=self.WRAP,
                         justify="left", anchor="w").pack(anchor="w")
                if fix:
                    tk.Label(txt, text="→ " + fix, bg=self._bg, fg=STATUS_COLOR[st], font=("Segoe UI", 9),
                             wraplength=self.WRAP, justify="left", anchor="w").pack(anchor="w")
        self.pack(fill=tk.X, pady=(8, 0))


# --------------------------------------------------------------------------
# Carte « résumé du nettoyage » (sortie de clean_skeleton.py)

def parse_clean_skeleton(lines) -> dict:
    """Extrait les indicateurs de la sortie de clean_skeleton.py : avertissement sol, par personne (trames, biais du
    tronc, os retenus, déplacement moyen...) et chemins des fichiers produits."""
    out = {"floor": [], "persons": [], "file": "", "figure": ""}
    cur, in_warn, in_bones = None, False, False
    for raw in lines:
        txt = raw.strip()
        if not txt or set(txt) <= {"=", "-"}:
            continue
        if set(txt) <= {"!"}:
            in_warn = not in_warn and not out["floor"]
            continue
        if in_warn:
            out["floor"].append(txt.removeprefix("ATTENTION :").strip())
            continue
        m = re.search(r"biais d'inclinaison.*?:\s*([+-]?[\d.]+)°.*retiré sur (\d+) trames", txt)
        if m:
            out["bias"] = (float(m.group(1)), int(m.group(2)))
            continue
        if txt.startswith("PERSONNE"):
            cur = {"title": txt.capitalize(), "bones": [], "error": ""}
            out["persons"].append(cur)
            in_bones = False
            continue
        if txt.startswith("Fichier nettoyé :"):
            out["file"] = txt.split(":", 1)[1].strip()
        elif txt.startswith("Figure de contrôle :"):
            out["figure"] = txt.split(":", 1)[1].strip()
        if cur is None:
            continue
        if txt.startswith("ERREUR"):
            cur["error"] = txt
        m = re.match(r"trames : (\d+) présentes -> (\d+) conservées ; écartées : (\d+) .*?\+ (\d+)", txt)
        if m:
            cur["present"], cur["kept"] = int(m.group(1)), int(m.group(2))
            cur["dropped"] = int(m.group(3)) + int(m.group(4))
        m = re.match(r"trames écartées car hanches.*: (\d+)$", txt)
        if m:
            cur["too_close"] = int(m.group(1))
        m = re.match(r"mesures aberrantes neutralisées : (\d+)", txt)
        if m:
            cur["outliers"] = int(m.group(1))
        if txt.startswith("calibration des os :"):
            cur["calib"] = txt.split(":", 1)[1].strip()
        if txt.startswith("T-poses trouvées"):
            cur["tposes"] = txt.split(":", 1)[1].strip()
        m = re.search(r"déplacement moyen.*?:\s*([\d.]+) cm \(95 % des cas < ([\d.]+) cm\)", txt)
        if m:
            cur["shift"] = (float(m.group(1)), float(m.group(2)))
        if txt.startswith("longueurs d'os retenues"):
            in_bones = True
            continue
        if in_bones:
            m = re.match(r"(.+?)\s+(\d+\.\d) cm$", txt)
            if m:
                cur["bones"].append((m.group(1).strip(), float(m.group(2))))
            else:
                in_bones = False
    return out


def clean_assessment(rc, res: dict):
    """(niveau 0/1/2, [raisons]) d'après les indicateurs. Seuils indicatifs, réglés sur les clips d'essai."""
    reasons, level = [], 0

    def bad(lv, msg):
        nonlocal level
        level = max(level, lv)
        reasons.append(msg)

    if rc != 0 or not res["persons"]:
        return 2, ["le nettoyage s'est arrêté avec une erreur : voir la console"]
    if res["floor"]:
        bad(1, "sol / hauteur de caméra : " + " ".join(res["floor"]))
    if res.get("bias") and abs(res["bias"][0]) > 10:
        bad(1, f"biais d'inclinaison du tronc de {res['bias'][0]:+.1f}° corrigé après coup : hanches mal mesurées")
    for p in res["persons"]:
        who = p["title"] + " : "
        if p["error"]:
            bad(2, who + p["error"])
            continue
        if p.get("present"):
            ratio = p["kept"] / p["present"]
            if ratio < 0.5:
                bad(2, who + f"seulement {100 * ratio:.0f} % des trames conservées")
            elif ratio < 0.85:
                bad(1, who + f"{100 * ratio:.0f} % des trames conservées")
        if p.get("shift") and p["shift"][0] > 8:
            bad(1, who + f"le nettoyage a déplacé le squelette de {p['shift'][0]:.1f} cm en moyenne (mesure peu fiable)")
        if "NON calibrées" in p.get("calib", ""):
            bad(1, who + "jambes non calibrées (pas de T-pose)")
        b = dict(p["bones"])
        neck, torso = b.get("cou (épaules -> tête)"), b.get("torse (bassin -> épaules)")
        if neck and torso and not 0.22 <= neck / torso <= 0.45:
            bad(1, who + f"cou de {neck:.0f} cm pour un torse de {torso:.0f} cm : proportions suspectes")
    return level, reasons


class CleanCard(tk.Frame):
    """Résumé du nettoyage (clean_skeleton.py) : niveau coloré, raisons, trames, os retenus, bouton figure.
    Brancher : ctx.runner.launch("clean_skeleton.py", args, on_success, on_done=card.show)."""
    WRAP = 860
    TITLES = {0: ("NETTOYAGE TERMINÉ — SQUELETTE COHÉRENT", BTN_GREEN), 1: ("NETTOYAGE TERMINÉ — À CONTRÔLER SUR LA FIGURE", C_WARN),
              2: ("NETTOYAGE ÉCHOUÉ OU TRÈS DÉGRADÉ", BTN_RED)}

    def __init__(self, parent, bg=C_BG_SUBCARD):
        super().__init__(parent, bg=bg, highlightbackground=C_BORDER, highlightthickness=1)
        self._bg = bg

    def clear(self):
        for w in self.winfo_children():
            w.destroy()
        self.pack_forget()

    def _line(self, parent, text, fg=C_TEXT_DIM, bold=False, **kw):
        tk.Label(parent, text=text, bg=self._bg, fg=fg, font=("Segoe UI", 9, "bold" if bold else "normal"),
                 wraplength=self.WRAP, justify="left", anchor="w").pack(anchor="w", **kw)

    def show(self, rc, lines):
        for w in self.winfo_children():
            w.destroy()
        res = parse_clean_skeleton(lines)
        level, reasons = clean_assessment(rc, res)
        title, color = self.TITLES[level]
        tk.Frame(self, bg=color, width=6).pack(side=tk.LEFT, fill=tk.Y)
        body = tk.Frame(self, bg=self._bg, padx=12, pady=8)
        body.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        tk.Label(body, text=title, bg=self._bg, fg=color, font=("Segoe UI", 11, "bold")).pack(anchor="w")
        for r in reasons:
            self._line(body, "⚠ " + r, fg=C_WARN, bold=True, pady=(3, 0))
        for p in res["persons"]:
            self._line(body, p["title"], fg=C_TEXT, bold=True, pady=(8, 1))
            if p.get("present"):
                extra = f" (dont {p['too_close']} trop près de la caméra)" if p.get("too_close") else ""
                self._line(body, f"Trames : {p['kept']} conservées sur {p['present']} présentes, {p['dropped']} écartées{extra}")
            if p.get("tposes"):
                self._line(body, f"T-pose utilisée pour calibrer les os : {p['tposes']}")
            if p.get("outliers") is not None:
                self._line(body, f"Mesures aberrantes neutralisées : {p['outliers']}")
            if p.get("shift"):
                self._line(body, f"Déplacement moyen mesure → résultat : {p['shift'][0]:.1f} cm (95 % < {p['shift'][1]:.1f} cm)")
            if p["bones"]:
                self._line(body, "Os retenus : " + " · ".join(f"{n.split(' (')[0]} {v:.0f} cm" for n, v in p["bones"]))
        if res.get("bias"):
            self._line(body, f"Biais d'inclinaison du tronc retiré : {res['bias'][0]:+.1f}° sur {res['bias'][1]} trames", pady=(6, 0))
        if res["file"]:
            self._line(body, "Fichier : " + res["file"].replace("\\", "/").rsplit("/", 1)[-1], fg=C_TEXT, pady=(6, 0))
        if res["figure"]:
            StudioButton(body, "Ouvrir la figure de contrôle", lambda p=res["figure"]: open_path_in_os(p),
                         color=BTN_BLUE).pack(anchor="w", pady=(6, 0))
        self.pack(fill=tk.X, pady=(8, 0))
