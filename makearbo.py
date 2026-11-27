from pathlib import Path


def creer_arborescence(dossier_racine: str):
    base = Path(dossier_racine) / "PROJETS"

    sous_dossiers = [
        "archives",
        "captures/bag",
        "captures/npx",
        "captures/txt",
        "exports/blend",
        "exports/fbx",
        "exports/glb",
        "exports/obj",
        "scripts",
    ]

    for dossier in sous_dossiers:
        chemin_complet = base / dossier
        chemin_complet.mkdir(parents=True, exist_ok=True)

    print(f"Arborescence créée avec succès dans : {base.resolve()}")


if __name__ == "__main__":
    # Indiquez ici le chemin du dossier parent souhaité
    # "." crée le dossier PROJETS à l'endroit où le script est exécuté
    dossier_cible = "."

    creer_arborescence(dossier_cible)
