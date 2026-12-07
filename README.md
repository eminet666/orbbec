# Orbbec Studio — Femto Bolt → mouvement 3D

Interface Tkinter (Python 3.12, Windows) qui transforme des captures **Orbbec Femto Bolt** (`.bag`) en mouvement 3D exploitable : squelettes, fichiers BVH, modèles animés pour Blender, Unity, Unreal, TouchDesigner ou Python.

La **capture** se fait uniquement avec *Orbbec Viewer*. L'interface travaille **hors-ligne** sur les `.bag` : elle n'accède jamais à la caméra.

```
Orbbec Viewer ──► .bag ──► squelette brut ──► squelette nettoyé ──► .bvh / .blend / .fbx / .glb
 (capture)       ① bag      ② extraction        ③ nettoyage          ④ export
                 (onglet 1)  (onglet 2)          (onglet 2)           (onglet 3)
```

Chaque étape est lancée par un clic : rien ne s'enchaîne automatiquement. Un bandeau en haut de la fenêtre indique l'état de chaque étape (✔ présent, ○ absent, ⚠ périmé, ⚙ en cours).

## Fonctions

| Onglet | Rôle |
|---|---|
| **0. Guides & Dossiers** | Explorateur du projet, lecture des guides `.md` / `.pdf`, ouverture du dernier export. |
| **1. Captures (.bag)** | Choix du `.bag` actif, explorateur de fichiers (sous-dossiers, renommer, supprimer), lecteur avec découpe IN/OUT. |
| **2. Data (.txt / .npz)** | Extraction du squelette 3D (MediaPipe, ou YOLO + BoT-SORT + MediaPipe pour 1 à 4 corps), contrôle de la capture, nettoyage. |
| **3. Models 3D Rig** | Squelette nettoyé → `.bvh`, ou `.blend` animé (mannequin ou modèle riggé, rig Mixamo par défaut), avec exports `.fbx` / `.glb`. Blender tourne en arrière-plan. |
| **4. Point Cloud** | Nuages de points et maillages (`.txt`, `.obj`, `.glb`, `.fbx`). *En cours de développement.* |

État actuel : MediaPipe validé ; YOLO multi-corps à tester ; onglet 4 à construire.

## Prérequis

- Caméra **Orbbec Femto Bolt**, alimentation 12 V, port USB 3.x.
- Windows, **Python 3.12** (64 bits, avec Tkinter) dans un environnement virtuel.
- **Orbbec SDK** (Orbbec Viewer) et module `pyorbbecsdk` compilé pour Python 3.12.
- **Blender 4.2 ou 5.0**, installé dans `C:\Program Files\Blender Foundation\` (détecté automatiquement, sinon à indiquer dans l'onglet 3).
- Paquets Python : `numpy`, `opencv-python`, `scipy`, `mediapipe`, `ultralytics`, `lap`, `rosbags`, `lz4`. Facultatif : `send2trash` (suppression vers la corbeille).

L'installation complète (SDK, compilation de `pyorbbecsdk`, arborescence) est détaillée dans le guide 1 de `archives\`.

## Démarrage rapide

1. Capturez avec Orbbec Viewer : flux **Color** et **Depth** activés, 1 à 2 secondes de champ vide au début, tête et pieds toujours visibles. Enregistrez dans `captures\bag\`.
2. Lancez l'interface :
   ```powershell
   cd PROJETS\scripts
   python orbbec_studio.py [fichier.bag]
   ```
   (ou le raccourci `Lancer_Studio_Orbbec.bat`).
3. **Onglet 1** : choisissez le `.bag`, découpez le geste utile avec le lecteur (`[` IN, `]` OUT, `s` pour exporter).
4. **Onglet 2** : choisissez le détecteur, cliquez **Extraire**, puis **Vérifier la capture**, puis **Nettoyer**.
5. **Onglet 3** : choisissez la cible (modèle, mannequin ou BVH), cliquez **Générer**. Les fichiers arrivent dans `exports\`.

## Arborescence

```
PROJETS\
├── captures\
│   ├── bag\          # captures brutes et découpées (.bag)
│   ├── npx\          # squelettes (skeleton_3d_*.npz, *_clean.npz) et séquences
│   └── txt\          # nuages de points (trame unique)
├── exports\          # blend\  fbx\  glb\  obj\  bvh\
├── assets\3Dmodels\  # modèles riggés (Y_Bot Mixamo, Rigify perso…)
├── archives\         # guides et tutoriels
└── scripts\
    ├── orbbec_studio.py        # lanceur
    ├── orbbec_studio\          # interface (app, runner, contexte, thème, widgets)
    │   └── modules\            # un module par onglet + registry.py
    ├── orbbec_core\            # bibliothèque de traitement (extraction, format npz)
    ├── extraction\ modeles3d\  # implémentations des scripts autonomes
    ├── outils\selftest_onglets.py
    └── CONTRAT.md
```

## Architecture

- **Scripts autonomes** : tout le traitement vit dans des scripts Python utilisables en ligne de commande. L'interface ne fait que les piloter.
- **Un module par onglet** (`orbbec_studio\modules\`, classe `Module`). L'ordre des onglets est défini dans `modules\registry.py`.
- **`ScriptRunner`** : lance un script à la fois, affiche sa sortie dans la console, bouton d'arrêt d'urgence, callbacks `on_success` et `on_done(rc, lignes)`.
- **Contexte partagé** (`ctx`) : clés `bag`, `skel`, `clean`, `bvh` et événements entre onglets. Les onglets ne se connaissent pas.

Les règles de collaboration entre onglets sont dans [`CONTRAT.md`](scripts/CONTRAT.md).

## Tests

```powershell
python outils\selftest_onglets.py            # tous les onglets
python outils\selftest_onglets.py extract rig
```

Le selftest vérifie que chaque module compile et que les scripts appelés existent et acceptent les options utilisées par l'interface.

## Outil externe

L'outil mocap sur fichiers `.bvh` est une application **indépendante** : le dépôt ne fait qu'écrire les `.bvh` dans `exports\bvh\`.

## Licence

À préciser.
