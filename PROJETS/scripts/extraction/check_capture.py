# -*- coding: utf-8 -*-
"""
check_capture.py - Verdict rapide sur une capture : EXPLOITABLE, EXPLOITABLE AVEC RÉSERVES ou À REFAIRE.

À lancer sur le .npz BRUT (celui de extract_skeleton.py), avant le nettoyage :

    python check_capture.py ..\\captures\\npx\\skeleton_3d_anne_mediapipe.npz
    python check_capture.py fichier.npz --height 1.70          # taille réelle du danseur (m) : contrôle d'échelle
    python check_capture.py fichier.npz --camera-height 0.75   # hauteur réelle de l'objectif (m)

Le but : décider en 5 secondes s'il faut refilmer, au lieu de régler le nettoyage cas par cas.
Chaque contrôle donne OK / ATTENTION / ÉCHEC, avec la correction à apporter au tournage.
Code de sortie : 0 = exploitable, 1 = avec réserves, 2 = à refaire.
Avec --soft-exit : 0 aussi pour « avec réserves » (l'interface enchaîne ainsi vers le nettoyage ; seul « à refaire » arrête).
"""
# --- ajouté par reorganiser.py : la racine scripts\ (orbbec_core, sdk_loader...) doit être sur sys.path ---
import os as _os, sys as _sys
ROOT_DIR = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
if ROOT_DIR not in _sys.path:
    _sys.path.insert(0, ROOT_DIR)
# ---------------------------------------------------------------------------------------------
import argparse, os, sys
# (chemin de la racine ajouté plus haut)
import numpy as np
from orbbec_core.npzv2 import SkeletonSequence
from orbbec_core.clean import joints_in_frame, find_tpose

OK, WARN, FAIL = "OK", "ATTENTION", "ÉCHEC"
FRAME_JOINTS = [0, 11, 12, 23, 24, 27, 28, 29, 30, 31, 32]      # tête, épaules, hanches, chevilles, talons, orteils
LEVEL_UP = np.array([0.0, -1.0, 0.0])
Z_MIN, Z_MAX = 1.8, 3.4                                          # zone de travail conseillée (m)
DEPTH_MAX = 3.86                                                 # portée Depth NFOV non binné (m) ; 5,46 m en NFOV binned 320x288


# (nom, points de départ, points d'arrivée, longueur attendue en fraction de la taille : proportions de Drillis & Contini)
BONES = [("cuisse G", [23], [25], 0.245), ("cuisse D", [24], [26], 0.245), ("jambe G", [25], [27], 0.246),
         ("jambe D", [26], [28], 0.246), ("torse", [11, 12], [23, 24], 0.31), ("cou", [7, 8], [11, 12], 0.11)]
BONE_TOL_OK, BONE_TOL_WARN = 0.15, 0.30                         # écart relatif aux proportions humaines
BONE_CV_MAX = {"cou": 0.22}                                     # variation de longueur dans le temps (écart-type / médiane)
BONE_CV_DEFAULT = 0.15


def bone_stats(J, fr, height):
    """[(nom, longueur médiane m, variation relative, rapport longueur / longueur attendue)] sur les trames `fr`."""
    out = []
    for name, A, B, k in BONES:
        L = np.linalg.norm(J[fr][:, A].mean(1) - J[fr][:, B].mean(1), axis=1)
        L = L[np.isfinite(L)]
        if L.size >= 10 and np.median(L) > 0:
            med = float(np.median(L))
            out.append((name, med, float(L.std() / med), med / (k * height)))
    return out


def far_fraction(seq, p):
    """Part des trames où les hanches sont au-delà de la portée Depth (0..1)."""
    pres = seq.present[:, p]
    z = 0.5 * (seq.joints[:, p, 23, 2] + seq.joints[:, p, 24, 2])
    ok = pres & np.isfinite(z)
    return float((z[ok] > DEPTH_MAX).mean()) if ok.any() else 0.0


def feet_level(J, C, present, up, d):
    """5e percentile de la hauteur des pieds au-dessus du sol (m) : doit être proche de 0."""
    h = d + J[:, [29, 30, 31, 32]] @ up
    ok = present & np.all(C[:, [29, 30, 31, 32]] >= 0.3, axis=1) & np.all(np.isfinite(h), axis=1)
    return float(np.percentile(h[ok].min(axis=1), 5)) if ok.sum() >= 10 else None


def best_vertical(seq, d):
    """Choisit la verticale du .npz ou, à défaut, la caméra de niveau, selon la position des pieds. Renvoie (up, note)."""
    good = lambda v: v is not None and -0.10 <= v <= 0.20
    up = seq.up_vector if np.all(np.isfinite(seq.up_vector)) else LEVEL_UP
    if np.degrees(np.arccos(np.clip(-up[1], -1, 1))) <= 3.0:       # quasi de niveau : l'écart est négligeable
        return up, None
    res = {}
    for name, u in (("détectée", up), ("de niveau", LEVEL_UP)):
        res[name] = [feet_level(seq.joints[:, p], seq.confidence[:, p], seq.present[:, p], u, d) for p in range(seq.n_persons)]
    ok = lambda name: all(good(v) for v in res[name] if v is not None)
    tilt = float(np.degrees(np.arccos(np.clip(-up[1], -1, 1))))
    if ok("détectée"):
        return up, None
    if ok("de niveau"):
        return LEVEL_UP, (f"la verticale du .npz (inclinée de {tilt:.1f}°) place les pieds hors du sol ; "
                          f"caméra supposée DE NIVEAU (pieds à {np.nanmin([v for v in res['de niveau'] if v is not None]):+.2f} m)")
    return up, "aucune verticale ne place les pieds au sol : hauteur de caméra probablement fausse"


def check_person(seq, p, d, up, intr, size, height, far=0.0):
    J, C, M, pres = seq.joints[:, p], seq.confidence[:, p], seq.measured[:, p], seq.present[:, p]
    out, fps = [], seq.fps
    add = lambda status, name, msg, fix="": out.append((status, name, msg, fix))
    n = int(pres.sum())
    if n < 10:
        add(FAIL, "présence", f"seulement {n} trames", "personne détectée trop brièvement")
        return out, 0.0

    # 1. cadrage : tête et pieds dans l'image
    inside = np.all(joints_in_frame(J[:, FRAME_JOINTS], intr, size, margin=-15), axis=1) & pres
    frac_in = inside[pres].mean()
    cut = [name for name, js in (("la tête", [0]), ("les pieds", [27, 28, 29, 30, 31, 32]))
           if not np.all(joints_in_frame(J[pres][:, js], intr, size, margin=-15), axis=1).mean() > 0.85]
    st = OK if frac_in >= 0.85 else WARN if frac_in >= 0.60 else FAIL
    add(st, "cadrage", f"corps entier dans l'image sur {100 * frac_in:.0f} % des trames" + (f" ({' et '.join(cut)} sortent du cadre)" if cut else ""),
        "reculez le danseur ou relevez la caméra (voir guide : zone de travail)" if st != OK else "")

    # 2. distance
    z = 0.5 * (J[:, 23, 2] + J[:, 24, 2])
    inz = pres & (z >= Z_MIN) & (z <= Z_MAX)
    frac_z = inz[pres].mean()
    st = OK if frac_z >= 0.85 else WARN if frac_z >= 0.60 else FAIL
    add(st, "distance", f"hanches à {np.nanmedian(z[pres]):.2f} m (de {np.nanmin(z[pres]):.2f} à {np.nanmax(z[pres]):.2f} m) ; "
                        f"{100 * frac_z:.0f} % du temps entre {Z_MIN} et {Z_MAX} m",
        ("" if st == OK else f"sujet hors portée Depth (> {DEPTH_MAX} m) : rapprochez-le à {Z_MIN}-{Z_MAX} m, ou enregistrez Depth en NFOV binned (portée 5,46 m)"
         if far >= 0.5 else f"restez entre {Z_MIN} et {Z_MAX} m de la caméra"))
    far_cause = "cause probable : sujet hors portée Depth (voir « distance »), pas l'éclairage"

    # 3. profondeur mesurée (haut du corps, puis jambes)
    up_meas = M[pres][:, [11, 12, 13, 14, 15, 16, 23, 24]].mean()
    st = OK if up_meas >= 0.75 else WARN if up_meas >= 0.30 else FAIL   # seuil abaissé : Étienne (pull sombre, 44 %) donne un bon résultat
    add(st, "profondeur du haut du corps", f"mesurée par le capteur à {100 * up_meas:.0f} %",
        ("" if st == OK else far_cause if far >= 0.5 else "éclairage plus homogène, pas de soleil direct, éviter noir mat/brillant"))
    leg_meas = M[pres][:, [25, 26, 27, 28]].mean()
    st = OK if leg_meas >= 0.50 else WARN
    add(st, "profondeur des jambes", f"mesurée à {100 * leg_meas:.0f} %",
        ("" if st == OK else far_cause if far >= 0.5 else "jambes estimées : pantalon clair, mat et ajusté recommandé"))

    # 4. T-pose
    segs = find_tpose(J, pres, fps, min_len_s=0.4)
    add(OK if segs else WARN, "T-pose", ("trouvée : " + ", ".join(f"{seq.t[a]:.1f}-{seq.t[b]:.1f} s" for a, b in segs)) if segs else "aucune T-pose de 0,4 s",
        "" if segs else "ajoutez 3 s de T-pose au début (bras horizontaux, de face)")

    # 5. durée utile
    useful = inside & inz & (M[:, [11, 12, 23, 24]].mean(1) >= 0.5)
    sec = useful.sum() / fps
    total = seq.t[-1] + 1.0 / fps
    st = OK if sec >= 3 else WARN if useful.sum() >= 10 else FAIL
    add(st, "durée utile", f"{sec:.1f} s de trames exploitables sur {total:.1f} s", "" if st == OK else "clip trop court ou trop souvent hors zone")

    # 6. échelle : taille estimée (comparée à la taille réelle si --height est donné)
    H = lambda j: d + J[:, j] @ up
    nose = H(0)[useful] if useful.sum() >= 5 else H(0)[pres]
    est = float(np.nanpercentile(nose, 90)) + 0.12                    # sommet du crâne ≈ nez + 12 cm
    if height:
        err = est / height - 1
        st = OK if abs(err) <= 0.05 else WARN if abs(err) <= 0.10 else FAIL
        add(st, "échelle", f"taille estimée {est:.2f} m pour {height:.2f} m déclarés ({100 * err:+.0f} %)",
            "vérifiez la hauteur de caméra, la verticale et la taille réelle" if st != OK else "")
    else:
        add(OK, "taille estimée", f"{est:.2f} m (information ; --height pour la comparer à la taille réelle)")

    # 7. proportions du squelette brut : un cou de 30 cm ou des os qui varient beaucoup = profondeur prédite fausse
    ref_h = height if height else est
    bs = bone_stats(J, useful if useful.sum() >= 10 else pres, ref_h)
    if len(bs) >= 4:
        dev = max(abs(r - 1) for _, _, _, r in bs)
        st = OK if dev <= BONE_TOL_OK else WARN if dev <= BONE_TOL_WARN else FAIL
        bad = ", ".join(f"{n} {100 * (r - 1):+.0f} %" for n, _, _, r in bs if abs(r - 1) > BONE_TOL_OK)
        add(st, "proportions du squelette",
            f"os à ±{100 * dev:.0f} % des proportions humaines (taille {ref_h:.2f} m)" if st == OK else f"hors proportions humaines : {bad}",
            "" if st == OK else "vérifiez --height et la hauteur de caméra ; sinon la profondeur des jambes ou de la tête est mal estimée")
        unst = ", ".join(f"{n} {100 * cv:.0f} %" for n, _, cv, _ in bone_stats(J, pres, ref_h)      # toutes les trames présentes
                         if cv > BONE_CV_MAX.get(n, BONE_CV_DEFAULT))
        add(WARN if unst else OK, "stabilité des os",
            f"longueur qui varie trop dans le temps : {unst}" if unst else "longueurs d'os stables dans le temps",
            "profondeur instable : le nettoyage recalibre les os, mais contrôlez le résultat sur la figure" if unst else "")
    return out, sec


def main():
    ap = argparse.ArgumentParser(description="Verdict : la capture est-elle exploitable ?")
    ap.add_argument("npz")
    ap.add_argument("--height", type=float, nargs="+", default=None, help="Taille(s) réelle(s) (m), une par personne dans l'ordre")
    ap.add_argument("--camera-height", type=float, default=None, help="Hauteur réelle de l'objectif (m), si différente de celle du .npz")
    ap.add_argument("--soft-exit", action="store_true", help="Code 0 aussi pour « exploitable avec réserves »")
    a = ap.parse_args()
    seq = SkeletonSequence.load(a.npz)
    d = a.camera_height if a.camera_height is not None else (float(seq.floor_plane[3]) if seq.has_floor() else None)
    print("=" * 74)
    print(f"{os.path.basename(a.npz)} : {seq.n_frames} trames, {seq.t[-1]:.1f} s, {seq.n_persons} personne(s), détecteur {seq.detector}")
    if d is None:
        print("Hauteur de caméra inconnue : ré-extrayez avec la version 0.7 (hauteur déduite des pieds).")
        return 2
    up, note = best_vertical(seq, d)
    meth = "donnée" if a.camera_height is not None else {"feet_auto": "déduite des pieds", "default": "VALEUR PAR DÉFAUT (à vérifier)",
                                                        "user_height": "donnée à l'extraction"}.get(seq.floor_method, seq.floor_method)
    print(f"Hauteur de caméra : {d:.2f} m ({meth})")
    if note:
        print("ATTENTION verticale :", note)
    intr, size = tuple(seq.intrinsics), tuple(seq.image_size)
    worst, causes = 0, []
    for p in range(seq.n_persons):
        h = a.height[p] if a.height and p < len(a.height) else None
        far = far_fraction(seq, p)
        if far >= 0.5:
            causes.append((int(seq.person_ids[p]), far))
        res, sec = check_person(seq, p, d, up, intr, size, h, far)
        print("-" * 74)
        print(f"PERSONNE {int(seq.person_ids[p])}")
        for st, name, msg, fix in res:
            print(f"  [{st:9s}] {name:28s} {msg}")
            if fix:
                print(f"{'':14s}-> {fix}")
            worst = max(worst, 2 if st == FAIL else 1 if st == WARN else 0)
    for pid, f in causes:
        print(f"CAUSE PRINCIPALE (personne {pid}) : au-delà de {DEPTH_MAX} m (portée Depth) pendant {100 * f:.0f} % du temps ; "
              f"profondeur, durée utile et distance en découlent. Rapprochez le sujet ou passez Depth en NFOV binned.")
    print("=" * 74)
    print(["VERDICT : EXPLOITABLE", "VERDICT : EXPLOITABLE AVEC RÉSERVES (voir les ATTENTION)", "VERDICT : À REFAIRE (voir les ÉCHEC)"][worst])
    print("=" * 74)
    return 0 if (a.soft_exit and worst == 1) else worst


if __name__ == "__main__":
    sys.exit(main())
