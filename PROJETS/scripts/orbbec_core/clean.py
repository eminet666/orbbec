# -*- coding: utf-8 -*-
"""
clean.py - Nettoyage d'un squelette 3D brut (npz v2) : de la mesure bruitée au squelette « rigide ».

Étapes (par personne) :
  1. frames inutilisables : corps coupé par le bord de l'image (entrée/sortie du champ) -> absent ;
  2. inversions gauche/droite de MediaPipe corrigées (continuité temporelle, par groupe bras/jambes/visage) ;
  3. valeurs aberrantes (sauts d'une trame) détectées par un filtre de Hampel -> poids nul ;
  4. lissage « zéro-phase » (Whittaker, sans retard) pondéré par la confiance, fréquence de coupure par articulation ;
  5. longueurs d'os calibrées (de préférence sur les T-poses), symétrisées gauche/droite ;
  6. squelette reconstruit de la racine vers les extrémités avec ces longueurs CONSTANTES : c'est lui que
     le rigging transformera en rotations.
"""
from __future__ import annotations

import copy

import numpy as np
from scipy.linalg import solve_banded
from scipy.ndimage import median_filter

from .npzv2 import SkeletonSequence

PAIRS = [(1, 4), (2, 5), (3, 6), (7, 8), (9, 10), (11, 12), (13, 14), (15, 16), (17, 18), (19, 20),
         (21, 22), (23, 24), (25, 26), (27, 28), (29, 30), (31, 32)]
PARTNER = np.arange(33)
for _a, _b in PAIRS:
    PARTNER[_a], PARTNER[_b] = _b, _a
GROUPS = {"bras": list(range(11, 23)), "jambes": list(range(23, 33)), "visage": list(range(1, 11))}
KEY = [0, 11, 12, 13, 14, 15, 16, 23, 24, 25, 26, 27, 28]

CUTOFF_HZ = np.full(33, 6.0)
CUTOFF_HZ[0:11] = 5.0
CUTOFF_HZ[11:13] = 4.0
CUTOFF_HZ[13:15] = 6.0
CUTOFF_HZ[15:23] = 7.0
CUTOFF_HZ[23:25] = 4.0
CUTOFF_HZ[25:27] = 5.0
CUTOFF_HZ[27:33] = 6.0
HAMPEL_FLOOR = np.full(33, 0.05)
HAMPEL_FLOOR[15:23] = 0.09
HAMPEL_FLOOR[27:33] = 0.08


def _unit(v, eps=1e-9):
    n = np.linalg.norm(v, axis=-1, keepdims=True)
    return v / np.maximum(n, eps)


def joints_in_frame(J, intr, size, margin=0.0):
    fx, fy, cx, cy = intr
    W, H = size
    z = np.maximum(J[..., 2], 0.05)
    u, v = fx * J[..., 0] / z + cx, fy * J[..., 1] / z + cy
    return (u >= -margin) & (u < W + margin) & (v >= -margin) & (v < H + margin)


# --------------------------------------------------------------------------- 2. inversions gauche/droite
def _viterbi_swap(A, B, mu, cap):
    """Chemin optimal d'états {0 = brut, 1 = permuté} sur une suite de trames consécutives.
    A, B : (T,k,3) positions brutes / permutées. Coût = déplacements entre trames (écrêtés à `cap` par
    articulation, pour qu'une aberration ne domine pas) + mu par trame passée à l'état « permuté »."""
    T = len(A)
    X = (A, B)
    cost = np.array([0.0, mu])
    back = np.zeros((T, 2), np.int8)
    for t in range(1, T):
        new = np.zeros(2)
        for s in (0, 1):
            tr = [np.minimum(np.linalg.norm(X[s][t] - X[sp][t - 1], axis=1), cap).sum() for sp in (0, 1)]
            c = [cost[0] + tr[0], cost[1] + tr[1]]
            back[t, s] = int(c[1] < c[0])
            new[s] = min(c) + (mu if s == 1 else 0.0)
        cost = new
    st = np.zeros(T, np.int8)
    st[-1] = int(cost[1] < cost[0])
    for t in range(T - 1, 0, -1):
        st[t - 1] = back[t, st[t]]
    return st


def fix_lr_flips(J, valid, mu_per_joint=0.02, cap=0.6):
    """
    Corrige les inversions gauche/droite par recherche globale (Viterbi), groupe par groupe.
    Contrairement à une comparaison trame à trame, une fausse détection isolée ne peut pas enfermer le
    résultat dans un état inversé : l'état « permuté » coûte `mu` par trame et n'est retenu que s'il réduit
    nettement le mouvement total. Renvoie (J corrigé, nombre de trames permutées par groupe, trames permutées
    par groupe) ; ces dernières permettent d'appliquer la même correction à d'autres tableaux (apply_swaps).
    """
    out = J.copy()
    counts = {k: 0 for k in GROUPS}
    swaps = {k: np.zeros(0, int) for k in GROUPS}
    runs, start = [], None
    for t in range(len(J) + 1):
        ok = t < len(J) and valid[t]
        if ok and start is None:
            start = t
        if not ok and start is not None:
            if t - start >= 3:
                runs.append((start, t))
            start = None
    for name, idx in GROUPS.items():
        idx = np.array(idx)
        part = PARTNER[idx]
        if not np.isin(part, idx).all():
            continue
        allsw = []
        for a, b in runs:
            A, B = J[a:b][:, idx], J[a:b][:, part]
            st = _viterbi_swap(A, B, mu_per_joint * len(idx), cap)
            sw = np.where(st == 1)[0] + a
            out[sw[:, None], idx[None, :]] = J[sw[:, None], part[None, :]]
            allsw.append(sw)
        swaps[name] = np.concatenate(allsw) if allsw else np.zeros(0, int)
        counts[name] = int(len(swaps[name]))
    return out, counts, swaps


def apply_swaps(X, swaps):
    """Applique à X (T,33,k) les mêmes permutations gauche/droite que celles trouvées par fix_lr_flips."""
    out = X.copy()
    for name, sw in swaps.items():
        if len(sw) == 0:
            continue
        idx = np.array(GROUPS[name])
        part = PARTNER[idx]
        out[sw[:, None], idx[None, :]] = X[sw[:, None], part[None, :]]
    return out


# --------------------------------------------------------------------------- 3. aberrations
def _interp_invalid(J, valid):
    out = J.copy()
    idx = np.where(valid)[0]
    if len(idx) < 2:
        return np.nan_to_num(out)
    t = np.arange(len(J))
    for j in range(J.shape[1]):
        for c in range(3):
            out[:, j, c] = np.interp(t, idx, J[idx, j, c])
    return out


def hampel_outliers(J, valid, k=3.5, win=7):
    Jf = _interp_invalid(J, valid)
    med = median_filter(Jf, size=(win, 1, 1), mode="nearest")
    dev = np.abs(Jf - med)
    mad = median_filter(dev, size=(win, 1, 1), mode="nearest")
    thr = np.maximum(HAMPEL_FLOOR[None, :, None], k * 1.4826 * mad)
    return ((dev > thr).any(axis=2)) & valid[:, None]


# --------------------------------------------------------------------------- 4. lissage de Whittaker
def _dtd(T):
    ab = np.zeros((5, T))
    main = np.full(T, 6.0)
    main[[0, -1]] = 1.0
    main[[1, -2]] = 5.0
    o1 = np.full(T - 1, -4.0)
    o1[[0, -1]] = -2.0
    ab[2] = main
    ab[1, 1:] = o1
    ab[3, :-1] = o1
    ab[0, 2:] = 1.0
    ab[4, :-2] = 1.0
    return ab


def whittaker(Y, w, lam):
    """Lissage pondéré sans retard de Y (T,k), poids w (T,), rugosité lam."""
    T = len(Y)
    if T < 5 or lam <= 0:
        return Y.copy()
    ab = lam * _dtd(T)
    ab[2] += np.maximum(w, 1e-6)
    return solve_banded((2, 2), ab, Y * np.maximum(w, 1e-6)[:, None])


def smooth_joints(J, W, fps, scale=1.0, reliable=None, z_weight_unreliable=0.3):
    """Lissage dans l'espace (a = x/z, b = y/z, z) : la direction de visée d'une articulation (issue des pixels
    de MediaPipe, précis) est lissée à part de sa profondeur (bruitée, voire estimée). Les articulations sans
    profondeur fiable (`reliable` faux) pèsent peu sur le lissage de z."""
    out = J.copy()
    z = np.maximum(J[..., 2], 0.2)
    A, B = J[..., 0] / z, J[..., 1] / z
    for j in range(33):
        fc = CUTOFF_HZ[j] * scale
        lam = (fps / (2 * np.pi * fc)) ** 4
        lam_ray = lam                                       # même coupure que la profondeur (le bruit 2D de MediaPipe n'est pas négligeable)
        wz = W[:, j] * (1.0 if reliable is None or reliable[j] else z_weight_unreliable)
        zs = whittaker(z[:, j:j + 1], wz, lam)[:, 0]
        ab = whittaker(np.stack([A[:, j], B[:, j]], 1), W[:, j], lam_ray)
        out[:, j, 2] = zs
        out[:, j, 0] = ab[:, 0] * zs
        out[:, j, 1] = ab[:, 1] * zs
    return out


def smooth_world(Wd, W, fps, scale=1.0):
    """Lisse le modèle 3D de MediaPipe pour les articulations qui orientent le torse (épaules et hanches)."""
    out = Wd.copy()
    for j in (11, 12, 23, 24):
        fc = CUTOFF_HZ[j] * scale
        out[:, j] = whittaker(Wd[:, j], W[:, j], (fps / (2 * np.pi * fc)) ** 4)
    return out


def world_axis_signs(J, Wd, valid, reliable):
    """Le repère du modèle 3D de MediaPipe n'est pas forcément orienté comme celui de la caméra. On déduit le
    signe de chaque axe (+1 / -1) par corrélation avec les positions MESURÉES (relatives au bassin) des
    articulations à profondeur fiable. Renvoie (signes (3,), corrélations (3,))."""
    hc = 0.5 * (J[:, 23] + J[:, 24])
    hw = 0.5 * (Wd[:, 23] + Wd[:, 24])
    idx = [j for j in range(33) if reliable[j] and j not in (23, 24)]
    rel_m = (J[valid][:, idx] - hc[valid][:, None])
    rel_w = (Wd[valid][:, idx] - hw[valid][:, None])
    sg, cr = np.ones(3), np.zeros(3)
    for a in range(3):
        m, w = rel_m[..., a].ravel(), rel_w[..., a].ravel()
        if m.std() > 1e-6 and w.std() > 1e-6:
            c = float(np.corrcoef(m, w)[0, 1])
            cr[a] = c
            # corrélation faible (corps de face : peu de relief) -> signe indéterminé : on garde +1, valeur trouvée
            # sur toutes les données réelles testées (mouv2 : corrélations 0,53 à 1,0), plutôt qu'un signe de hasard
            sg[a] = 1.0 if (c >= 0 or abs(c) < 0.3) else -1.0
    return sg, cr


# --------------------------------------------------------------------------- 5. T-pose & longueurs d'os
def find_tpose(J, valid, fps, min_len_s=0.6, gap_s=0.15, ext=0.40):
    min_len_s = max(0.1, min_len_s)
    lr = _unit(J[:, 11] - J[:, 12])
    l_ext = ((J[:, 15] - J[:, 11]) * lr).sum(1)
    r_ext = ((J[:, 16] - J[:, 12]) * -lr).sum(1)
    ok = (valid & (l_ext > ext) & (r_ext > ext)
          & (np.abs(J[:, 15, 1] - J[:, 11, 1]) < 0.15) & (np.abs(J[:, 16, 1] - J[:, 12, 1]) < 0.15)
          & (np.abs(J[:, 13, 1] - J[:, 11, 1]) < 0.12) & (np.abs(J[:, 14, 1] - J[:, 12, 1]) < 0.12))
    idx = np.where(ok)[0]
    segs, start = [], None
    for i, nxt in zip(idx, list(idx[1:]) + [None]):
        start = i if start is None else start
        if nxt is None or nxt - i > gap_s * fps:
            if (i - start + 1) >= min_len_s * fps:
                segs.append((int(start), int(i)))
            start = None
    return segs


def _lengths(J):
    hc, sc = 0.5 * (J[:, 23] + J[:, 24]), 0.5 * (J[:, 11] + J[:, 12])
    head = 0.5 * (J[:, 7] + J[:, 8])
    n = lambda a, b: np.linalg.norm(J[:, a] - J[:, b], axis=1)
    return {
        "hip_width": n(23, 24), "shoulder_width": n(11, 12), "torso": np.linalg.norm(sc - hc, axis=1),
        "neck": np.linalg.norm(head - sc, axis=1), "upper_arm": 0.5 * (n(11, 13) + n(12, 14)),
        "forearm": 0.5 * (n(13, 15) + n(14, 16)), "thigh": 0.5 * (n(23, 25) + n(24, 26)),
        "shin": 0.5 * (n(25, 27) + n(26, 28)),
    }


def _closest_on_line(P0, d, ray):
    """Abscisse s (le long de d) du point de la droite P0 + s·d le plus proche du rayon λ·ray."""
    a, b, c, dd, e = d @ d, d @ ray, ray @ ray, d @ P0, ray @ P0
    den = a * c - b * b
    return (b * e - c * dd) / den if abs(den) > 1e-9 else np.nan


ANKLE_HEIGHT = 0.075      # hauteur typique de l'articulation de la cheville au-dessus du sol (m)


def leg_lengths_tpose(J, mask, floor=None):
    """Cuisse et jambe (m) en supposant les jambes VERTICALES sous les hanches pendant la T-pose, avec la
    verticale donnée par le torse (profondeur mesurée). N'utilise que les rayons de visée des genoux et des
    chevilles : indépendant de leur profondeur, qui est estimée et biaisée."""
    hc, sc = 0.5 * (J[:, 23] + J[:, 24]), 0.5 * (J[:, 11] + J[:, 12])
    n = _unit(np.mean(_unit(sc - hc)[mask], axis=0))
    if floor is not None:
        n = _unit(np.asarray(floor[0], np.float64))          # verticale connue (sol/plafond/caméra de niveau) : plus fiable que l'axe du torse
    sk, sa = [], []
    for k in np.where(mask)[0]:
        for hp, kn, an in ((23, 25, 27), (24, 26, 28)):
            s1 = _closest_on_line(J[k, hp], -n, _unit(J[k, kn]))
            s2 = _closest_on_line(J[k, hp], -n, _unit(J[k, an]))
            if np.isfinite(s1) and np.isfinite(s2):
                sk.append(s1)
                sa.append(s2)
    if len(sk) < 6:
        return None
    knee, ankle = float(np.median(sk)), float(np.median(sa))
    if floor is not None:
        # Chevilles non mesurées en profondeur : on les cale sur le SOL connu (hauteur de caméra). En T-pose les
        # pieds sont au sol, donc cuisse + jambe = hauteur des hanches - hauteur de la cheville. Correction bornée
        # (+/- 25 %) pour ne jamais produire une jambe absurde si le sol fourni est faux.
        up, h = floor
        hip_h = h + float(np.median((hc[mask] @ up)))
        target = hip_h - ANKLE_HEIGHT
        if 1.0 <= target / max(ankle, 1e-6) <= 1.25 or 0.8 <= target / max(ankle, 1e-6) < 1.0:
            ankle = target
    return knee, ankle - knee


def shoulder_width_from_yaw(J, Wd, mask, min_cos=0.7, q=50.0, min_n=5):
    """Largeur d'épaules (m) : composante du vecteur épaule-épaule perpendiculaire au rayon de visée (ce que les
    pixels mesurent bien), divisée par cos(yaw) du modèle 3D MediaPipe ; médiane (percentile `q`) des trames de yaw < 45°."""
    v = J[mask][:, 11] - J[mask][:, 12]
    r = _unit(0.5 * (J[mask][:, 11] + J[mask][:, 12]))
    v = v - (v * r).sum(1, keepdims=True) * r
    w = Wd[mask][:, 11] - Wd[mask][:, 12]
    cy = np.abs(w[:, 0]) / np.maximum(np.hypot(w[:, 0], w[:, 2]), 1e-6)
    ok = cy >= min_cos
    if ok.sum() < min_n:
        return None
    return float(np.percentile(np.linalg.norm(v[ok], axis=1) / cy[ok], q))


def calibrate(J, W, valid, segs, Wd=None, floor=None):
    """Longueurs d'os (m) : médiane sur les T-poses si trouvées, sinon sur toutes les trames fiables.
    Cuisse et jambe : calibrées par la verticale en T-pose (sinon valeurs brutes, marquées non calibrées)."""
    mask = np.zeros(len(J), bool)
    method = "tous les frames fiables"
    if segs:
        for a, b in segs:
            mask[a:b + 1] = True
        method = f"T-pose ({len(segs)} segment(s))"
    mask &= valid
    good = valid & (W[:, KEY].mean(1) > 0.4)
    if segs and (mask & good).sum() >= 10:
        mask &= good
    elif not segs:
        mask = good if good.sum() >= 10 else valid
    if mask.sum() < 5:
        raise ValueError("Trop peu de trames fiables pour calibrer les longueurs d'os.")
    L = {k: float(np.median(v[mask])) for k, v in _lengths(J).items()}
    if Wd is not None and not segs:
        # Sans T-pose, les largeurs d'épaules et de bassin mesurées en 3D sont sous-estimées dès que le corps est
        # tourné (l'épaule cachée est mesurée à la distance du torse). Le modèle 3D de MediaPipe, lui, garde des
        # largeurs stables : on l'utilise, mis à l'échelle sur les longueurs verticales (torse, bras) mesurées.
        Lm = {k: float(np.median(v[mask])) for k, v in _lengths(Wd).items()}
        ratios = [L[k] / Lm[k] for k in ("torso", "upper_arm", "forearm") if Lm[k] > 1e-3]
        if ratios:
            sc = float(np.median(ratios))
            L["hip_width"], L["shoulder_width"] = sc * Lm["hip_width"], sc * Lm["shoulder_width"]
            method += f" ; largeurs d'après MediaPipe (échelle {sc:.2f})"
            # L'échelle MediaPipe n'est pas anthropométrique (bras 1,38 contre torse 1,08) : pour les épaules on
            # préfère l'étendue mesurée perpendiculairement au regard, divisée par cos(yaw) du modèle 3D.
            sw = shoulder_width_from_yaw(J, Wd, mask)
            if sw is not None:
                L["shoulder_width"] = sw
                method += f" ; épaules par étendue mesurée / cos(yaw)"
    legs = leg_lengths_tpose(J, mask, floor) if segs else None
    if legs is not None:
        L["thigh"], L["shin"] = legs
        method += " ; jambes par la verticale" + (" et le sol" if floor is not None else "")
    else:
        method += " ; jambes NON calibrées (pas de T-pose)"
    return L, method, int(mask.sum())


# --------------------------------------------------------------------------- 6. squelette à longueurs constantes
def place_on_ray(P, ray, length, prior_dist, guard=0.0, prev_pos=None, jump=0.20):
    """Point du rayon λ·ray situé à `length` du point P (intersection rayon-sphère). Deux solutions possibles :
    on garde celle dont la distance à la caméra est la plus proche de `prior_dist`. Si le rayon passe trop loin
    de P (aucune intersection), on garde la direction vers le point d'approche minimale avec la longueur exacte."""
    b = float(ray @ P)
    disc = b * b - float(P @ P) + length * length
    if guard > 0 and disc < (guard * length) ** 2:
        return None                          # rayon quasi tangent à la sphère : solution trop sensible au bruit
    if disc <= 0:
        return P + length * _unit(b * ray - P)
    sq = np.sqrt(disc)
    cands = (b - sq, b + sq)
    lam = min(cands, key=lambda v: abs(v - prior_dist))
    if prev_pos is not None:
        # continuité : l'a priori reste décisif, sauf si sa solution « saute » de plus de `jump` m par rapport à la
        # trame précédente alors que l'autre solution reste proche (évite la bascule entre les deux intersections)
        other = cands[0] if lam == cands[1] else cands[1]
        d_pick = float(np.linalg.norm(lam * ray - prev_pos))
        d_other = float(np.linalg.norm(other * ray - prev_pos))
        if d_pick > jump and d_other < d_pick:
            lam = other
    if lam < 0.2:
        lam = b + sq
    return lam * ray


def _leg_candidates(P, ray, length):
    """Les deux points du rayon situés à `length` de P : (2,3) positions et (2,) distances à la caméra."""
    b = float(ray @ P)
    disc = b * b - float(P @ P) + length * length
    if disc <= 0:                                   # rayon hors de la sphère : point d'approche minimale
        p = P + length * _unit(b * ray - P)
        return np.stack([p, p]), np.full(2, float(np.linalg.norm(p)))
    sq = np.sqrt(disc)
    lams = np.array([b - sq, b + sq])
    lams = np.where(lams < 0.2, b + sq, lams)
    return lams[:, None] * ray[None, :], lams


def _viterbi_two(pts, unary, cap):
    """Choix global (Viterbi) entre les 2 solutions de chaque trame : coût = termes a priori + déplacement entre
    trames consécutives (écrêté à `cap` m). Contrairement à un choix trame à trame, une trame ambiguë (jambes
    croisées) est tranchée par la continuité du mouvement avant ET après."""
    T = len(pts)
    cost, back = unary[0].copy(), np.zeros((T, 2), np.int8)
    for t in range(1, T):
        d = np.minimum(np.linalg.norm(pts[t][:, None, :] - pts[t - 1][None, :, :], axis=2), cap)   # [s, s']
        c = cost[None, :] + d
        back[t] = np.argmin(c, axis=1)
        cost = c[np.arange(2), back[t]] + unary[t]
    st = np.zeros(T, np.int8)
    st[-1] = int(np.argmin(cost))
    for t in range(T - 1, 0, -1):
        st[t - 1] = back[t, st[t]]
    return st


LEG_PRIOR_W, LEG_FLOOR_W, LEG_JUMP_CAP = 0.1, 0.3, 0.5


def refine_legs(J, out, valid, L, reliable, floor=None):
    """Genoux et chevilles dont la profondeur n'est pas mesurée : choix devant/derrière par Viterbi sur chaque
    suite de trames consécutives (genou d'abord, puis cheville autour du genou retenu). Termes a priori : écart à la
    profondeur estimée ; pour la cheville, proximité du sol (hauteur ~ ANKLE_HEIGHT) si le sol est connu."""
    idx = np.where(valid & np.all(np.isfinite(out[:, 23]), axis=1))[0]
    if len(idx) < 2:
        return out
    runs = np.split(idx, np.where(np.diff(idx) > 1)[0] + 1)
    for hp, kn, an, feet in ((23, 25, 27, (29, 31)), (24, 26, 28, (30, 32))):
        for run in runs:
            if len(run) < 2:
                continue
            for parent, c, length in ((hp, kn, L["thigh"]), (kn, an, L["shin"])):
                if reliable[c]:
                    continue
                cand = [_leg_candidates(out[t, parent], _unit(J[t, c]), length) for t in run]
                pts = np.stack([x[0] for x in cand])
                lams = np.stack([x[1] for x in cand])
                unary = LEG_PRIOR_W * np.abs(lams - np.linalg.norm(J[run, c], axis=1)[:, None])
                if floor is not None and c == an:
                    up, d = floor
                    h = d + pts @ up
                    unary = unary + LEG_FLOOR_W * np.minimum(np.abs(h - ANKLE_HEIGHT), 0.3)
                st = _viterbi_two(pts, unary, LEG_JUMP_CAP)
                out[run, c] = pts[np.arange(len(run)), st]
            if not (reliable[kn] and reliable[an]):
                for f in feet:
                    out[run, f] = out[run, an] + (J[run, f] - J[run, an])
    return out


LEG_MIN_KNEE, LEG_MIN_ANKLE = 0.15, 0.11      # écart minimal entre les deux genoux / chevilles (m) : épaisseur des jambes du mannequin


def _separate(o, a, b, pa, pb, length, dmin, last, key):
    """Écarte les articulations a et b (gauche/droite) si elles sont plus proches que dmin, en gardant les
    longueurs d'os (chaque point est reprojeté sur la sphère centrée sur son parent)."""
    d = o[a] - o[b]
    dist = float(np.linalg.norm(d))
    if dist >= dmin:
        return False
    if dist > 0.02:
        u = d / dist
        last[key] = u
    else:                                          # jambes confondues : on garde la direction de la trame précédente
        u = last.get(key)
        if u is None:
            u = _unit(o[23] - o[24])
    for _ in range(4):
        dist = float(np.linalg.norm(o[a] - o[b]))
        if dist >= dmin - 1e-3:
            break
        s = (dmin - dist) / 2
        o[a] = o[pa] + length * _unit(o[a] + u * s - o[pa])
        o[b] = o[pb] + length * _unit(o[b] - u * s - o[pb])
    return True


def separate_legs(out, valid, L, min_knee=None, min_ankle=None):
    """Évite que les deux jambes s'interpénètrent : genoux puis chevilles écartés au minimum ; la jambe suit le
    genou déplacé et les pieds suivent la cheville. Renvoie (out, nombre de trames modifiées)."""
    min_knee = LEG_MIN_KNEE if min_knee is None else min_knee
    min_ankle = LEG_MIN_ANKLE if min_ankle is None else min_ankle
    last, n = {}, 0
    for t in np.where(valid)[0]:
        o = out[t]
        if not np.all(np.isfinite(o[[23, 24, 25, 26, 27, 28]])):
            continue
        old = {j: o[j].copy() for j in (25, 26, 27, 28)}
        ch = _separate(o, 25, 26, 23, 24, L["thigh"], min_knee, last, "k")
        for kn, an in ((25, 27), (26, 28)):
            o[an] += o[kn] - old[kn]               # le tibia suit le genou déplacé
        ch = _separate(o, 27, 28, 25, 26, L["shin"], min_ankle, last, "a") or ch
        for an, feet in ((27, (29, 31)), (28, (30, 32))):
            dlt = o[an] - old[an]
            for f in feet:
                o[f] += dlt
        n += int(ch or np.any(o[25] != old[25]) or np.any(o[26] != old[26]))
    return out, n


ARM_MIN_ELBOW, ARM_MIN_WRIST = 0.12, 0.10     # distance minimale à l'axe du tronc (bassin -> centre des épaules), en m


def _axis_point(p, a, b):
    ab = b - a
    u = float(np.clip((p - a) @ ab / max(float(ab @ ab), 1e-9), 0.0, 1.0))
    return a + u * ab


def separate_arms(out, valid, L, min_elbow=None, min_wrist=None):
    """Empêche coudes et poignets de traverser le tronc (la profondeur estimée de la main peut les y amener) :
    chaque point est écarté de l'axe du tronc puis reprojeté sur la sphère centrée sur son parent (longueurs d'os
    conservées) ; l'avant-bras suit le coude et la main suit le poignet. Renvoie (out, nombre de trames modifiées)."""
    min_elbow = ARM_MIN_ELBOW if min_elbow is None else min_elbow
    min_wrist = ARM_MIN_WRIST if min_wrist is None else min_wrist
    n = 0
    for t in np.where(valid)[0]:
        o = out[t]
        if not np.all(np.isfinite(o[[11, 12, 13, 14, 15, 16, 23, 24]])):
            continue
        a, b = 0.5 * (o[23] + o[24]), 0.5 * (o[11] + o[12])
        ch = False
        for sh, el, wr, hand in ((11, 13, 15, (17, 19, 21)), (12, 14, 16, (18, 20, 22))):
            old_wr = o[wr].copy()
            for joint, parent, length, dmin in ((el, sh, L["upper_arm"], min_elbow), (wr, el, L["forearm"], min_wrist)):
                old_j = o[joint].copy()
                for _ in range(3):
                    c = _axis_point(o[joint], a, b)
                    v = o[joint] - c
                    d = float(np.linalg.norm(v))
                    if d >= dmin - 1e-3:
                        break
                    if d < 0.01:                                  # sur l'axe : on écarte du côté de l'épaule
                        v = o[sh] - c
                        d = float(np.linalg.norm(v))
                        if d < 1e-6:
                            break
                    u = v / d
                    o[joint] = o[parent] + length * _unit(c + u * dmin - o[parent])
                if np.any(o[joint] != old_j):
                    ch = True
                if joint == el:
                    o[wr] += o[el] - old_j                        # l'avant-bras suit le coude déplacé
            dlt = o[wr] - old_wr
            for h in hand:
                o[h] += dlt
        n += int(ch)
    return out, n


TRUNK_BIAS_MIN_FRAMES, TRUNK_BIAS_MAX_DEG, TRUNK_BIAS_SIGMA = 15, 30.0, 3.0
UPPER_JOINTS = list(range(23))                 # tête, bras, mains (le bassin et les jambes ne bougent pas)


def _vertical_basis(up):
    """(u, f) : verticale (haut) et axe horizontal « profondeur » (u x X_caméra ; = +Z caméra pour une caméra de niveau)."""
    u = _unit(np.asarray(up, np.float64))
    x = np.array([1.0, 0.0, 0.0])
    x = _unit(x - (x @ u) * u)
    return u, _unit(np.cross(u, x))


def _lean_toward_camera(v, u, f):
    """Inclinaison (deg) de vecteurs (T,3) dans le plan (u, f) : + = le haut penche vers la caméra."""
    return np.degrees(np.arctan2(-(v @ f), v @ u))


def correct_trunk_bias(Jp, measured, valid, up, sigma=None):
    """Corrige le BIAIS D'INCLINAISON du tronc dû à l'estimation de la profondeur des hanches.
    Quand la profondeur des hanches est seulement estimée (vêtement sombre, soleil), le tronc penche en moyenne
    de plusieurs degrés de trop ; quand elle est MESURÉE, le tronc est correct. Le clip lui-même fournit la référence :
    biais = inclinaison médiane des trames « hanches estimées » - celle des trames « hanches mesurées ». On le retire,
    par rotation du haut du corps autour du bassin, avec un poids qui dépend du nombre de hanches mesurées par trame
    (1, 0,5 ou 0) et qui est lissé dans le temps : pas de saut quand les hanches redeviennent mesurées. Sans référence (moins de 15 trames de chaque sorte), rien n'est modifié.
    Renvoie (Jp corrigé, dict de rapport)."""
    sigma = TRUNK_BIAS_SIGMA if sigma is None else sigma
    if measured is None:
        return Jp, {"status": "champ 'measured' absent"}
    u, f = _vertical_basis(up)
    S, H = 0.5 * (Jp[:, 11] + Jp[:, 12]), 0.5 * (Jp[:, 23] + Jp[:, 24])
    ok = valid & np.all(np.isfinite(S), axis=1) & np.all(np.isfinite(H), axis=1)
    lean = np.full(len(Jp), np.nan)
    lean[ok] = _lean_toward_camera((S - H)[ok], u, f)
    shm = measured[:, 11] & measured[:, 12]
    hip_m = ok & shm & measured[:, 23] & measured[:, 24]
    hip_e = ok & shm & ~(measured[:, 23] | measured[:, 24])
    rep = {"frames_hips_measured": int(hip_m.sum()), "frames_hips_estimated": int(hip_e.sum())}
    if hip_m.sum() < TRUNK_BIAS_MIN_FRAMES or hip_e.sum() < TRUNK_BIAS_MIN_FRAMES:
        rep["status"] = "pas de référence (hanches mesurées ou estimées sur moins de %d trames)" % TRUNK_BIAS_MIN_FRAMES
        return Jp, rep
    est, mea = float(np.median(lean[hip_e])), float(np.median(lean[hip_m]))
    delta = float(np.clip(est - mea, -TRUNK_BIAS_MAX_DEG, TRUNK_BIAS_MAX_DEG))
    # poids de la correction : 1 si aucune hanche n'est mesurée, 0,5 si une seule, 0 si les deux ; lissé dans le temps
    # (un poids qui bascule d'une trame à l'autre ferait sauter le tronc)
    w = 1.0 - 0.5 * (measured[:, 23].astype(float) + measured[:, 24].astype(float))
    k = np.arange(-int(3 * sigma), int(3 * sigma) + 1)
    g = np.exp(-0.5 * (k / sigma) ** 2)
    g /= g.sum()
    w = np.convolve(np.pad(np.where(ok, w, 0.0), len(k) // 2, mode="edge"), g, mode="valid")
    w = np.where(ok, np.clip(w, 0.0, 1.0), 0.0)
    th = np.radians(delta * w)
    out = Jp.copy()
    idx = UPPER_JOINTS
    p = Jp[:, idx] - H[:, None, :]
    a, b = p @ u, p @ f
    c, s_ = np.cos(th)[:, None], np.sin(th)[:, None]
    a2, b2 = a * c - b * s_, a * s_ + b * c
    new = H[:, None, :] + p + (a2 - a)[..., None] * u + (b2 - b)[..., None] * f
    out[:, idx] = np.where(ok[:, None, None], new, Jp[:, idx])
    rep.update(status="corrigé", bias_deg=round(delta, 1), lean_hips_estimated=round(est, 1), lean_hips_measured=round(mea, 1),
               frames_corrected=int((w > 0.5).sum()))
    return out, rep


def project_bones(J, valid, L, reliable=None, Wd=None, floor=None):
    """Squelette à longueurs constantes, de la racine vers les extrémités. Pour une articulation dont la
    profondeur est fiable (`reliable`), on garde la direction mesurée en 3D ; sinon on la place sur son rayon de
    visée à la distance imposée par la longueur de l'os (la profondeur estimée ne sert qu'à choisir entre les
    deux intersections possibles)."""
    rel = np.ones(33, bool) if reliable is None else reliable
    out = np.full_like(J, np.nan)

    last = None                                      # dernière trame reconstruite (continuité des deux solutions)

    def child(o, j, parent, c, length, guard=0.0):
        if not rel[c]:
            pp = None if last is None or not np.all(np.isfinite(out[last, c])) else out[last, c]
            p = place_on_ray(o[parent], _unit(j[c]), length, float(np.linalg.norm(j[c])), guard, pp)
            if p is not None:
                return p
        return o[parent] + length * _unit(j[c] - o[parent])

    for t in np.where(valid)[0]:
        j = J[t]
        hc, sc_m = 0.5 * (j[23] + j[24]), 0.5 * (j[11] + j[12])
        up = _unit(sc_m - hc)
        lr = _unit((j[11] - j[12]) + (j[23] - j[24]))
        lr = _unit(lr - (lr @ up) * up)
        lr_s = lr_h = lr
        if Wd is not None:      # orientation gauche/droite du torse d'après le modèle 3D de MediaPipe (robuste à l'occultation)
            ws, wh = Wd[t, 11] - Wd[t, 12], Wd[t, 23] - Wd[t, 24]
            ws = ws - (ws @ up) * up
            wh = wh - (wh @ up) * up
            if np.linalg.norm(ws) > 0.05:
                lr_s = _unit(ws)
            if np.linalg.norm(wh) > 0.03:
                lr_h = _unit(wh)
        o = np.zeros((33, 3), np.float64)
        sc = hc + up * L["torso"]
        o[23], o[24] = hc + lr_h * L["hip_width"] / 2, hc - lr_h * L["hip_width"] / 2
        o[11], o[12] = sc + lr_s * L["shoulder_width"] / 2, sc - lr_s * L["shoulder_width"] / 2
        for sh, el, wr, hand in ((11, 13, 15, (17, 19, 21)), (12, 14, 16, (18, 20, 22))):
            o[el] = child(o, j, sh, el, L["upper_arm"], guard=0.35)
            o[wr] = child(o, j, el, wr, L["forearm"], guard=0.35)
            for h in hand:
                o[h] = o[wr] + (j[h] - j[wr])
        for hp, kn, an, foot in ((23, 25, 27, (29, 31)), (24, 26, 28, (30, 32))):
            o[kn] = child(o, j, hp, kn, L["thigh"])
            o[an] = child(o, j, kn, an, L["shin"])
            for f in foot:
                o[f] = o[an] + (j[f] - j[an])
        head_m = 0.5 * (j[7] + j[8])
        head = sc + L["neck"] * _unit(head_m - sc)
        for f in range(0, 11):
            o[f] = head + (j[f] - head_m)
        out[t] = o
        last = t if (last is None or t - last <= 3) else None   # trou > 3 trames : on repart de l'a priori
    return refine_legs(J, out, valid, L, rel, floor)


def _fill_short_gaps(valid, max_gap):
    out = valid.copy()
    idx = np.where(valid)[0]
    for a, b in zip(idx[:-1], idx[1:]):
        if 1 < b - a <= max_gap + 1:
            out[a:b] = True
    return out


# --------------------------------------------------------------------------- plausibilité anatomique
def implausible_frames(J, L, tol=0.45, min_bad=4):
    """Trames dont au moins `min_bad` longueurs d'os (épaules, bassin, torse, bras, avant-bras) s'écartent de plus
    de `tol` (45 %) de la calibration : squelette déformé (corps coupé, mauvaise détection) -> à écarter.
    Les os de jambe sont exclus : leur longueur brute dépend d'une profondeur estimée, donc peu significative."""
    n = lambda a, b: np.linalg.norm(J[:, a] - J[:, b], axis=1)
    hc, sc = 0.5 * (J[:, 23] + J[:, 24]), 0.5 * (J[:, 11] + J[:, 12])
    lens = [(n(11, 12), L["shoulder_width"]), (n(23, 24), L["hip_width"]), (np.linalg.norm(sc - hc, axis=1), L["torso"]),
            (n(11, 13), L["upper_arm"]), (n(12, 14), L["upper_arm"]), (n(13, 15), L["forearm"]), (n(14, 16), L["forearm"])]
    bad = sum((np.abs(v / ref - 1) > tol).astype(int) for v, ref in lens)
    return bad >= min_bad


def _run_person(J, C, inside, valid, fps, cutoff_scale, use_tpose, max_gap_s, L_fixed=None, reliable=None,
                tpose_min_s=0.6, Wd_raw=None, floor=None):
    W = np.clip(C, 0, 1) * inside * valid[:, None]
    Jf, flips, swaps = fix_lr_flips(J, valid)
    outl = hampel_outliers(Jf, valid)
    W = np.where(outl, 0.0, W)
    Js = smooth_joints(_interp_invalid(Jf, valid), W, fps, cutoff_scale, reliable)
    Wd, signs, corr = None, None, None
    if Wd_raw is not None:
        Wf = apply_swaps(_interp_invalid(Wd_raw, valid), swaps)
        signs, corr = world_axis_signs(Js, Wf, valid, reliable if reliable is not None else np.ones(33, bool))
        Wd = smooth_world(Wf * signs[None, None, :], W, fps, cutoff_scale)
    segs = find_tpose(Js, valid, fps, min_len_s=tpose_min_s) if use_tpose else []
    if L_fixed is None:
        L, method, n_cal = calibrate(Js, W, valid, segs, Wd, floor)
    else:
        L, method, n_cal = L_fixed
    valid_out = _fill_short_gaps(valid, int(max_gap_s * fps))
    Jp = project_bones(Js, valid_out, L, reliable, Wd, floor)
    Jp, n_sep = separate_legs(Jp, valid_out, L)
    Jp, n_arm = separate_arms(Jp, valid_out, L)
    if n_arm:
        print(f"  [bras] écartement du tronc appliqué sur {n_arm} trames (coude/poignet dans le tronc)")
    if n_sep:
        print(f"  [jambes] écartement minimal appliqué sur {n_sep} trames (jambes trop proches / interpénétration)")
    return dict(W=W, Jf=Jf, flips=flips, n_outliers=int(outl.sum()), Js=Js, segs=segs, L=L, method=method,
                n_cal=n_cal, valid_out=valid_out, Jp=Jp, axis_signs=signs, axis_corr=corr)


# --------------------------------------------------------------------------- orchestration
def clean_sequence(seq: SkeletonSequence, cutoff_scale: float = 1.0, min_key: int = 9, min_conf: float = 0.25,
                   min_inside: int = 12,
                   use_tpose: bool = True, max_gap_s: float = 0.25, plausibility: bool = True,
                   t_start: float | None = None, t_end: float | None = None, between_tposes: bool = False,
                   tpose_min_s: float = 0.6, z_min: float | None = None):
    """Renvoie (SkeletonSequence nettoyée, rapport dict). z_min : trames écartées si les hanches sont plus près (m)."""
    fps = seq.fps
    out = copy.deepcopy(seq)
    intr, size = tuple(seq.intrinsics), tuple(seq.image_size)
    report = {"persons": []}
    for p in range(seq.n_persons):
        J = seq.joints[:, p].astype(np.float64)
        C = seq.confidence[:, p].astype(np.float64)
        pres = seq.present[:, p].copy()
        J = np.where(np.isfinite(J), J, 0.0)
        inside = joints_in_frame(J, intr, size, margin=-10.0)
        # Deux critères distincts : (1) GÉOMÉTRIE - au moins `min_inside` articulations clés sur 13 à l'intérieur de
        # l'image (sinon le corps est coupé par le bord : entrée/sortie du champ) ; (2) VISIBILITÉ - au moins `min_key`
        # articulations clés crédibles. Un coude ou un genou caché derrière le corps a une confiance basse sans que le
        # corps soit coupé : il ne doit pas faire écarter la trame (d'où un seuil de visibilité plus bas).
        valid = pres & (inside[:, KEY].sum(1) >= min_inside) & ((C >= min_conf)[:, KEY].sum(1) >= min_key)
        zh = 0.5 * (J[:, 23, 2] + J[:, 24, 2])           # distance des hanches : trop près = corps sorti du champ (aberrant)
        too_close = (pres & (zh < z_min)) if z_min else np.zeros(len(valid), bool)
        valid = valid & ~too_close
        keep = np.ones(len(valid), bool)                 # intervalle à conserver : appliqué APRÈS le lissage
        if t_start is not None:                          # (pas d'effet de bord aux limites de l'intervalle)
            keep &= seq.t >= t_start
        if t_end is not None:
            keep &= seq.t <= t_end
        rp = {"id": int(seq.person_ids[p]), "frames_present": int(pres.sum()),
              "frames_low_confidence": int((pres & ~valid).sum()), "frames_implausible": 0,
              "frames_too_close": int(too_close.sum())}
        if valid.sum() < 10:
            out.present[:, p] = False
            out.joints[:, p] = np.nan
            rp["error"] = "trop peu de trames avec un corps entier dans l'image"
            report["persons"].append(rp)
            continue
        # Profondeur fiable = mesurée par le capteur sur la majorité des trames utilisables. Sinon (vêtement noir,
        # soleil...) elle n'est qu'estimée et on la remplace par rayon de visée + longueur d'os.
        if seq.measured is not None and seq.measured.any():
            frac = seq.measured[:, p][valid].mean(0)
            reliable = frac >= 0.5
            rel_src = "mesure du capteur"
        else:
            frac = (C[valid] >= 0.5).mean(0)
            reliable = frac >= 0.5
            rel_src = "confiance (champ 'measured' absent : ré-extraire pour plus de précision)"
        rp["depth_reliable_joints"] = [int(i) for i in np.where(reliable)[0]]
        rp["mediapipe_orientation"] = seq.mp_world is not None
        rp["depth_reliability_source"] = rel_src
        Wd_raw = (np.where(np.isfinite(seq.mp_world[:, p]), seq.mp_world[:, p], 0.0).astype(np.float64)
                  if seq.mp_world is not None else None)
        floor = None                                        # sol connu ET chevilles non mesurées : calage sur le sol
        if seq.has_floor() and not (reliable[27] or reliable[28]):
            up_v = seq.up_vector if np.all(np.isfinite(seq.up_vector)) else seq.floor_plane[:3]
            floor = (np.asarray(up_v, np.float64) / np.linalg.norm(up_v), float(seq.floor_plane[3]))
        r = _run_person(J, C, inside, valid, fps, cutoff_scale, use_tpose, max_gap_s, reliable=reliable,
                        tpose_min_s=tpose_min_s, Wd_raw=Wd_raw, floor=floor)
        if plausibility:                      # 2e passe : écarter les squelettes déformés, mêmes longueurs d'os
            bad = implausible_frames(r["Jf"], r["L"]) & valid
            if bad.any() and (valid & ~bad).sum() >= 10:
                rp["frames_implausible"] = int(bad.sum())
                valid = valid & ~bad
                r = _run_person(J, C, inside, valid, fps, cutoff_scale, use_tpose, max_gap_s,
                                L_fixed=(r["L"], r["method"], r["n_cal"]), reliable=reliable, tpose_min_s=tpose_min_s,
                                Wd_raw=Wd_raw)
        Js, Jp, valid_out, L = r["Js"], r["Jp"], r["valid_out"], r["L"]
        if between_tposes:                    # ne garder que l'intervalle entre la 1re et la dernière T-pose
            if len(r["segs"]) >= 2:
                a0, b1 = r["segs"][0][0], r["segs"][-1][1]
                inrange = np.zeros(len(valid), bool)
                inrange[a0:b1 + 1] = True
                keep &= inrange
                rp["crop_between_tposes_s"] = (round(float(seq.t[a0]), 2), round(float(seq.t[b1]), 2))
            else:
                rp["crop_between_tposes_s"] = None
        valid_out = valid_out & keep
        Jp = np.where(valid_out[:, None, None], Jp, np.nan)
        up_v = seq.up_vector if np.all(np.isfinite(seq.up_vector)) else np.array([0.0, -1.0, 0.0])
        Jp, tb = correct_trunk_bias(Jp, seq.measured[:, p] if seq.measured is not None else None, valid_out, up_v)
        rp["trunk_bias"] = tb
        if tb.get("status") == "corrigé":
            print(f"  [tronc] biais d'inclinaison dû à l'estimation des hanches : {tb['bias_deg']:+.1f}° "
                  f"(tronc {tb['lean_hips_estimated']:+.1f}° hanches estimées / {tb['lean_hips_measured']:+.1f}° hanches mesurées, "
                  f"référence {tb['frames_hips_measured']} trames) -> retiré sur {tb['frames_corrected']} trames")
        elif tb.get("frames_hips_estimated", 0) >= TRUNK_BIAS_MIN_FRAMES:
            print(f"  [tronc] hanches estimées sur {tb['frames_hips_estimated']} trames, {tb['status']} : tronc non corrigé "
                  f"(voir diagnose_lean.py et --pitch)")
        rp["frames_partial"] = rp["frames_low_confidence"] + rp["frames_implausible"]
        if r.get("axis_signs") is not None:
            rp["mediapipe_axis_signs"] = [int(x) for x in r["axis_signs"]]
            rp["mediapipe_axis_correlation"] = [round(float(x), 2) for x in r["axis_corr"]]
        rp.update(lr_flips_fixed=r["flips"], outlier_joint_frames=r["n_outliers"], calibration=r["method"],
                  calibration_frames=r["n_cal"],
                  tpose_segments=[(round(float(seq.t[a]), 2), round(float(seq.t[b]), 2)) for a, b in r["segs"]],
                  bone_lengths_cm={k: round(100 * v, 1) for k, v in L.items()})
        d = np.linalg.norm(Jp[valid_out] - Js[valid_out], axis=2) if valid_out.any() else np.zeros((1, 1))
        rp["constraint_correction_cm"] = {"mean": round(100 * float(np.nanmean(d)), 2),
                                          "p95": round(100 * float(np.nanpercentile(d, 95)), 2)}
        out.joints[:, p] = Jp.astype(np.float32)
        out.present[:, p] = valid_out
        conf_out = np.where((valid & keep)[:, None], np.clip(C, 0, 1), 0.0)
        conf_out[valid_out & ~valid] = 0.1                       # trames comblées par interpolation : confiance faible
        out.confidence[:, p] = conf_out.astype(np.float32)
        report["persons"].append(rp)
        report.setdefault("_internals", {})[p] = dict(raw=J, smoothed=Js, valid=valid, tpose=r["segs"], lengths=L)
    out.params = dict(out.params)
    out.params["clean"] = {k: v for k, v in report.items() if not k.startswith("_")}
    out.params["clean"]["cutoff_scale"] = cutoff_scale
    return out, report
