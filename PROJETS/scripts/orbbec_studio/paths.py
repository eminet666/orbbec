"""Chemins du projet et utilitaires fichiers/dossiers."""
import glob
import os
import subprocess
import sys
from tkinter import messagebox

SCRIPT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # ...\PROJETS\scripts


def _find_projets_dir() -> str:
    """PROJETS = dossier qui contient captures\\bag. Variable d'environnement ORBBEC_PROJETS prioritaire,
    sinon on remonte depuis scripts\\ et on prend le premier dossier ayant captures\\bag."""
    env = os.environ.get("ORBBEC_PROJETS", "")
    if env and os.path.isdir(env):
        return os.path.abspath(env)
    cur = SCRIPT_DIR
    for _ in range(4):
        if os.path.isdir(os.path.join(cur, "captures", "bag")):
            return cur
        cur = os.path.dirname(cur)
    return os.path.dirname(SCRIPT_DIR)


PROJETS_DIR = _find_projets_dir()

DIR_CAPTURES_BAG = os.path.join(PROJETS_DIR, "captures", "bag")
DIR_CAPTURES_NPX = os.path.join(PROJETS_DIR, "captures", "npx")
DIR_CAPTURES_TXT = os.path.join(PROJETS_DIR, "captures", "txt")
DIR_EXPORTS_BLEND = os.path.join(PROJETS_DIR, "exports", "blend")
DIR_EXPORTS_FBX = os.path.join(PROJETS_DIR, "exports", "fbx")
DIR_EXPORTS_GLB = os.path.join(PROJETS_DIR, "exports", "glb")
DIR_EXPORTS_OBJ = os.path.join(PROJETS_DIR, "exports", "obj")
DIR_EXPORTS_BVH = os.path.join(PROJETS_DIR, "exports", "bvh")
DIR_MODELS = os.path.join(PROJETS_DIR, "assets", "3Dmodels")     # modèles riggés (Y_Bot, Rigify perso...)
DIR_ARCHIVES = os.path.join(PROJETS_DIR, "archives")

ALL_PROJECT_DIRS = [
    ("captures\\bag", DIR_CAPTURES_BAG, "Enregistrements bruts et découpés (.bag)"),
    ("captures\\npx", DIR_CAPTURES_NPX, "Squelettes 3D et séquences nuages (.npz)"),
    ("captures\\txt", DIR_CAPTURES_TXT, "Nuages de points trame unique (.txt)"),
    ("exports\\blend", DIR_EXPORTS_BLEND, "Scènes Blender riggées et animées (.blend)"),
    ("exports\\fbx", DIR_EXPORTS_FBX, "Animations FBX (Unity / Unreal / TouchDesigner)"),
    ("exports\\glb", DIR_EXPORTS_GLB, "Modèles glTF 2.0 binaires (.glb)"),
    ("exports\\obj", DIR_EXPORTS_OBJ, "Maillages statiques Wavefront (.obj)"),
    ("exports\\bvh", DIR_EXPORTS_BVH, "Mouvements BVH (outil mocap externe)"),
    ("assets\\3Dmodels", DIR_MODELS, "Modèles 3D riggés (.fbx / .blend)"),
    ("scripts", SCRIPT_DIR, "Scripts Python du pipeline Orbbec"),
    ("archives", DIR_ARCHIVES, "Guides, tutoriels (.md / .pdf) et sauvegardes"),
]


def ensure_project_folders():
    for _, folder, _ in ALL_PROJECT_DIRS:
        os.makedirs(folder, exist_ok=True)


def list_files(directory: str, pattern: str) -> list[str]:
    """Fichiers du dossier, du plus récent au plus ancien."""
    if not os.path.isdir(directory):
        return []
    return sorted(glob.glob(os.path.join(directory, pattern)), key=os.path.getmtime, reverse=True)


def find_latest_file(directory: str, pattern: str) -> str | None:
    files = list_files(directory, pattern)
    return files[0] if files else None


def open_path_in_os(path: str):
    """Ouvre un dossier ou un fichier avec l'application par défaut."""
    if not path or not os.path.exists(path):
        messagebox.showwarning("Chemin introuvable", f"Le chemin n'existe pas :\n{path}")
        return
    try:
        if sys.platform.startswith("win"):
            os.startfile(path)  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path])
    except Exception as exc:
        messagebox.showerror("Erreur d'ouverture", f"Impossible d'ouvrir :\n{path}\n\n{exc}")


def find_blender_executable() -> str:
    found = sorted(glob.glob(r"C:\Program Files\Blender Foundation\Blender*\blender.exe"), reverse=True)
    return found[0] if found else "blender"
