# Guide 4 — Tournage et contrôle d'une capture (à lire avant de filmer)

Principe : **un bon tournage vaut mieux qu'un nettoyage compliqué.** On filme selon ce guide, on lance `check_capture.py`, et si le verdict est **À REFAIRE**, on refilme au lieu de chercher un réglage.

---

## 1. Matériel et réglages Orbbec Viewer

* Flux **Color** (1920×1080 @ 30 fps, MJPG) et **Depth** (640×576 @ 30 fps, NFOV) uniquement ; pas d'IR.
* Enregistrer dans `PROJETS\captures\bag\` (voir Guide 2).
* Caméra **de niveau** (niveau à bulle ou application de niveau sur téléphone), immobile, sur pied. Ne pas la toucher après le début de la capture.
* **Mesurer la hauteur de l'objectif au sol** (mètre ruban) et la noter : elle est demandée à l'extraction (`--camera-height`).

## 2. Où placer la caméra et le danseur (géométrie)

Le champ vertical de la caméra couleur est de ±25,7°. Pour voir les pieds **et** le haut du corps (bras levés compris), il faut une distance minimale :

`distance min ≈ 2,1 × max(hauteur caméra ; hauteur du point le plus haut − hauteur caméra) × 1,1`

| Point le plus haut du danseur | Caméra à 0,75 m | Caméra à 1,00 m | Caméra à 1,15–1,20 m |
| :--- | :--- | :--- | :--- |
| 1,90 m (debout) | 2,6 m | **2,3 m** | 2,6–2,7 m |
| 2,30 m (bras levés, saut) | 3,5 m (trop loin) | **3,0 m** | **2,6–2,7 m** |

Conséquences pratiques :
* **Caméra à environ 1,00–1,15 m** (hauteur de poitrine) : c'est la position qui permet de se rapprocher le plus tout en gardant tête et pieds.
* **Zone de travail du danseur : entre 2,3 m et 3,4 m de la caméra.** Au-delà de 3,4 m la profondeur devient imprécise (portée NFOV 3,86 m) ; en deçà de 1,8 m le corps sort du cadre.
* **Largeur** : à 3 m, le champ couleur fait 5,1 m. Gardez le danseur à ±1,5 m de l'axe, bras écartés compris.
* Marquez la zone au sol (ruban adhésif) : une ligne à 2,3 m et une à 3,4 m.

## 3. Tenue (très important pour la profondeur)

* **Vêtements clairs, mats, ajustés** : le laser infrarouge est absorbé par le noir mat et réfléchi par le brillant, ce qui crée des trous de profondeur (surtout sur les jambes).
* Pas de pull long, de jupe ample ni de manteau : les hanches sont mal détectées et les proportions faussées.
* Pas de chaussures noires brillantes ; cheveux attachés, pas de grand chapeau.
* Plusieurs danseurs : **couleurs différentes**.

## 4. Lieu et lumière

* **Pas de soleil direct** dans le champ ; éviter une fenêtre en contre-jour derrière le danseur.
* Éclairage homogène (rideaux tirés ou lumière artificielle uniforme).
* **Au moins 80 cm entre le danseur et le mur du fond.**
* Dégager le champ : meubles, chaises et manteaux sont parfois détectés comme des personnes.

## 5. Protocole de tournage (dans cet ordre)

1. **Champ vide pendant 1 à 2 s** (personne dans l'image).
2. Le danseur entre, se place **de face** dans la zone, pieds écartés de la largeur des hanches.
3. **T-pose de 3 s** : debout et droit, bras tendus à l'horizontale, paumes vers le bas, regard devant. Elle sert à calibrer les os.
4. **Le mouvement** (au minimum 5 s). Rester dans la zone de travail : pas de marche vers la caméra.
5. **T-pose de 3 s à la fin** (facultatif mais conseillé sur les longues prises : elle permet de contrôler la dérive).
6. Laisser tourner 1 s, puis arrêter.

Pour tester un **demi-tour** ou un tour complet : le faire lentement la première fois, en restant sur place.

## 6. Plusieurs danseurs (jusqu'à 4)

* Les faire **entrer séparément** dans le champ, T-pose en ligne, espacés d'au moins 0,5 m.
* Éviter les croisements serrés et les contacts prolongés : les identités peuvent s'inverser.
* Utiliser le détecteur `yolo` (`--detector yolo --max-persons N`).

## 7. Fiche de capture (à noter pour CHAQUE prise)

| À noter | Pourquoi |
| :--- | :--- |
| Nom du fichier `.bag` | Retrouver la prise |
| Hauteur réelle de l'objectif (m) | `--camera-height` |
| Taille réelle de chaque danseur (m) | `--height` du contrôle d'échelle |
| Tenue (clair/sombre, long/ajusté) | Expliquer une profondeur manquante |
| Caméra de niveau ? | La verticale en dépend |

## 8. Après le tournage

```powershell
python extract_skeleton.py ..\captures\bag\NOM.bag --detector mediapipe --camera-height 1.05
python check_capture.py ..\captures\npx\skeleton_3d_NOM_mediapipe.npz --height 1.70 --camera-height 1.05
```

Le script affiche **EXPLOITABLE**, **EXPLOITABLE AVEC RÉSERVES** ou **À REFAIRE**, avec la correction à apporter au tournage. Ne lancez le nettoyage que si le verdict n'est pas « À REFAIRE ».

## 9. Quand refaire la prise

| Message de `check_capture.py` | Cause | Correction au tournage |
| :--- | :--- | :--- |
| cadrage < 60 % | Tête ou pieds hors de l'image | Reculer le danseur ou relever la caméra (tableau §2) |
| distance < 60 % du temps entre 1,8 et 3,4 m | Danseur trop près ou trop loin | Marquer la zone, rester dedans |
| profondeur du haut du corps < 50 % | Soleil, noir mat, brillant | Lumière, tenue |
| profondeur des jambes < 50 % (ATTENTION) | Pantalon sombre ou ample | Pantalon clair, mat, ajusté |
| aucune T-pose | Oubli | T-pose de 3 s au début |
| verticale incohérente | Caméra penchée ou hauteur fausse | Caler la caméra de niveau, remesurer la hauteur |
| échelle > 10 % d'écart | Hauteur de caméra ou taille fausse | Remesurer |

## 10. Deux usages, deux exigences

* **Corps de la capture conservé** : les proportions globales comptent (distinguer un petit d'un grand) → hauteur de caméra exacte, taille réelle notée, tenue ajustée, T-pose obligatoire.
* **Mouvement transféré sur un modèle riggé** (Mixamo ou votre `.blend`) : les longueurs d'os sont remplacées par celles du modèle ; ce sont **les angles, le rythme et la trajectoire** qui comptent → cadrage complet, pas d'occlusion prolongée, peu de sorties de champ. La T-pose reste utile (référence de pose neutre).
