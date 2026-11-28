# -*- coding: utf-8 -*-
"""
reorganiser.py - Regroupe les scripts de PROJETS\\scripts\\ par fonction (étape 1 de la réorganisation).

À lancer depuis PROJETS\\scripts\\ (n'importe quel Python, pas besoin de Blender) :

    python reorganiser.py                 SIMULATION : liste tout ce qui serait fait, ne modifie rien
    python reorganiser.py --apply         déplace, corrige les chemins, crée les lanceurs, lance les contrôles
    python reorganiser.py --apply --no-git        déplace avec shutil au lieu de « git mv »
    python reorganiser.py --check         rejoue seulement les contrôles (syntaxe, lanceurs, selftest)
    python reorganiser.py --undo          remet tout comme avant (depuis la sauvegarde)

Rien n'est supprimé. Avant toute modification, chaque fichier touché est copié dans _avant_reorganisation\\ ;
le journal reorganisation_log.json permet l'annulation. Faites un « git commit » avant --apply.

Nouvelle organisation (les dossiers orbbec_core, orbbec_export, orbbec_player, orbbec_studio, models ne bougent pas) :
    racine            orbbec_studio.py, orbbec_play_bag.py, orbbec_trim_bag.py, sdk_loader.py (importés ailleurs)
                      + lanceurs : extract_skeleton.py, clean_skeleton.py, check_capture.py, make_blend.py, make_model.py
    bag\\              bag_info.py, diag_bag.py
    extraction\\       extract_skeleton.py, clean_skeleton.py, check_capture.py, skeleton_report.py, regress.py, regress_baseline.json
    modeles3d\\        rigmotion.py, npz_to_blend.py, npz_to_model.py, make_blend.py, make_model.py, analyze_rig.py, fix_rig.py
    outils\\           check_env.py, selftest.py
"""
import argparse, ast, json, os, shutil, subprocess, sys
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
BACKUP = os.path.join(HERE, "_avant_reorganisation")
LOG = os.path.join(HERE, "reorganisation_log.json")

MOVES = {
    "extraction": ["extract_skeleton.py", "clean_skeleton.py", "check_capture.py", "skeleton_report.py", "regress.py",
                   "regress_baseline.json"],
    "modeles3d": ["rigmotion.py", "npz_to_blend.py", "npz_to_model.py", "make_blend.py", "make_model.py",
                  "analyze_rig.py", "fix_rig.py"],
    "bag": ["bag_info.py", "diag_bag.py"],
    "outils": ["check_env.py", "selftest.py"],
}
LAUNCHERS = {"extract_skeleton.py": "extraction", "clean_skeleton.py": "extraction", "check_capture.py": "extraction",
             "make_blend.py": "modeles3d", "make_model.py": "modeles3d"}
# scripts qui doivent voir la racine scripts\ (orbbec_core, sdk_loader...) : bootstrap inséré après le docstring
NEEDS_ROOT = {"extraction/extract_skeleton.py", "extraction/clean_skeleton.py", "extraction/check_capture.py",
              "extraction/skeleton_report.py", "extraction/regress.py", "bag/bag_info.py", "bag/diag_bag.py",
              "outils/check_env.py", "outils/selftest.py"}
EXTRA_PATH = {"outils/selftest.py": "modeles3d"}                      # selftest importe aussi rigmotion
# remplacements de texte : (ancien, nouveau, occurrences attendues)
REPLACE = {
    "extraction/extract_skeleton.py": [("here = os.path.dirname(os.path.abspath(__file__))", "here = ROOT_DIR", 1)],
    "outils/check_env.py": [("here = os.path.dirname(os.path.abspath(__file__))", "here = ROOT_DIR", 1)],
    "bag/diag_bag.py": [("setup_sdk_paths(__file__, verbose=True)",
                         "setup_sdk_paths(_os.path.join(ROOT_DIR, \"diag_bag.py\"), verbose=True)", 1)],
    "modeles3d/npz_to_blend.py": [('"..", "exports"', '"..", "..", "exports"', 1)],
    "modeles3d/npz_to_model.py": [('"..", "exports"', '"..", "..", "exports"', 1)],
}
OLD_INSERT = "sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))"   # remplacé dans les scripts qui reçoivent le bootstrap

LAUNCHER = '''# -*- coding: utf-8 -*-
"""Lanceur : exécute {rel}. Même ligne de commande qu'avant ; le travail est dans le sous-dossier."""
import os, runpy, sys

_real = os.path.join(os.path.dirname(os.path.abspath(__file__)), "{folder}", "{name}")
sys.argv[0] = _real
runpy.run_path(_real, run_name="__main__")
'''

LISEZMOI = """# PROJETS\\scripts - organisation

| Dossier / fichier | Rôle |
| :-- | :-- |
| `orbbec_studio.py`, `orbbec_play_bag.py` | Interface Studio et lecteur de .bag (lanceurs d'applications) |
| `extract_skeleton.py`, `clean_skeleton.py`, `check_capture.py` | Lanceurs : extraction .bag -> .npz, nettoyage, verdict (code dans `extraction\\`) |
| `make_blend.py`, `make_model.py` | Lanceurs : .npz -> mannequin .blend ; .npz -> modèle existant (code dans `modeles3d\\`) |
| `extraction\\` | Données de mouvement : extraction, nettoyage, contrôle, rapport, non-régression |
| `modeles3d\\` | Modèles 3D : rigmotion (calcul), scripts Blender, analyse/correction de rig |
| `bag\\` | Outils sur les fichiers .bag : bag_info, diag_bag |
| `outils\\` | check_env (environnement), selftest (tests) |
| `orbbec_core\\`, `orbbec_export\\`, `orbbec_player\\`, `orbbec_studio\\`, `models\\` | Paquets et poids de modèles (inchangés) |
| `orbbec_trim_bag.py`, `sdk_loader.py` | Importés par d'autres modules : laissés à la racine |

Les commandes gardent leurs noms depuis `scripts\\` : `python extract_skeleton.py ...`, `python make_model.py ...`.
Les autres : `python extraction\\skeleton_report.py ...`, `python extraction\\regress.py ...`, `python outils\\selftest.py`,
`python bag\\bag_info.py ...`, `python outils\\check_env.py`.
"""


def newline_of(text):
    return "\r\n" if "\r\n" in text else "\n"


def read(path):
    with open(path, "r", encoding="utf-8", newline="") as f:
        return f.read()


def write(path, text):
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)


def bootstrap_block(rel, nl):
    lines = ["# --- ajouté par reorganiser.py : la racine scripts\\ (orbbec_core, sdk_loader...) doit être sur sys.path ---",
             "import os as _os, sys as _sys",
             "ROOT_DIR = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))",
             "if ROOT_DIR not in _sys.path:",
             "    _sys.path.insert(0, ROOT_DIR)"]
    if rel in EXTRA_PATH:
        lines += [f"_sys.path.insert(0, _os.path.join(ROOT_DIR, \"{EXTRA_PATH[rel]}\"))"]
    lines += ["# ---------------------------------------------------------------------------------------------"]
    return nl.join(lines) + nl


def insert_after_docstring(text, block):
    nl = newline_of(text)
    lines = text.splitlines(keepends=True)
    idx = 0
    try:
        tree = ast.parse(text)
        if tree.body and isinstance(tree.body[0], ast.Expr) and isinstance(getattr(tree.body[0], "value", None), ast.Constant) \
                and isinstance(tree.body[0].value.value, str):
            idx = tree.body[0].end_lineno
        else:
            while idx < len(lines) and lines[idx].lstrip().startswith("#"):
                idx += 1
    except SyntaxError:
        idx = 0
    if idx and not lines[idx - 1].endswith(("\n", "\r")):
        lines[idx - 1] += nl
    return "".join(lines[:idx]) + block + "".join(lines[idx:])


def patched(rel, text, notes):
    """Applique bootstrap + remplacements. notes : liste de messages."""
    out = text
    nl = newline_of(out)
    if rel in NEEDS_ROOT:
        out = insert_after_docstring(out, bootstrap_block(rel, nl))
        n = out.count(OLD_INSERT)
        if n:
            out = out.replace(OLD_INSERT, "# (chemin de la racine ajouté plus haut)")
            notes.append(f"ancienne ligne sys.path remplacée ({n})")
        notes.append("bootstrap ROOT_DIR inséré")
    for old, new, expected in REPLACE.get(rel, []):
        c = out.count(old)
        if c != expected:
            notes.append(f"ATTENTION : motif attendu {expected} fois, trouvé {c} fois : {old!r} (fichier non patché pour ce motif)")
            continue
        out = out.replace(old, new)
        notes.append(f"chemin corrigé : {old} -> {new}")
    return out


def find_git_root(start):
    cur = start
    for _ in range(6):
        if os.path.isdir(os.path.join(cur, ".git")):
            return cur
        nxt = os.path.dirname(cur)
        if nxt == cur:
            break
        cur = nxt
    return None


def move_file(src, dst, use_git, git_root):
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    if use_git and git_root and shutil.which("git"):
        try:
            r = subprocess.run(["git", "-C", git_root, "mv", os.path.relpath(src, git_root), os.path.relpath(dst, git_root)],
                               capture_output=True, text=True)
            if r.returncode == 0:
                return "git mv"
        except OSError:
            pass
    shutil.move(src, dst)
    return "déplacé"


def plan():
    items, problems = [], []
    for folder, names in MOVES.items():
        for n in names:
            src, dst = os.path.join(HERE, n), os.path.join(HERE, folder, n)
            if os.path.isfile(src) and os.path.exists(dst):
                problems.append(f"{folder}\\{n} existe déjà : {n} ignoré")
            elif os.path.isfile(src):
                items.append(("move", n, folder))
            elif os.path.isfile(dst):
                items.append(("deja", n, folder))
            else:
                problems.append(f"{n} introuvable dans la racine : ignoré")
    return items, problems


def do_apply(args):
    items, problems = plan()
    git_root = find_git_root(HERE) if not args.no_git else None
    if git_root and not shutil.which("git"):
        print(f"NB : dépôt git trouvé ({git_root}) mais la commande « git » est introuvable dans le PATH : déplacements avec shutil.")
        print("     (git détectera quand même les renommages au prochain « git add -A »).")
        git_root = None
    print("=" * 76)
    print(f"{'APPLICATION' if args.apply else 'SIMULATION (rien ne change ; ajoutez --apply)'} | dossier : {HERE}")
    print(f"git : {'dépôt trouvé ' + git_root if git_root else 'non utilisé (shutil)'}")
    print("=" * 76)
    for p in problems:
        print("  [!]", p)
    log = {"date": datetime.now().isoformat(timespec="seconds"), "moves": [], "launchers": [], "patched": []}
    for kind, n, folder in items:
        rel = f"{folder}/{n}"
        if kind == "deja":
            print(f"  [déjà] {folder}\\{n}")
            continue
        src, dst = os.path.join(HERE, n), os.path.join(HERE, folder, n)
        notes = []
        text = read(src) if n.endswith(".py") else None
        new_text = patched(rel, text, notes) if text is not None else None
        print(f"  [{'MOVE' if args.apply else 'move'}] {n}  ->  {folder}\\{n}")
        for note in notes:
            print(f"           . {note}")
        if not args.apply:
            continue
        bk = os.path.join(BACKUP, n)
        os.makedirs(BACKUP, exist_ok=True)
        shutil.copy2(src, bk)
        how = move_file(src, dst, not args.no_git, git_root)
        if new_text is not None and new_text != text:
            write(dst, new_text)
            log["patched"].append(rel)
        log["moves"].append({"from": n, "to": rel, "backup": os.path.relpath(bk, HERE), "how": how})
        with open(LOG, "w", encoding="utf-8") as f:
            json.dump(log, f, ensure_ascii=False, indent=1)
    for n, folder in LAUNCHERS.items():
        path = os.path.join(HERE, n)
        exists_real = os.path.isfile(os.path.join(HERE, folder, n)) or any(i[1] == n for i in items)
        if not exists_real:
            continue
        if os.path.exists(path) and not args.apply:
            print(f"  [!] {n} existe encore à la racine (sera remplacé par un lanceur)")
        print(f"  [{'LANCEUR' if args.apply else 'lanceur'}] {n}  ->  {folder}\\{n}")
        if args.apply:
            if os.path.exists(path):
                bk = os.path.join(BACKUP, n)
                if not os.path.exists(bk):
                    shutil.copy2(path, bk)
            write(path, LAUNCHER.format(rel=f"{folder}\\{n}", folder=folder, name=n).replace("\n", "\r\n"))
            log["launchers"].append(n)
    if args.apply:
        lm = os.path.join(HERE, "LISEZMOI.md")
        if not os.path.exists(lm):
            write(lm, LISEZMOI)
            log["created"] = ["LISEZMOI.md"]
        with open(LOG, "w", encoding="utf-8") as f:
            json.dump(log, f, ensure_ascii=False, indent=1)
        print("-" * 76)
        print(f"Journal : {LOG}\nSauvegarde des originaux : {BACKUP}")
        check(log)
    else:
        print("-" * 76)
        print("Simulation terminée. Relancez avec --apply pour appliquer (pensez à un git commit avant).")
    return 0


ENV_UTF8 = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")


def run(cmd, label, timeout=300):
    try:
        r = subprocess.run(cmd, cwd=HERE, capture_output=True, text=True, timeout=timeout, encoding="utf-8", errors="replace",
                           env=ENV_UTF8)
    except Exception as e:
        print(f"  [ÉCHEC] {label} : {e}")
        return False
    ok = r.returncode == 0
    tail = (r.stdout + r.stderr).strip().splitlines()[-2:]
    print(f"  [{' OK ' if ok else 'ÉCHEC'}] {label}" + ("" if ok else "\n           " + "\n           ".join(tail)))
    return ok


def check(log):
    print("-" * 76)
    print("Contrôles :")
    ok = True
    for m in log["moves"]:
        if m["to"].endswith(".py"):
            ok &= run([sys.executable, "-m", "py_compile", os.path.join(HERE, *m["to"].split("/"))], f"syntaxe {m['to']}")
    for n in log["launchers"]:
        ok &= run([sys.executable, os.path.join(HERE, n), "--help"], f"lanceur {n} --help")
    st = os.path.join(HERE, "outils", "selftest.py")
    if os.path.isfile(st):
        r = subprocess.run([sys.executable, st], cwd=HERE, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           env=ENV_UTF8)
        last = (r.stdout.strip().splitlines() or ["(pas de sortie)"])[-1]
        print(f"  [{' OK ' if r.returncode == 0 else 'ÉCHEC'}] outils\\selftest.py : {last}")
        if r.returncode != 0 and r.stderr.strip():
            print("           " + "\n           ".join(r.stderr.strip().splitlines()[-4:]))
        ok &= r.returncode == 0
    print("=" * 76)
    print("RÉSULTAT :", "tout est OK" if ok else "au moins un contrôle a échoué : envoyez cette sortie ; --undo remet l'état d'avant")


def do_undo():
    if not os.path.isfile(LOG):
        print("Aucun journal (reorganisation_log.json) : rien à annuler.")
        return 1
    log = json.load(open(LOG, encoding="utf-8"))
    for n in log["launchers"]:
        p = os.path.join(HERE, n)
        if os.path.isfile(p):
            os.remove(p)
            print(f"  lanceur retiré : {n}")
    for m in log["moves"]:
        dst = os.path.join(HERE, *m["to"].split("/"))
        src = os.path.join(HERE, m["from"])
        bk = os.path.join(HERE, m["backup"])
        if os.path.isfile(dst):
            shutil.move(dst, src)
        if os.path.isfile(bk):
            shutil.copy2(bk, src)                                 # contenu d'origine (annule les corrections de chemins)
        print(f"  restauré : {m['from']}")
    for d in MOVES:
        p = os.path.join(HERE, d)
        if os.path.isdir(p) and not [f for f in os.listdir(p) if f != "__pycache__"]:
            shutil.rmtree(p)
    os.remove(LOG)
    print("Annulation terminée (la sauvegarde _avant_reorganisation\\ est conservée ; LISEZMOI.md aussi).")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Réorganise PROJETS\\scripts\\ (simulation par défaut)")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--undo", action="store_true")
    ap.add_argument("--no-git", action="store_true")
    ap.add_argument("--check", action="store_true", help="rejoue seulement les contrôles (après une application)")
    a = ap.parse_args()
    if a.check:
        if not os.path.isfile(LOG):
            sys.exit("Pas de journal : rien à contrôler.")
        check(json.load(open(LOG, encoding="utf-8")))
        sys.exit(0)
    sys.exit(do_undo() if a.undo else do_apply(a))
