# Guide 2 — Diagnostic et Capture `.bag` avec Orbbec Viewer

Dans notre workflow, **Orbbec Viewer** (`OrbbecViewer.exe`) est l'outil dédié au contrôle matériel et à l'enregistrement des séquences brutes au format **`.bag`**. Une fois le fichier `.bag` enregistré, toutes les étapes d'extraction 3D, de nuages de points et de rigging se font hors-ligne dans Orbbec Studio (Guide 3).

> **À lire avant de filmer :** le Guide 4 (placement de la caméra, tenue, protocole de tournage, contrôle de la capture). Ce guide-ci ne couvre que l'usage du logiciel Orbbec Viewer.

---

## 1. Description des flux de la caméra Femto Bolt

La caméra intègre deux capteurs optiques distincts qu'Orbbec Viewer permet d'afficher et d'enregistrer simultanément :

| Flux | Capteur & Technologie | Définition & Cadence conseillées | Rôle dans nos pipelines Python |
| :--- | :--- | :--- | :--- |
| **Depth** *(Profondeur)* | Capteur iToF laser infrarouge (850 nm), valeurs 16 bits en **millimètres** | **640 × 576 @ 30 fps** *(mode NFOV unbinned)* | **Indispensable.** Fournit les coordonnées métriques (X, Y, Z) de chaque pixel : profondeur des articulations du squelette et nuages de points. |
| **Color** *(RVB)* | Capteur couleur CMOS, encodage matériel **MJPG** | **1920 × 1080 @ 30 fps** *(max 4K 3840 × 2160)* | **Indispensable pour le squelette 3D.** Permet à MediaPipe (et plus tard YOLO) de détecter la personne et ses 33 articulations. Pas utilisé pour les nuages de points (les couleurs RVB des nuages sont prévues plus tard). |
| **IR** *(Infrarouge)* | Même capteur que le flux *Depth* (intensité lumineuse à 850 nm) | **640 × 576 @ 30 fps** *(identique au Depth)* | **Optionnel.** Utile pour diagnostiquer les reflets ou filmer dans l'obscurité totale. Non requis par les pipelines actuels. |
| **PointCloud** *(Nuage 3D)* | Calcul temps réel combinant *Depth* et les paramètres optiques | Aperçu 3D interactif | Permet de vérifier visuellement le relief 3D de la scène avant d'enregistrer. |

> **Pourquoi rester en 640 × 576 @ 30 fps sur le flux Depth plutôt que 1024 × 1024 @ 15 fps ?**
> * En 640 × 576 (*NFOV*), la portée utile atteint **3,86 m** et la cadence de **30 fps** évite le flou de mouvement.
> * Le mode 1024 × 1024 (*WFOV*) limite la portée à **2,21 m**, ouvre l'angle à 120° (captant beaucoup trop le sol et le plafond) et divise la fluidité par deux (15 fps).

---

## 2. Tests diagnostics avant une prise de vue

Lancez **`OrbbecViewer.exe`** (situé dans `C:\Program Files\ORBBECSDK 2.10.6\bin\OrbbecViewer.exe`) et effectuez ces quatre vérifications rapides :

1. **Détection USB 3.0 :** dans le panneau en haut à gauche, vérifiez que **`Orbbec Femto Bolt`** apparaît bien en mode **USB 3.0 / 3.2** (si `USB 2.0` s'affiche, changez de port USB ou de câble, car la bande passante sera insuffisante).
2. **Activation des flux :** dans la barre supérieure, cliquez sur **`Depth`** et **`Color`** pour les activer (icônes en bleu).
3. **Contrôle des distances :** survolez le sujet avec le curseur de la souris sur la fenêtre *Depth*. La barre d'état affiche la distance exacte en millimètres (Z). Vérifiez que le sujet se situe entre **2,3 m et 3,4 m** de la caméra (zone de travail détaillée au Guide 4, §2).
4. **Détection des « trous » infrarouges (pixels noirs Z = 0) :**
   * Les surfaces **noir mat très absorbantes** (velours noir, certains synthétiques), les **vitres/miroirs** et le **soleil direct** renvoient 0 mm (zones noires sur la carte Depth).
   * Si des trous apparaissent sur les vêtements ou les chaussures du sujet, ajustez l'éclairage ou demandez au sujet de porter des vêtements plus clairs/mats.

---

## 3. Qu'est-ce qu'un fichier `.bag` et options d'enregistrement

### 3.1. Pourquoi le format `.bag` et non `.mp4` ?
Le fichier **`.bag`** (format standard *ROS bag v2.0*) est un conteneur scientifique qui enregistre **sans perte géométrique** :
* Les matrices de distance brutes 16 bits en millimètres (`Depth`) ;
* Les images couleur synchronisées (`Color`) ;
* Les **paramètres intrinsèques optiques** de la caméra (fx, fy, cx, cy), indispensables pour projeter un pixel (u, v) en coordonnées 3D réelles (X, Y, Z) en mètres. Ils sont conservés dans les `.npz` de nuages de points.

### 3.2. Configurer les options d'enregistrement dans Orbbec Viewer
Dans le panneau latéral gauche d'Orbbec Viewer, dépliez la section **`Record Playback`** :

1. **Dossier de sauvegarde (point critique sous Windows) :**
   * Par défaut, Orbbec Viewer tente d'écrire dans `C:\Program Files\ORBBECSDK 2.10.6\bin\`, ce qui est **bloqué par Windows** sans droits administrateur.
   * Cliquez sur l'icône de dossier à côté du chemin **`Record`** et sélectionnez directement :
     `D:\GITHUB\opera\orbbec\projets\captures\bag\`
2. **Flux enregistrés :**
   * Orbbec Viewer enregistre automatiquement **tous les flux actuellement actifs à l'écran**.
   * Activez uniquement **`Color`** et **`Depth`** (désactivez `IR` : vous économiserez environ 25 % d'espace disque).
3. **Démarrer et arrêter la capture :**
   * Cliquez sur l'icône caméra / **`Start`** à côté de *Record* pour lancer l'enregistrement.
   * Recliquez sur **`Stop`** pour finaliser le fichier `.bag`. Vérifiez dans l'onglet **Logs** en bas de la fenêtre que le fichier a bien été écrit sans erreur.

---

## 4. Protocole de tournage : les trois règles à retenir

Le protocole complet est au **Guide 4**. Pour les extractions 3D :

* **La règle de la 1ère seconde à vide :** démarrez l'enregistrement avec **le champ totalement vide pendant 1 à 2 secondes** avant que la personne n'entre dans le cadre. L'extraction de nuages de points (Orbbec Studio, onglet 2, carte 2B) mémorise le décor fixe sur les **20 premières trames** (environ 0,7 s à 30 fps) : si quelqu'un est déjà dans l'image à ce moment, son corps est appris comme décor et disparaît du nuage.
* **Cadrage complet :** assurez-vous que la tête et les pieds restent intégralement visibles dans les fenêtres *Color* et *Depth* pendant tout le mouvement (essentiel pour la hauteur de caméra déduite des pieds et pour le verrouillage d'appui au sol en rigging).
* **Éviter les fonds proches :** laissez au moins 80 cm entre le sujet et le mur du fond pour faciliter la séparation corps/décor.

Et toujours : caméra **de niveau**, **immobile**, hauteur de l'objectif **mesurée et notée**.

---

## 5. Fonctionnalités utiles supplémentaires d'Orbbec Viewer

Orbbec Viewer embarque plusieurs outils avancés très utiles en phase de préparation :

* **Relecture hors-ligne (`Playback`) sans caméra :** vous pouvez ouvrir Orbbec Viewer sur n'importe quel PC (même sans caméra branchée), déplier **`Record Playback`**, cliquer sur l'icône dossier de **`Playback:`** et charger un `.bag` pour l'inspecter image par image.
* **Vue 3D temps réel (`PointCloud`) :** cliquez sur le bouton **`PointCloud`** dans la barre supérieure pour basculer en vue 3D interactive (rotation/zoom à la souris) et vérifier l'alignement spatial du nuage de points.
* **Alignement Depth-to-Color (`D2C`) :** dans les paramètres du panneau gauche (*Stream / Align*), l'option **D2C** permet de superposer visuellement la profondeur sur l'image couleur pour contrôler le calage des deux capteurs.
* **Modes de profondeur (`Depth Work Mode`) :** permet de basculer entre **NFOV** (*Narrow Field of View*, 75° × 65°, portée jusqu'à 3,86 m — recommandé) et **WFOV** (*Wide Field of View*, 120° × 120°, portée 2,21 m — utile uniquement si le sujet est très proche, à moins de 1 m).
* **Contrôle d'exposition et gain (`Color / Depth Sensor`) :** permet de décocher l'exposition automatique (*Auto Exposure*) du capteur couleur sous un éclairage de studio variable afin d'éviter le flou de mouvement.
* **Mise à jour du Firmware (`Device` → `Firmware Update`) :** permet de vérifier la version du micrologiciel interne de la Femto Bolt et de le mettre à jour si nécessaire.

---

## 6. Après l'enregistrement

1. Ouvrez Orbbec Studio, **onglet 1** : le `.bag` le plus récent est proposé. Lancez **▶ Lire** pour le visionner et, si besoin, le découper (marqueurs IN / OUT).
2. Passez à l'**onglet 2** pour extraire le squelette 3D ou le nuage de points (Guide 3).
3. Notez la **fiche de capture** (Guide 4, §7) : hauteur réelle de l'objectif, taille du danseur, tenue.
