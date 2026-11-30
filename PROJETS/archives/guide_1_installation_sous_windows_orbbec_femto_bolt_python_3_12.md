# Guide 1 — Installation complète sous Windows (Orbbec Femto Bolt & Python 3.12)

Ce guide explique comment préparer un poste Windows pour piloter une caméra **Orbbec Femto Bolt**, compiler le module Python `pyorbbecsdk` en version **3.12**, installer les bibliothèques du pipeline et organiser l'espace de travail `projets`.

> Les chemins de ce guide prennent pour exemple `D:\GITHUB\opera\orbbec\`. Remplacez-les par ceux de votre poste, en gardant la même organisation.

---

## 1. Vérifications matérielles (avant toute installation)

La caméra **Orbbec Femto Bolt** possède trois exigences matérielles strictes :

1. **Alimentation secteur 12 V obligatoire :** branchez le bloc d'alimentation 12 V fourni. Le câble USB seul ne suffit pas à alimenter le projecteur laser infrarouge (*Depth Engine*). Vérifiez que la **LED à l'arrière de la caméra est blanc fixe**.
2. **Port USB 3.0 / 3.2 SuperSpeed :** connectez la caméra directement sur un port USB bleu (ou annoté `SS`) du PC. Évitez les hubs USB non alimentés et les rallonges passives.
3. **Carte graphique (GPU) à jour :** le moteur de profondeur (`depthengine.dll`) utilise OpenGL/OpenCL. Évitez d'exécuter les scripts via une session *Bureau à distance Windows (RDP)* qui désactive l'accélération OpenGL.

> La caméra n'est nécessaire que **pour filmer** (Orbbec Viewer). Tout le traitement des `.bag` (Orbbec Studio) se fait hors-ligne, sur n'importe quel PC, sans caméra branchée.

---

## 2. Prérequis logiciels Windows

Installez les quatre outils suivants avant de configurer Python :

1. **Python 3.12 (64-bit) :** téléchargez Python 3.12 sur [python.org](https://www.python.org/downloads/).
   * *Important lors de l'installation :* cochez **`Add python.exe to PATH`** et vérifiez que **`tcl/tk and IDLE`** (nécessaire pour l'interface graphique Tkinter) est coché.
2. **Visual Studio Build Tools (ou Visual Studio Community) :** téléchargez l'installateur sur [visualstudio.microsoft.com](https://visualstudio.microsoft.com/fr/downloads/).
   * Cochez uniquement la charge de travail **« Développement Desktop en C++ »** (indispensable pour compiler le lien entre C++ et Python via CMake).
3. **Git pour Windows :** téléchargez et installez [git-scm.com](https://git-scm.com/download/win) avec les options par défaut.
4. **Blender 5.0 :** installez [blender.org](https://www.blender.org/download/) dans `C:\Program Files\Blender Foundation\` (chemin par défaut). Blender est lancé en arrière-plan par les outils de génération de modèles riggés (onglet 4) et par les exports `.fbx` et `.blend` des nuages de points (onglet 3). L'interface le détecte seule ; sinon, un bouton **Parcourir...** permet de désigner `blender.exe`. Le `.glb` n'a pas besoin de Blender.

---

## 3. Installation du SDK Orbbec et d'Orbbec Viewer

1. Rendez-vous sur la page officielle des releases GitHub : [github.com/orbbec/OrbbecSDK/releases](https://github.com/orbbec/OrbbecSDK/releases).
2. Téléchargez et exécutez l'installateur Windows (ex. `OrbbecSDK_v2.10.6_win64.exe`).
3. Laissez le chemin d'installation par défaut :
   `C:\Program Files\ORBBECSDK 2.10.6\`

Ce dossier contient désormais :
* **`bin\OrbbecViewer.exe`** : l'application officielle pour tester la caméra et enregistrer les séquences `.bag`.
* **`bin\OrbbecSDK.dll`** : la bibliothèque dynamique principale du capteur.
* **`lib\OrbbecSDK.lib`** : la bibliothèque nécessaire à la compilation C++.
* **`extensions\depthengine.dll`** : le moteur de calcul de profondeur ToF.

> **Raccourci conseillé :** clic droit sur `C:\Program Files\ORBBECSDK 2.10.6\bin\OrbbecViewer.exe` → *Envoyer vers* → *Bureau (créer un raccourci)*.

---

## 4. Création du projet et de l'environnement virtuel Python 3.12

Ouvrez un terminal **PowerShell** et suivez ces étapes :

### 4.1. Autoriser l'exécution des scripts locaux (si premier usage sur le PC)
```powershell
Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser
```

### 4.2. Cloner `pyorbbecsdk` et créer `.venv312`
```powershell
# 1. Créer et ouvrir le dossier racine
mkdir D:\GITHUB\opera\orbbec
cd D:\GITHUB\opera\orbbec

# 2. Cloner le wrapper Python officiel d'Orbbec
git clone https://github.com/orbbec/pyorbbecsdk.git

# 3. Créer l'environnement virtuel avec Python 3.12
py -3.12 -m venv .venv312

# 4. Activer l'environnement virtuel
.\.venv312\Scripts\Activate.ps1
```
*(Votre invite de commande doit maintenant commencer par `(.venv312)`.)*

### 4.3. Installer tous les packages nécessaires
Exécutez les commandes suivantes dans l'environnement `.venv312` activé :

```powershell
# Mise à jour de pip
python -m pip install --upgrade pip

# 1. Outils de compilation C++ -> Python
python -m pip install cmake pybind11

# 2. Calcul scientifique, vision et nuages de points
python -m pip install numpy opencv-python scipy

# 3. Détection de squelette 3D (MediaPipe + YOLO multi-corps + suivi BoT-SORT)
python -m pip install mediapipe ultralytics lap

# 4. Lecture, découpe et compression des fichiers .bag
python -m pip install rosbags lz4

# 5. Vérification de Tkinter (interface graphique)
python -c "import tkinter; print('Tkinter OK')"
```

---

## 5. Compilation CMake du fichier `.pyd` et copie des DLL

L'installateur du SDK Orbbec ne fournit pas de fichier Python précompilé pour Python 3.12. Il faut donc compiler le module **`pyorbbecsdk.cp312-win_amd64.pyd`** à l'aide de CMake.

### 5.1. Copier les fichiers C++ du SDK dans `pyorbbecsdk`
1. Créez le sous-dossier `D:\GITHUB\opera\orbbec\pyorbbecsdk\sdk\`.
2. Copiez `C:\Program Files\ORBBECSDK 2.10.6\bin\OrbbecSDK.dll` → dans `pyorbbecsdk\sdk\`.
3. Copiez `C:\Program Files\ORBBECSDK 2.10.6\lib\OrbbecSDK.lib` → dans `pyorbbecsdk\sdk\`.
4. Créez le sous-dossier `D:\GITHUB\opera\orbbec\pyorbbecsdk\extensions\`.
5. Copiez `C:\Program Files\ORBBECSDK 2.10.6\extensions\depthengine.dll` dans **deux emplacements** :
   * `D:\GITHUB\opera\orbbec\pyorbbecsdk\extensions\depthengine.dll`
   * `D:\GITHUB\opera\orbbec\pyorbbecsdk\depthengine.dll`

### 5.2. Compiler avec CMake
Dans votre terminal PowerShell (toujours avec `(.venv312)` actif) :

```powershell
cd D:\GITHUB\opera\orbbec\pyorbbecsdk
mkdir build
cd build

# Récupérer le chemin de pybind11 installé dans .venv312
$pybind_path = python -c "import pybind11; print(pybind11.get_cmake_dir())"

# Générer la solution Visual Studio 64-bit
cmake .. -A x64 -DPYTHON_EXECUTABLE="$((Get-Command python).Source)" -Dpybind11_DIR="$pybind_path"

# Lancer la compilation en mode Release
cmake --build . --config Release
```

### 5.3. Déployer le fichier `.pyd` et les DLL
Une fois que la console affiche `Build succeeded` :

1. Récupérez le fichier généré **`pyorbbecsdk.cp312-win_amd64.pyd`** dans `pyorbbecsdk\build\lib\Release\` (ou `pyorbbecsdk\build\Release\`).
2. Copiez **`pyorbbecsdk.cp312-win_amd64.pyd`** et **`OrbbecSDK.dll`** à la racine de `D:\GITHUB\opera\orbbec\pyorbbecsdk\`.
3. **Recommandé** (les outils trouvent alors le SDK depuis n'importe quel dossier) : copiez également ces éléments dans `D:\GITHUB\opera\orbbec\.venv312\Lib\site-packages\` :
   * `pyorbbecsdk.cp312-win_amd64.pyd`
   * `OrbbecSDK.dll`
   * `depthengine.dll`
   * le dossier complet `extensions\`

---

## 6. Arborescence du dossier de travail

Tous les fichiers de travail sont regroupés dans **`projets`**, à côté du dépôt `pyorbbecsdk` (qui reste propre et facile à mettre à jour) :

```text
D:\GITHUB\opera\orbbec\
├── .venv312\                         # Environnement virtuel Python 3.12
├── pyorbbecsdk\                      # Wrapper compilé (.pyd, OrbbecSDK.dll, depthengine.dll, extensions\)
└── projets\
    ├── archives\                     # Guides Markdown (.md) lus dans l'onglet 0
    ├── assets\
    │   └── 3Dmodels\                 # Modèles à animer (.fbx Mixamo, .blend) pour l'onglet 4
    ├── captures\
    │   ├── bag\                      # Captures brutes d'Orbbec Viewer (.bag) et extraits (*_trim_*.bag)
    │   ├── npx\                      # Données NumPy (.npz) : squelettes (skeleton_3d_*) et nuages (cloud_3d_*)
    │   └── txt\                      # Nuages de points statiques (.txt) — reprise prévue
    ├── exports\
    │   ├── blend\                    # Scènes Blender (.blend)
    │   ├── fbx\                      # Animations FBX (Unity / Unreal / TouchDesigner)
    │   ├── glb\                      # Animations glTF 2.0 binaires (.glb)
    │   └── obj\                      # Maillages statiques Wavefront (.obj) — reprise prévue
    └── scripts\                      # Tout le code
        ├── orbbec_studio.py          # Lanceur de l'interface graphique
        ├── extract_skeleton.py       # Lanceurs (même nom que la commande) :
        ├── clean_skeleton.py         #   chacun exécute le vrai script d'un sous-dossier
        ├── check_capture.py
        ├── extract_cloud.py          #   -> extraction\cloud_extractor.py
        ├── make_blend.py
        ├── make_model.py
        ├── make_cloud.py             #   -> modeles3d\cloud_builder.py
        ├── orbbec_play_bag.py        # Lecteur de .bag (fenêtre séparée)
        ├── orbbec_trim_bag.py        # Découpe de .bag
        ├── sdk_loader.py             # Préparation du SDK Orbbec
        ├── extraction\               # Squelette et nuage : extraction, nettoyage, contrôle
        ├── modeles3d\                # Blender : mannequin, modèle riggé, nuages animés
        ├── orbbec_core\              # Lecture des .bag, format .npz v2, nettoyage
        ├── orbbec_studio\            # Interface (onglets dans modules\)
        ├── orbbec_player\ orbbec_export\ bag\ models\ outils\
        └── ...
```

### Lancer l'interface
Dans PowerShell, avec `(.venv312)` actif :
```powershell
cd D:\GITHUB\opera\orbbec\projets\scripts
python orbbec_studio.py
```
Pour ouvrir l'interface avec un `.bag` déjà sélectionné : `python orbbec_studio.py ..\captures\bag\NOM.bag`.

**Raccourci double-clic (facultatif)** : créez `Lancer_Studio_Orbbec.bat` dans `projets\` (adaptez les chemins) :
```bat
@echo off
D:\GITHUB\opera\orbbec\.venv312\Scripts\python.exe D:\GITHUB\opera\orbbec\projets\scripts\orbbec_studio.py
pause
```

---

## 7. Validation rapide de l'installation

### 7.1. La caméra répond (caméra branchée)
Exécutez le script `test_minimal.py` pour vérifier que la caméra et le moteur de profondeur répondent :

```python
from pyorbbecsdk import Context, Pipeline, Config, OBSensorType

ctx = Context()
devices = ctx.query_devices()
if devices.get_count() == 0:
    print("Erreur : aucune caméra détectée (vérifiez USB 3.0 et alimentation 12V).")
    exit(1)

dev = devices.get_device_by_index(0)
print("Caméra détectée :", dev.get_device_info().get_name())

pipe = Pipeline(dev)
cfg = Config()
cfg.enable_stream(pipe.get_stream_profile_list(OBSensorType.DEPTH_SENSOR).get_default_video_stream_profile())
pipe.start(cfg)

frames = pipe.wait_for_frames(1000)
if frames and frames.get_depth_frame():
    df = frames.get_depth_frame()
    print(f"Succès ! Trame Depth reçue : {df.get_width()}x{df.get_height()} px")
pipe.stop()
```

### 7.2. Le SDK se charge sans caméra
Pour traiter des `.bag` sur un PC sans caméra, il suffit que ceci fonctionne :
```powershell
python -c "from pyorbbecsdk import Pipeline, PlaybackDevice; print('SDK OK')"
```

### 7.3. Les outils du pipeline (facultatif)
Depuis `projets\scripts` : `python outils\selftest.py` lance les tests automatiques des outils (squelette, nettoyage, modèles).

### Dépannage express

| Message d'erreur | Cause | Solution |
| :--- | :--- | :--- |
| `No module named 'pyorbbecsdk'` | Le `.pyd` n'est pas trouvé par Python | Vérifiez la présence de `pyorbbecsdk.cp312-win_amd64.pyd` dans `pyorbbecsdk\` et `.venv312\Lib\site-packages\`. |
| `pyorbbecsdk introuvable` (extraction de nuage) | Même cause | Même solution ; sinon vérifiez `scripts\sdk_loader.py`. |
| `OBError: DeviceComponentPtr is nullptr` | Moteur ToF non chargé ou manque de puissance | Copiez `depthengine.dll` dans `extensions\` + racine, et vérifiez l'alimentation **12 V**. |
| `Could not find Findpybind11.cmake` | CMake ne localise pas `pybind11` | Passez explicitement `-Dpybind11_DIR="$pybind_path"` à la commande `cmake`. |
| `Blender introuvable` | Blender non installé au chemin par défaut | Dans l'onglet 3 ou 4, bouton **Parcourir...** puis `C:\Program Files\Blender Foundation\Blender 5.0\blender.exe`. |
| `SyntaxWarning: invalid escape sequence` au lancement d'un outil | Docstring d'un lanceur avec des `\` | Sans gravité. Pour le supprimer, ajoutez un `r` devant les `"""` de la ligne 2 du lanceur (`r"""Lanceur : ...`). |
| Accents remplacés par `�` dans la console | Ancienne version de `runner.py` | Utiliser la version qui lance les outils en UTF-8 (`PYTHONUTF8=1`). |
