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
