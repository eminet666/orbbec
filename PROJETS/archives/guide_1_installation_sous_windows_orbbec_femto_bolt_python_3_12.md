# Guide 1 — Installation complète sous Windows (Orbbec Femto Bolt & Python 3.12)

Ce guide explique comment préparer un poste Windows pour piloter une caméra **Orbbec Femto Bolt**, compiler le module Python `pyorbbecsdk` en version **3.12** et organiser l'espace de travail `PROJETS`.

---

## 1. Vérifications matérielles (avant toute installation)

La caméra **Orbbec Femto Bolt** possède trois exigences matérielles strictes :

1. **Alimentation secteur $12\text{ V}$ obligatoire :** branchez le bloc d'alimentation $12\text{ V}$ fourni. Le câble USB seul ne suffit pas à alimenter le projecteur laser infrarouge (*Depth Engine*). Vérifiez que la **LED à l'arrière de la caméra est blanc fixe**.
2. **Port USB 3.0 / 3.2 SuperSpeed :** connectez la caméra directement sur un port USB bleu (ou annoté `SS`) du PC. Évitez les hubs USB non alimentés et les rallonges passives.
3. **Carte graphique (GPU) à jour :** le moteur de profondeur (`depthengine.dll`) utilise OpenGL/OpenCL. Évitez d'exécuter les scripts via une session *Bureau à distance Windows (RDP)* qui désactive l'accélération OpenGL.

---

## 2. Prérequis logiciels Windows

Installez les quatre outils suivants avant de configurer Python :

1. **Python 3.12 (64-bit) :** téléchargez Python 3.12 sur [python.org](https://www.python.org/downloads/).
   * *Important lors de l'installation :* cochez **`Add python.exe to PATH`** et vérifiez que **`tcl/tk and IDLE`** (nécessaire pour l'interface graphique Tkinter) est coché.
2. **Visual Studio Build Tools (ou Visual Studio Community) :** téléchargez l'installateur sur [visualstudio.microsoft.com](https://visualstudio.microsoft.com/fr/downloads/).
   * Cochez uniquement la charge de travail **« Développement Desktop en C++ »** (indispensable pour compiler le lien entre C++ et Python via CMake).
3. **Git pour Windows :** téléchargez et installez [git-scm.com](https://git-scm.com/download/win) avec les options par défaut.
4. **Blender (version 4.2 ou 5.0) :** installez [blender.org](https://www.blender.org/download/) dans `C:\Program Files\Blender Foundation\`. Il est utilisé en arrière-plan par les scripts d'export `.fbx`, `.blend` et de rigging 3D.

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

> **Raccourci conseillé :** faites un clic droit sur `C:\Program Files\ORBBECSDK 2.10.6\bin\OrbbecViewer.exe` $\rightarrow$ *Envoyer vers* $\rightarrow$ *Bureau (créer un raccourci)*.

---

## 4. Création du projet et de l'environnement virtuel Python 3.12

Ouvrez un terminal **PowerShell** et suivez ces étapes :

### 4.1. Autoriser l'exécution des scripts locaux (si premier usage sur le PC)
```powershell
Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser
```

### 4.2. Cloner `pyorbbecsdk` et créer `.venv312`
```powershell
# 1. Créer et ouvrir le dossier racine du projet
mkdir D:\github\eminet_python\orbbec
cd D:\github\eminet_python\orbbec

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
1. Créez le sous-dossier `D:\github\eminet_python\orbbec\pyorbbecsdk\sdk\`.
2. Copiez `C:\Program Files\ORBBECSDK 2.10.6\bin\OrbbecSDK.dll` $\rightarrow$ dans `pyorbbecsdk\sdk\`.
3. Copiez `C:\Program Files\ORBBECSDK 2.10.6\lib\OrbbecSDK.lib` $\rightarrow$ dans `pyorbbecsdk\sdk\`.
4. Créez le sous-dossier `D:\github\eminet_python\orbbec\pyorbbecsdk\extensions\`.
5. Copiez `C:\Program Files\ORBBECSDK 2.10.6\extensions\depthengine.dll` dans **deux emplacements** :
   * `D:\github\eminet_python\orbbec\pyorbbecsdk\extensions\depthengine.dll`
   * `D:\github\eminet_python\orbbec\pyorbbecsdk\depthengine.dll`

### 5.2. Compiler avec CMake
Dans votre terminal PowerShell (toujours avec `(.venv312)` actif) :

```powershell
cd D:\github\eminet_python\orbbec\pyorbbecsdk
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
2. Copiez **`pyorbbecsdk.cp312-win_amd64.pyd`** et **`OrbbecSDK.dll`** à la racine de `D:\github\eminet_python\orbbec\pyorbbecsdk\`.
3. *(Recommandé pour lancer des scripts depuis n'importe quel dossier)* Copiez également ces éléments dans `D:\github\eminet_python\orbbec\.venv312\Lib\site-packages\` :
   * `pyorbbecsdk.cp312-win_amd64.pyd`
   * `OrbbecSDK.dll`
   * `depthengine.dll`
   * le dossier complet `extensions\`

---

## 6. Arborescence complète du dossier `PROJETS`

Pour garder le dépôt Git `pyorbbecsdk` propre et faciliter les mises à jour, tous vos fichiers de travail sont regroupés dans **`PROJETS`** :

```text
D:\github\eminet_python\orbbec\
├── .venv312\                         # Environnement virtuel Python 3.12
├── pyorbbecsdk\                      # Wrapper compilé (.pyd, OrbbecSDK.dll, depthengine.dll, extensions/)
└── PROJETS\
    ├── Lancer_Studio_Orbbec.bat      # Raccourci double-clic pour démarrer l'interface graphique
    ├── archives\                     # Guides et tutoriels Markdown (.md) lus dans l'onglet 0
    ├── captures\
    │   ├── bag\                      # Captures brutes Orbbec Viewer (.bag) et extraits (*_trim_*.bag)
    │   ├── npx\                      # Données 3D NumPy : squelettes (skeleton_3d_*.npz) & séquences (seq_3d_body_*.npz)
    │   └── txt\                      # Nuages de points 3D statiques (frame_3d_points_*.txt)
    ├── exports\
    │   ├── blend\                    # Scènes Blender éditables avec armature et mannequin (.blend)
    │   ├── fbx\                      # Animations riggées ou séquences maillées pour Unity / Unreal / TouchDesigner (.fbx)
    │   ├── glb\                      # Modèles et animations 3D standards glTF 2.0 (.glb)
    │   └── obj\                      # Maillages statiques Wavefront (.obj)
    └── scripts\                      # Interface Tkinter (orbbec_studio_gui.py) et scripts de traitement
```

### Création du lanceur rapide `Lancer_Studio_Orbbec.bat`
Créez un fichier texte nommé `Lancer_Studio_Orbbec.bat` dans `PROJETS\` contenant ces deux lignes :
```bat
@echo off
D:\github\eminet_python\orbbec\.venv312\Scripts\python.exe D:\github\eminet_python\orbbec\PROJETS\scripts\orbbec_studio_gui.py
pause
```

---

## 7. Validation rapide de l'installation

Exécutez le script `PROJETS\scripts\test_minimal.py` pour vérifier que la caméra et le moteur de profondeur répondent :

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

### Dépannage express

| Message d'erreur | Cause | Solution |
| :--- | :--- | :--- |
| `No module named 'pyorbbecsdk'` | Le `.pyd` n'est pas trouvé par Python | Vérifiez la présence de `pyorbbecsdk.cp312-win_amd64.pyd` dans `pyorbbecsdk\` et `.venv312\Lib\site-packages\`. |
| `OBError: DeviceComponentPtr is nullptr` | Moteur ToF non chargé ou manque de puissance | Copiez `depthengine.dll` dans `extensions\` + racine, et vérifiez l'alimentation **$12\text{ V}$**. |
| `Could not find Findpybind11.cmake` | CMake ne localise pas `pybind11` | Passez explicitement `-Dpybind11_DIR="$pybind_path"` à la commande `cmake`. |