# -*- coding: utf-8 -*-
"""
apply_patch.py - Applique un patch .zip (fichiers + manifest.json) dans le dossier scripts, en une commande.

    python outils\\apply_patch.py PATCH.zip                 # applique
    python outils\\apply_patch.py PATCH.zip --dry-run       # montre ce qui serait fait, n'écrit rien
Options : --no-backup (pas de copie des fichiers remplacés ; utile avec Git) | --allow-shared (autorise les fichiers partagés gelés)
          | --root DOSSIER (racine « scripts » ; défaut : le dossier parent de outils\\)

Le zip contient les fichiers à leur chemin RELATIF à scripts\\ (ex. modeles3d/check_model.py : le chemin dans le zip EST la destination)
et un manifest.json : {"name": "...", "files": [{"path": "...", "sha256": "..."}], "delete": ["chemin"], "selftest": ["rig"], "notes": "..."}

Sécurité / robustesse :
  - tout est vérifié AVANT d'écrire : manifest, sommes sha256, chemins (pas de « .. », pas de chemin absolu), syntaxe des .py ;
  - les fichiers partagés gelés (CONTRAT.md : app, theme, widgets, runner, paths, context, module, registry, orbbec_studio.py) sont REFUSÉS
    sauf --allow-shared ;
  - les fichiers remplacés sont copiés dans scripts\\_patch_backup\\AAAAMMJJ-HHMMSS\\ (à ajouter au .gitignore) ;
  - les fins de ligne du fichier existant sont conservées (CRLF reste CRLF) : pas de diff Git parasite ;
  - écriture atomique (fichier temporaire puis remplacement).
Python standard uniquement.
"""
import argparse, hashlib, json, os, shutil, sys, tempfile, zipfile
from datetime import datetime

SHARED = {"orbbec_studio/app.py", "orbbec_studio/theme.py", "orbbec_studio/widgets.py", "orbbec_studio/runner.py",
          "orbbec_studio/paths.py", "orbbec_studio/context.py", "orbbec_studio/module.py", "orbbec_studio/modules/registry.py",
          "orbbec_studio.py"}
TEXT_EXT = (".py", ".md", ".txt", ".json", ".bat")


def fail(msg):
    print(f"ERREUR : {msg}\nRien n'a été modifié.")
    sys.exit(1)


def clean_rel(p):
    """Chemin relatif propre (séparateurs /) ou None s'il est dangereux."""
    q = p.replace("\\", "/")
    if q.startswith("/") or (len(q) > 1 and q[1] == ":") or any(part in ("..", "") for part in q.split("/")):
        return None
    return q


def normalize_eol(data: bytes, rel: str, existing: bytes | None) -> bytes:
    """Le fichier existant en CRLF reste en CRLF (sinon on garde le contenu du patch tel quel)."""
    if existing is not None and rel.lower().endswith(TEXT_EXT) and b"\r\n" in existing:
        return data.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
    return data


def main():
    ap = argparse.ArgumentParser(description="Applique un patch .zip dans le dossier scripts")
    ap.add_argument("zip")
    ap.add_argument("--root", default=None)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-backup", action="store_true")
    ap.add_argument("--allow-shared", action="store_true")
    a = ap.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    root = os.path.abspath(a.root or os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    if not os.path.isdir(root):
        fail(f"dossier racine introuvable : {root}")
    if not os.path.isfile(a.zip):
        fail(f"fichier introuvable : {a.zip}")
    try:
        zf = zipfile.ZipFile(a.zip)
    except zipfile.BadZipFile:
        fail("ce n'est pas un zip valide")
    if "manifest.json" not in zf.namelist():
        fail("manifest.json absent du zip")
    try:
        man = json.loads(zf.read("manifest.json").decode("utf-8"))
    except Exception as exc:
        fail(f"manifest.json illisible : {exc}")
    files, deletes = man.get("files", []), man.get("delete", [])
    if not files and not deletes:
        fail("le manifest ne liste aucun fichier")

    # ---- vérifications (rien n'est écrit)
    plan, problems = [], []
    for ent in files:
        rel = clean_rel(ent.get("path", ""))
        if rel is None:
            problems.append(f"chemin refusé : {ent.get('path')!r}")
            continue
        if rel not in zf.namelist():
            problems.append(f"listé dans le manifest mais absent du zip : {rel}")
            continue
        data = zf.read(rel)
        if hashlib.sha256(data).hexdigest() != ent.get("sha256"):
            problems.append(f"somme sha256 différente (zip corrompu ou modifié) : {rel}")
            continue
        if rel in SHARED and not a.allow_shared:
            problems.append(f"fichier PARTAGÉ gelé (CONTRAT.md) : {rel}  -> relancez avec --allow-shared si c'est voulu")
            continue
        if rel.endswith(".py"):
            try:
                compile(data, rel, "exec")
            except SyntaxError as exc:
                problems.append(f"erreur de syntaxe dans {rel} ligne {exc.lineno} : {exc.msg}")
                continue
        dest = os.path.normpath(os.path.join(root, rel))
        if os.path.commonpath([root, dest]) != root:
            problems.append(f"destination hors de la racine : {rel}")
            continue
        existing = open(dest, "rb").read() if os.path.isfile(dest) else None
        final = normalize_eol(data, rel, existing)
        status = "NOUVEAU" if existing is None else ("IDENTIQUE" if existing == final else "MODIFIÉ")
        plan.append((rel, dest, final, status, existing))
    todel = []
    for p in deletes:
        rel = clean_rel(p)
        if rel is None or (rel in SHARED and not a.allow_shared):
            problems.append(f"suppression refusée : {p!r}")
            continue
        dest = os.path.normpath(os.path.join(root, rel))
        if os.path.isfile(dest) and os.path.commonpath([root, dest]) == root:
            todel.append((rel, dest))
    extra = [n for n in zf.namelist() if n != "manifest.json" and not n.endswith("/") and n not in {e.get("path") for e in files}]

    print(f"Patch : {man.get('name', os.path.basename(a.zip))}  ->  {root}")
    if man.get("notes"):
        print("Notes :", man["notes"])
    for rel, _, _, status, _ in plan:
        print(f"  {status:<10} {rel}")
    for rel, _ in todel:
        print(f"  {'SUPPRIMÉ':<10} {rel}")
    for n in extra:
        print(f"  ignoré (absent du manifest) : {n}")
    if problems:
        print()
        for p in problems:
            print("  PROBLÈME :", p)
        fail("patch refusé (voir ci-dessus)")
    if a.dry_run:
        print("\n(essai à blanc : rien n'a été écrit)")
        return

    # ---- application
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    bdir = os.path.join(root, "_patch_backup", stamp)
    written = 0
    for rel, dest, final, status, existing in plan:
        if status == "IDENTIQUE":
            continue
        if existing is not None and not a.no_backup:
            os.makedirs(os.path.dirname(os.path.join(bdir, rel)), exist_ok=True)
            shutil.copy2(dest, os.path.join(bdir, rel))
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(dest), suffix=".tmp")
        with os.fdopen(fd, "wb") as f:
            f.write(final)
        os.replace(tmp, dest)
        written += 1
    for rel, dest in todel:
        if not a.no_backup:
            os.makedirs(os.path.dirname(os.path.join(bdir, rel)), exist_ok=True)
            shutil.copy2(dest, os.path.join(bdir, rel))
        os.remove(dest)
    print(f"\n{written} fichier(s) écrit(s), {len(todel)} supprimé(s), {sum(1 for p in plan if p[3] == 'IDENTIQUE')} déjà à jour.")
    if written and not a.no_backup:
        print(f"Sauvegarde des fichiers remplacés : {bdir}")
    if man.get("selftest"):
        print("Vérification conseillée : python outils\\selftest_onglets.py " + " ".join(man["selftest"]))


if __name__ == "__main__":
    main()
