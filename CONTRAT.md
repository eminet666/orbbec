# CONTRAT — Orbbec Studio v0.7.x

À joindre à chaque conversation de travail. Règle d'or : **un onglet ne modifie que ses propres fichiers.**

## Fichiers partagés (gelés, ne pas modifier sans l'annoncer en une ligne)
`app.py`, `theme.py`, `widgets.py`, `runner.py`, `paths.py`, `context.py`, `module.py`, `modules\registry.py`, `orbbec_studio.py`

## Onglets (modules\registry.py) : 0 Guides, 1 Captures, 2 Data, 3 Rig, 4 Nuages
Une ligne par onglet dans `MODULES`. Masquer = commenter la ligne. Chaque onglet est une classe `Module` (`title`, `build`, `on_show`, `on_hide`, `close`).

## Contexte partagé `ctx`
| Clé | Contenu | Écrit par | Lu par |
|---|---|---|---|
| `bag` | .bag actif | 1, 2 | 1, 2, 4 |
| `skel` | squelette brut `skeleton_3d_*.npz` | 2 | 2 |
| `clean` | squelette nettoyé `*_clean.npz` | 2 | 3 |
| `bvh` | dernier .bvh exporté | 3 | (bouton hors appli) |

Événements : `<clé>_changed(chemin)`, `refresh` (relire les dossiers). Une clé est créée au premier `ctx.set` ; en ajouter une nouvelle = la déclarer ici.

## Runner
```python
ctx.runner.launch(script, args, on_success=None, on_done=None, env=None)
ctx.runner.spawn(script, args, on_exit=None, env=None)   # fenêtre séparée, non bloquant
```
- Un seul `launch` à la fois ; un clic = une étape, aucun enchaînement automatique.
- `on_success()` : code 0 seulement. `on_done(rc, lignes)` : toujours (ex. verdict de check_capture : 0 / 1 / 2).
- `env` : dict de variables en plus (ex. `{"ORBBEC_PITCH": "5"}`). L'environnement est lu au lancement.

## Dossiers (paths.py)
`DIR_CAPTURES_BAG`, `DIR_CAPTURES_NPX`, `DIR_CAPTURES_TXT`, `DIR_EXPORTS_BLEND`, `DIR_EXPORTS_FBX`, `DIR_EXPORTS_GLB`, `DIR_EXPORTS_OBJ`, `DIR_EXPORTS_BVH`, `DIR_MODELS`, `DIR_ARCHIVES`.

## Scripts
- Autonomes (ligne de commande), lancés par le runner depuis `scripts\`.
- Tout nouveau script / toute nouvelle option : ajouter au bloc de son onglet dans `outils\selftest_onglets.py`, puis `python outils\selftest_onglets.py <onglet>`.
- Outil mocap .bvh : application indépendante, hors de ce dépôt d'onglets.

## Livraison par patch (outils\apply_patch.py)
Chaque conversation livre UN fichier `patch_<onglet>_<AAAAMMJJ>.zip` (pas de fichiers séparés).
- Le zip contient les fichiers modifiés, à leur chemin RELATIF à `scripts\` (ex. `modeles3d/check_model.py`) : le chemin dans le zip EST la destination. Fichiers complets, uniquement ceux de l'onglet.
- Il contient aussi `manifest.json` : `{"name": "...", "files": [{"path": "modeles3d/x.py", "sha256": "<sha256 du fichier>"}], "delete": [], "selftest": ["rig"], "notes": "prérequis, risques"}`.
- Fichiers partagés gelés : jamais dans le patch (`apply_patch.py` les refuse sans `--allow-shared`). Les signaler en une ligne.
- `outils\selftest_onglets.py` est commun à tous les onglets : ne le livrer entier QUE si la conversation en a reçu la version à jour ; sinon livrer seulement le bloc de son onglet, à coller à la main.
- `apply_patch.py` vérifie les sha256 et la syntaxe, sauvegarde les fichiers remplacés dans `_patch_backup\`, conserve les CRLF.

## Commandes prêtes à copier (obligatoire dans chaque réponse de livraison)
Chaque réponse de livraison se termine par un bloc PowerShell que l'utilisateur copie tel quel :
- Hypothèses : `.venv312` actif, dossier courant `D:\GITHUB\eminet_orbbec\PROJETS\scripts`, zip téléchargé dans `$env:USERPROFILE\Downloads`.
- Ordre : 1) aperçu `--dry-run`, 2) application, 3) `selftest_onglets.py <onglet>`, 4) commandes de test propres à la modification (script concerné, avec chemins relatifs à `scripts\` et noms de fichiers vus dans la conversation), 5) lancement de l'interface si le test est visuel.
- Une commande par ligne, aucune variable à compléter. Si un chemin dépend d'un fichier inconnu, le dire en une phrase avant le bloc.
- Sous le bloc : le résultat attendu de chaque commande, en une ligne chacune.

Modèle :
```powershell
python outils\apply_patch.py "$env:USERPROFILE\Downloads\patch_rig_20261206.zip" --dry-run
python outils\apply_patch.py "$env:USERPROFILE\Downloads\patch_rig_20261206.zip"
python outils\selftest_onglets.py rig
python modeles3d\check_model.py ..\assets\3Dmodels\Y_Bot.fbx
python orbbec_studio.py
```

