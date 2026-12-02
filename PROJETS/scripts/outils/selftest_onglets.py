# -*- coding: utf-8 -*-
"""
selftest_onglets.py - Vérifie statiquement que les onglets 2 et 4 appellent des scripts et des options qui existent.

    python outils\\selftest_onglets.py

Pour l'intégrer à selftest.py : importer `run()` (renvoie le nombre d'échecs) et l'appeler.
"""
import os, py_compile, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))      # ...\scripts
MODULES = os.path.join(ROOT, "orbbec_studio", "modules")

# script lancé par l'UI -> (fichier où chercher les options, options utilisées par l'onglet)
EXPECT = [
    ("extract_skeleton.py", "extract_skeleton.py",
     ["--detector", "--max-persons", "--yolo-model", "--conf", "--start", "--end", "--step", "--camera-height", "--preview"]),
    ("clean_skeleton.py", "clean_skeleton.py", ["--no-tpose", "--assume-level", "--cutoff-scale", "--camera-height"]),
    ("check_capture.py", "check_capture.py", ["--height", "--camera-height"]),
    ("make_model.py", "make_model.py", ["--blender"]),
    ("make_model.py", os.path.join("modeles3d", "npz_to_model.py"), ["--model", "--person", "--lift", "--no-scale", "--fbx", "--glb", "--hand-scale", "--foot-scale"]),
    ("export_bvh.py", "export_bvh.py", ["--person", "--lift", "--units", "--axes", "--smooth"]),
    ("make_blend.py", "make_blend.py", ["--blender"]),
    ("make_blend.py", os.path.join("modeles3d", "npz_to_blend.py"), ["--person", "--lift", "--camera-height", "--fbx", "--glb"]),
]


def _text(source: str) -> str | None:
    """Texte du fichier à la racine ET de ses homonymes dans les sous-dossiers (lanceur + vraie implémentation)."""
    base, out = os.path.basename(source), []
    for d, dirs, files in os.walk(ROOT):
        dirs[:] = [x for x in dirs if not x.startswith(".") and x not in ("__pycache__", "outils")]
        if base in files:
            out.append(open(os.path.join(d, base), encoding="utf-8", errors="replace").read())
    return "\n".join(out) if out else None


def run() -> int:
    fails = 0

    def check(ok, msg):
        nonlocal fails
        print(("  OK     " if ok else "  ÉCHEC  ") + msg)
        fails += 0 if ok else 1

    print("Onglets 2 et 4 : compilation")
    for name in ("extract_module.py", "rig_module.py"):
        path = os.path.join(MODULES, name)
        try:
            py_compile.compile(path, doraise=True)
            check(True, name)
        except Exception as exc:
            check(False, f"{name} : {exc}")

    print("Onglets 2 et 4 : scripts lancés et options")
    seen = set()
    for launcher, source, flags in EXPECT:
        if launcher not in seen:
            seen.add(launcher)
            check(os.path.isfile(os.path.join(ROOT, launcher)), f"lanceur présent : {launcher}")
        text = _text(source)
        if text is None:
            check(False, f"fichier introuvable : {source}")
            continue
        for f in flags:
            check(f in text, f"{source} accepte {f}")
    return fails


if __name__ == "__main__":
    n = run()
    print(f"\n{'Tout est OK' if n == 0 else str(n) + ' échec(s)'}")
    sys.exit(1 if n else 0)
