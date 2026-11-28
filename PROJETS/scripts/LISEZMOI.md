# PROJETS\scripts - organisation

| Dossier / fichier | Rôle |
| :-- | :-- |
| `orbbec_studio.py`, `orbbec_play_bag.py` | Interface Studio et lecteur de .bag (lanceurs d'applications) |
| `extract_skeleton.py`, `clean_skeleton.py`, `check_capture.py` | Lanceurs : extraction .bag -> .npz, nettoyage, verdict (code dans `extraction\`) |
| `make_blend.py`, `make_model.py` | Lanceurs : .npz -> mannequin .blend ; .npz -> modèle existant (code dans `modeles3d\`) |
| `extraction\` | Données de mouvement : extraction, nettoyage, contrôle, rapport, non-régression |
| `modeles3d\` | Modèles 3D : rigmotion (calcul), scripts Blender, analyse/correction de rig |
| `bag\` | Outils sur les fichiers .bag : bag_info, diag_bag |
| `outils\` | check_env (environnement), selftest (tests) |
| `orbbec_core\`, `orbbec_export\`, `orbbec_player\`, `orbbec_studio\`, `models\` | Paquets et poids de modèles (inchangés) |
| `orbbec_trim_bag.py`, `sdk_loader.py` | Importés par d'autres modules : laissés à la racine |

Les commandes gardent leurs noms depuis `scripts\` : `python extract_skeleton.py ...`, `python make_model.py ...`.
Les autres : `python extraction\skeleton_report.py ...`, `python extraction\regress.py ...`, `python outils\selftest.py`,
`python bag\bag_info.py ...`, `python outils\check_env.py`.
