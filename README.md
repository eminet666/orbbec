## Installation Windows


### 0 _ dossier
- Ouvrir une nouvelle fenêtre VScode
- Créer un dossier orbbec
- File>Save Workplace as ... 

### 1 _ dossier PROJETS
Installer le repostory github du SDK
```
git clone https://github.com/eminet666/orbbec.git
```

### 2 _ python 3.12
Dans un terminal : 
- Vérifier les versions disponibles : 
```
python --version ou py -0
```
- Si la version 3.12 n'est pas installée, télécharger la version 3.12.7 - Oct. 1, 2024.   
Attention, décochez Add python.exe to PATH, s'il y a déjà une version python installée.
- Créer un environnement virtuel : 
```
python -m venv .venv312
./.venv312/Scripts/Activate.ps1
python.exe -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

### 3 _ SDK orbbec
Installer le repostory github du SDK
```
git clone https://github.com/orbbec/pyorbbecsdk.git
```

### 4 _ versioning git
- verifier la version de git --version
télécharger https://git-scm.com/install/windowsChoisir : Standalone Installer : Git for Windows/x64 Setup
git config --global user.name "Votre Nom" git config --global user.email "votre.email@exemple.com"


fichier d'install .md à afficher avec ctrl+maj+v (natif linux, windows sous vscode)
Releases · orbbec/OrbbecSDK · GitHubhttps://github.com/orbbec/OrbbecSDK_v2/releases télécharger le version OrbbecSDK_v2.10.6_win64.exe pour windows 11Installer le logiciel le démarrer mais pour l'utiliser il faut une caméra






Copier les 3 fichiers dans .venv312/Lib/site-packages
depthengine.dll
OrbbecSDK.dll
pyorbbecsdk.pyd
Copier l'arborescences PROJETS (1 exemple de .bag et scripts)Aller dans le dossier PROJETS/scriptslancer l'interface : python orbbec_studio_gui.py
présence : Get-ItemProperty HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*, HKLM:\Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\* | Where-Object { $_.DisplayName -like "*Visual C++*Redistributable*" } | Select-Object DisplayName, DisplayVersionmaj winget install Microsoft.VCRedist.2015+.x64vérification : D:\ETIENNE\orbbec\.venv312\Scripts\python.exe -c "import pyorbbecsdk; print(pyorbbecsdk.__file__)"