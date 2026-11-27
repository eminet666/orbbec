## Installation Windows
ohoh
  
### 0 _ versioning git
Ouvrir un terminal windows : 
- verifier si git est installé : 
```
git --version
```
- sinon télécharger git : https://git-scm.com/install/windows  
Choisir la version **Standalone Installer : Git for Windows/x64 Setup**
```
git config --global user.name "Votre Nom" 
git config --global user.email "votre.email@exemple.com"
```

### 1 _ dossier PROJETS
- cloner le dépot qui crée un dossier **orbbec**
```
git clone https://github.com/eminet666/orbbec.git
```
- L'ouvrir une nouvelle fenêtre VScode
- File>Save Workplace as ... 

### 2 _ dossier PROJETS
Installer le repostory github du SDK


### 3 _ python 3.12
Dans un terminal : 
- Vérifier que python est installé et que la version 3.12 est bien installée : 
```
py -0
```
- Si la version 3.12 n'est pas installée, télécharger la version 3.12.7 - Oct. 1, 2024.   
Attention, décochez Add python.exe to PATH, s'il y a déjà une version python installée.
- Créer un environnement virtuel : 
```
py -3.12 -m venv .venv312
./.venv312/Scripts/Activate.ps1
python.exe -m pip install --upgrade pip
```
- si votre PC dispose d'une carte graphique GPU NVIDIA compatible (RTX.), installer pytorch et torchvision pour CUDA :  

| Composant | Rôle principal | Couche technique |
| :--- | :--- | :--- |
| **CUDA** | Exécuter des calculs en parallèle sur un GPU NVIDIA | Matériel / Pilotes NVIDIA |
| **PyTorch** | Créer, entraîner et exécuter des réseaux de neurones en Python | Framework de Deep Learning |
| **torchvision** | Manipuler des images, des vidéos et des modèles visuels prêts à l'emploi | Extension spécialisée de PyTorch |

```
python -m pip install torch torchvision --index-url https://download.pytorch.org/whl/cu128
```
- Installer les dépendances python
```
python -m pip install -r requirements.txt
```
- Créer l'arborescence du projet
```
python makearbo.py
```

### 3 _ SDK orbbec
- Installer le repostory github du SDK
```
git clone https://github.com/orbbec/pyorbbecsdk.git
```
- Copier les executables compilés (3 fichiers, 1 dossier)
Copier le contenu du dossier assets/pyd_dll dans le dossier pyorbbecsdk  
Copier le contenu du dossier assets/pyd_dll dans le dossier .venv312/Lib/site-packages  
Enlever l'extension .tmp du fichier pyorbbecsdk.pyd

-----------------------


fichier d'install .md à afficher avec ctrl+maj+v (natif linux, windows sous vscode)
Releases · orbbec/OrbbecSDK · GitHubhttps://github.com/orbbec/OrbbecSDK_v2/releases télécharger le version OrbbecSDK_v2.10.6_win64.exe pour windows 11Installer le logiciel le démarrer mais pour l'utiliser il faut une caméra






Copier les 3 fichiers dans .venv312/Lib/site-packages
depthengine.dll
OrbbecSDK.dll
pyorbbecsdk.pyd
Copier l'arborescences PROJETS (1 exemple de .bag et scripts)Aller dans le dossier PROJETS/scriptslancer l'interface : python orbbec_studio_gui.py
présence : Get-ItemProperty HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*, HKLM:\Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\* | Where-Object { $_.DisplayName -like "*Visual C++*Redistributable*" } | Select-Object DisplayName, DisplayVersionmaj winget install Microsoft.VCRedist.2015+.x64vérification : D:\ETIENNE\orbbec\.venv312\Scripts\python.exe -c "import pyorbbecsdk; print(pyorbbecsdk.__file__)"