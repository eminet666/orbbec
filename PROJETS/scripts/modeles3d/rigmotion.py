# -*- coding: utf-8 -*-
"""
rigmotion.py - Cœur NUMPY (sans Blender, sans OpenCV) : squelette .npz nettoyé -> rotations d'os d'un rig humanoïde.

Importé par npz_to_blend.py (dans Blender) et testable seul. Repère monde = celui de Blender : X droite de la caméra,
Y devant (côté scène), Z haut, sol à Z = 0. Le personnage au repos est en T-pose et regarde vers -Y (face à la caméra),
sa gauche est +X.

Méthode : chaque os a une orientation cible complète (axe de l'os + axe gauche/droite) :
  * bassin, colonne, cou, tête : axe de l'os + axe gauche/droite mesuré (hanches, épaules, oreilles) -> les DEMI-TOURS
    et tours complets sont rendus (la direction de l'os seule ne dit rien de la rotation autour de lui) ;
  * membres : rotation minimale depuis l'os parent (la torsion des bras n'est pas mesurable avec 33 points).
Les rotations sont converties en « matrix_basis » Blender à partir des matrices de repos de l'armature (matrix_local),
donc indépendamment de la convention de roulis des os.
"""
import json
import numpy as np

LEVEL_UP = np.array([0.0, -1.0, 0.0])
FRACS = (0.0, 0.12, 0.44, 0.76, 1.0)                    # points de découpe de la colonne (bassin -> centre des épaules)

# (nom, parent, point de tête, point de queue)
BONES = [("Hips", None, "pelvis", "sp1"), ("Spine", "Hips", "sp1", "sp2"), ("Spine1", "Spine", "sp2", "sp3"),
         ("Spine2", "Spine1", "sp3", "shC"), ("Neck", "Spine2", "shC", "neckTop"), ("Head", "Neck", "neckTop", "headTop")]
for _s, _S in (("Left", "L"), ("Right", "R")):
    BONES += [(f"{_s}Shoulder", "Spine2", "shC", _S + "sh"), (f"{_s}Arm", f"{_s}Shoulder", _S + "sh", _S + "el"),
              (f"{_s}ForeArm", f"{_s}Arm", _S + "el", _S + "wr"), (f"{_s}Hand", f"{_s}ForeArm", _S + "wr", _S + "hand"),
              (f"{_s}UpLeg", "Hips", _S + "hip", _S + "knee"), (f"{_s}Leg", f"{_s}UpLeg", _S + "knee", _S + "ank"),
              (f"{_s}Foot", f"{_s}Leg", _S + "ank", _S + "ball"), (f"{_s}ToeBase", f"{_s}Foot", _S + "ball", _S + "toe")]
NAMES = [b[0] for b in BONES]
PARENT = {b[0]: b[1] for b in BONES}
CHAIN = [n for n in NAMES]                              # ordre parent -> enfant (garanti par la table)


# ----------------------------------------------------------------------------- lecture et repère monde
def load_clean(path):
    d = np.load(path, allow_pickle=False)
    if int(d["format_version"]) != 2:
        raise ValueError("format .npz non pris en charge (v2 attendu)")
    up = d["up_vector"].astype(float)
    return dict(joints=d["joints"].astype(float), present=d["present"].astype(bool), conf=d["confidence"].astype(float),
                t=d["t"].astype(float), fps=float(d["fps"]), person_ids=d["person_ids"], plane=d["floor_plane"].astype(float),
                up=up if np.all(np.isfinite(up)) else LEVEL_UP.copy(), params=json.loads(str(d["params"])),
                source=str(d["source_bag"]))


def camera_to_world(J, up, height):
    """Repère caméra (X droite, Y bas, Z devant) -> monde (X droite, Y devant, Z haut, sol à 0)."""
    n = np.asarray(up, float) / np.linalg.norm(up)
    x = np.array([1.0, 0, 0]) - n[0] * n
    x /= np.linalg.norm(x)
    R = np.stack([x, np.cross(n, x), n])
    return (J - (-height * n)) @ R.T


def ffill(J, present):
    """Trames absentes ou non finies : on garde la dernière pose valide (la première valide en début de clip)."""
    J = J.copy()
    good = present & np.all(np.isfinite(J[:, [11, 12, 23, 24]]), axis=(1, 2))
    if not good.any():
        raise ValueError("aucune trame exploitable")
    idx = np.where(good, np.arange(len(J)), -1)
    idx = np.maximum.accumulate(idx)
    idx[idx < 0] = np.argmax(good)
    J = J[idx]
    return np.where(np.isfinite(J), J, np.nanmedian(J[good], axis=0, keepdims=True)), good


# ----------------------------------------------------------------------------- points dérivés
def _lerp(a, b, f):
    return a + (b - a) * f


def _unit(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-9)


HAND_LEN, FOOT_LEN = 0.08, 0.18        # m : longueurs nominales (la capture n'impose pas de longueur aux mains et aux pieds)


def _smooth01(x):
    x = np.clip(x, 0.0, 1.0)
    return x * x * (3 - 2 * x)


def _tsmooth(v, sigma=None):
    """Lissage gaussien le long du temps (axe 0) d'un tableau (T,...) ; inchangé si T < 5 (calculs de repos)."""
    v = np.asarray(v, float)
    sigma = HINGE_SIGMA if sigma is None else sigma
    if v.ndim < 2 or len(v) < 5 or sigma < 0.3:
        return v
    k = np.arange(-int(3 * sigma), int(3 * sigma) + 1)
    g = np.exp(-0.5 * (k / sigma) ** 2); g /= g.sum()
    pad = len(k) // 2
    X = np.pad(v, [(pad, pad)] + [(0, 0)] * (v.ndim - 1), mode="edge")
    return np.stack([np.convolve(X[:, c], g, mode="valid") for c in range(v.shape[1])], 1)


def _blend_dir(fallback, raw, lmin, lmax, c0, c1, ref=None):
    """Direction mesurée `raw` (T,3) fondue vers `fallback` (unitaire) quand elle est implausible : longueur hors
    [lmin, lmax] ou angle avec `ref` (défaut : fallback) hors de [c0..] ; poids continu (pas de saut)."""
    ln = np.linalg.norm(raw, axis=-1)
    u = raw / np.maximum(ln[..., None], 1e-9)
    c = np.sum(u * (fallback if ref is None else ref), -1)
    w = _smooth01((ln - 0.7 * lmin) / (0.3 * lmin + 1e-9)) * _smooth01((1.3 * lmax - ln) / (0.3 * lmax + 1e-9))
    w = w * _smooth01((c - c0) / max(c1 - c0, 1e-9))
    return _unit(fallback + w[..., None] * (u - fallback))


def skeleton_points(J):
    """J (T,33,3) monde -> dict nom -> (T,3) : tous les points des têtes/queues d'os."""
    P = {}
    pelvis, shC = 0.5 * (J[:, 23] + J[:, 24]), 0.5 * (J[:, 11] + J[:, 12])
    ear = 0.5 * (J[:, 7] + J[:, 8])
    P["pelvis"], P["shC"] = pelvis, shC
    for k, f in zip(("sp1", "sp2", "sp3"), FRACS[1:4]):
        P[k] = _lerp(pelvis, shC, f)
    P["neckTop"] = _lerp(shC, ear, 0.4)
    P["headTop"] = ear + 0.11 * _unit(ear - P["neckTop"])
    up = np.array([0.0, 0.0, 1.0])
    fwd = _unit(np.cross((J[:, 23] - J[:, 24]) * np.array([1.0, 1.0, 0.0]), up))       # avant du bassin, à l'horizontale
    for S, j in (("L", 0), ("R", 1)):
        P[S + "sh"], P[S + "el"], P[S + "wr"] = J[:, 11 + j], J[:, 13 + j], J[:, 15 + j]
        P[S + "hip"], P[S + "knee"], P[S + "ank"] = J[:, 23 + j], J[:, 25 + j], J[:, 27 + j]
        # main : les doigts MediaPipe sont très bruités (distance 3 à 35 cm, direction inversée). On garde leur direction
        # quand elle est plausible (longueur 4-14 cm, pas repliée vers le coude), sinon la main prolonge l'avant-bras.
        fore = _unit(J[:, 15 + j] - J[:, 13 + j])
        raw = 0.5 * (J[:, 17 + j] + J[:, 19 + j]) - J[:, 15 + j]
        P[S + "hand"] = J[:, 15 + j] + HAND_LEN * _blend_dir(fore, raw, 0.04, 0.14, -0.1, 0.5)
        # pied : même principe (longueur 10-28 cm, ni orienté vers le haut, ni retourné), sinon pied posé vers l'avant
        shin = _unit(J[:, 27 + j] - J[:, 25 + j])
        rawf = J[:, 31 + j] - J[:, 27 + j]
        ffall = _unit(0.94 * fwd - 0.34 * up)
        fdir = _blend_dir(ffall, rawf, 0.10, 0.28, -0.3, 0.1, ref=shin)
        P[S + "ball"] = J[:, 27 + j] + FOOT_LEN * fdir
        P[S + "toe"] = P[S + "ball"] + 0.05 * fdir
    P["_sideH"] = J[:, 23] - J[:, 24]                   # gauche - droite
    P["_sideS"] = J[:, 11] - J[:, 12]
    P["_sideHead"] = J[:, 7] - J[:, 8]
    return P


def measure_lengths(P, good):
    med = lambda a, b: float(np.median(np.linalg.norm(P[a][good] - P[b][good], axis=1)))
    avg = lambda f: 0.5 * (f("L") + f("R"))
    return dict(hipW=med("Lhip", "Rhip"), shW=med("Lsh", "Rsh"), torso=med("pelvis", "shC"), neck=med("shC", "neckTop"),
                head=med("neckTop", "headTop"), upper_arm=avg(lambda S: med(S + "sh", S + "el")),
                forearm=avg(lambda S: med(S + "el", S + "wr")), hand=avg(lambda S: med(S + "wr", S + "hand")),
                thigh=avg(lambda S: med(S + "hip", S + "knee")), shin=avg(lambda S: med(S + "knee", S + "ank")),
                foot=avg(lambda S: med(S + "ank", S + "ball")), toe=avg(lambda S: med(S + "ball", S + "toe")))


def rest_points(L, ankle_h=0.08):
    """T-pose au repos (1,3 par point), face à -Y, gauche = +X, construite avec les longueurs mesurées."""
    X, Y, Z = np.array([1.0, 0, 0]), np.array([0, 1.0, 0]), np.array([0, 0, 1.0])
    P = {}
    pelvis = (L["thigh"] + L["shin"] + ankle_h) * Z
    shC = pelvis + L["torso"] * Z
    P["pelvis"], P["shC"] = pelvis, shC
    for k, f in zip(("sp1", "sp2", "sp3"), FRACS[1:4]):
        P[k] = _lerp(pelvis, shC, f)
    P["neckTop"] = shC + L["neck"] * Z
    P["headTop"] = P["neckTop"] + L["head"] * Z
    for S, s in (("L", 1.0), ("R", -1.0)):
        sh = shC + s * L["shW"] / 2 * X
        P[S + "sh"], P[S + "el"] = sh, sh + s * L["upper_arm"] * X
        P[S + "wr"] = P[S + "el"] + s * L["forearm"] * X
        P[S + "hand"] = P[S + "wr"] + s * L["hand"] * X
        hip = pelvis + s * L["hipW"] / 2 * X
        P[S + "hip"], P[S + "knee"] = hip, hip - L["thigh"] * Z
        P[S + "ank"] = P[S + "knee"] - L["shin"] * Z
        dz = min(ankle_h, 0.9 * L["foot"])
        P[S + "ball"] = P[S + "ank"] - dz * Z - np.sqrt(max(L["foot"] ** 2 - dz ** 2, 1e-6)) * Y
        P[S + "toe"] = P[S + "ball"] - L["toe"] * Y
    P["_sideH"] = P["_sideS"] = P["_sideHead"] = 2 * X
    return {k: v[None] for k, v in P.items()}


# ----------------------------------------------------------------------------- orientations
def rmin(a, b):
    """Rotation minimale (..,3,3) qui envoie le vecteur unitaire a sur b. Continue pour tout angle < 180° ;
    seul le cas exactement opposé (1 + cos < 1e-8) utilise une rotation d'un demi-tour autour d'un axe perpendiculaire."""
    a, b = np.broadcast_arrays(np.asarray(a, float), np.asarray(b, float))
    v, c = np.cross(a, b), np.sum(a * b, -1)
    vx = np.zeros(v.shape[:-1] + (3, 3))
    vx[..., 0, 1], vx[..., 0, 2], vx[..., 1, 0] = -v[..., 2], v[..., 1], v[..., 2]
    vx[..., 1, 2], vx[..., 2, 0], vx[..., 2, 1] = -v[..., 0], -v[..., 1], v[..., 0]
    R = np.eye(3) + vx + (vx @ vx) / np.maximum(1.0 + c, 1e-8)[..., None, None]
    flip = c < -1 + 1e-8
    if np.any(flip):
        ref = np.where((np.abs(a[..., 0]) < 0.9)[..., None], np.array([1.0, 0, 0]), np.array([0, 1.0, 0]))
        p = _unit(np.cross(a, ref))
        R = np.where(flip[..., None, None], 2 * p[..., :, None] * p[..., None, :] - np.eye(3), R)
    return R


def frame(y, side):
    """Repère (colonnes x, y, z) : y = axe de l'os, x = axe gauche/droite rendu perpendiculaire à y."""
    x = _unit(side - np.sum(side * y, -1, keepdims=True) * y)
    return np.stack([x, y, np.cross(x, y)], axis=-1)


USE_ELBOW_HINGE, HINGE_MIN_DEG, HINGE_RAMP_DEG, HINGE_SIGMA = True, 30.0, 40.0, 2.0   # roulis du bras imposé par le plan de flexion du coude
FLEX_ARM, FLEX_LEG = -0.82, -0.90      # cos(angle max entre os parent et enfant) : coude ~145°, genou ~155° de flexion


def _limit_flexion(yp, yc, cmin):
    """Si l'enfant se replie sur le parent au-delà de la limite anatomique (donnée bruitée), on le ramène à la limite."""
    c = np.sum(yp * yc, -1)
    perp = _unit(yc - c[..., None] * yp)
    lim = cmin * yp + np.sqrt(1 - cmin ** 2) * perp
    return np.where((c < cmin)[..., None], lim, yc)


def bone_frames(P, ends=None, override=None):
    """Repères de tous les os. ends : {os: (tête, queue)} à la place de la table BONES (modèle externe) ;
    override : {os: repère} imposé (ex. colonne et tête d'un modèle : on garde sa posture naturelle)."""
    ends = ends or {n: (P[h], P[t]) for n, _, h, t in BONES}
    y = {n: _unit(t - h) for n, (h, t) in ends.items()}
    for n, par, c in (("LeftForeArm", "LeftArm", FLEX_ARM), ("RightForeArm", "RightArm", FLEX_ARM),
                      ("LeftLeg", "LeftUpLeg", FLEX_LEG), ("RightLeg", "RightUpLeg", FLEX_LEG)):
        y[n] = _limit_flexion(y[par], y[n], c)
    sH, sS, sD = _unit(P["_sideH"]), _unit(P["_sideS"]), _unit(P["_sideHead"])
    ear = np.linalg.norm(P["_sideHead"], axis=-1, keepdims=True)                    # écart des oreilles : ~0 de profil (axe sans valeur)
    w = _smooth01((ear - 0.03) / 0.05)
    sD = _unit(sS + w * (sD - sS))                                                 # axe de la tête : fondu vers celui des épaules
    sD = np.where((np.sum(sD * sS, -1) < 0)[..., None], -sD, sD)       # tête au plus à 90° des épaules : supprime les inversions d'oreilles G/D
    F = {"Hips": frame(y["Hips"], sH), "Spine": frame(y["Spine"], sH),
         "Spine1": frame(y["Spine1"], _unit(sH + sS)), "Spine2": frame(y["Spine2"], sS),
         "Neck": frame(y["Neck"], _unit(sS + sD)), "Head": frame(y["Head"], sD)}
    if override:
        F.update(override)
    hinge = {}
    for n, par, _, _ in BONES:
        if n not in F:
            Fp = F[par] * np.array([1.0, -1.0, -1.0]) if n.endswith("UpLeg") else F[par]   # jambes : opposées au bassin -> on retourne le repère parent (sinon la torsion est instable)
            F[n] = rmin(Fp[..., :, 1], y[n]) @ Fp
            if USE_ELBOW_HINGE and n in ("LeftArm", "RightArm"):
                # Coude = charnière : l'axe x du bras ET de l'avant-bras est la normale du plan épaule-coude-poignet.
                # Le roulis du bras suit donc le plan de flexion mesuré (au lieu d'une rotation minimale depuis le tronc,
                # qui tord le coude quand le bras tourne). Bras presque tendu : plan indéfini -> repère minimal.
                fore = n.replace("Arm", "ForeArm")
                cr = _tsmooth(np.cross(y[n], y[fore]))               # normale pondérée par sin(flexion), lissée dans le temps
                sinb = np.linalg.norm(cr, axis=-1, keepdims=True)
                ang = np.degrees(np.arctan2(sinb, _tsmooth(np.sum(y[n] * y[fore], -1, keepdims=True))))
                w = _smooth01((ang - HINGE_MIN_DEG) / HINGE_RAMP_DEG)
                hinge[n] = _unit(F[n][..., :, 0] + w * (cr / np.maximum(sinb, 1e-9) - F[n][..., :, 0]))
                F[n] = frame(y[n], hinge[n])
            elif USE_ELBOW_HINGE and n in ("LeftForeArm", "RightForeArm"):
                F[n] = frame(y[n], hinge[n.replace("ForeArm", "Arm")])
    return F


def rest_rot_default(rest_heads, rest_tails):
    """Émule les matrices de repos de Blender (roulis 0) : sert aux tests hors Blender. Dans Blender, utiliser matrix_local."""
    y = _unit(rest_tails - rest_heads)
    return rmin(np.broadcast_to(np.array([0, 1.0, 0]), y.shape), y)


def smooth_quats(q, fps, sigma_s=0.05):
    """Lissage gaussien (zéro retard) de quaternions (T,4) à signe continu, renormalisés."""
    T = len(q)
    sig = sigma_s * fps
    if T < 5 or sig < 0.3:
        return q
    k = np.arange(-int(3 * sig), int(3 * sig) + 1)
    g = np.exp(-0.5 * (k / sig) ** 2); g /= g.sum()
    pad = len(k) // 2
    X = np.pad(q, ((pad, pad), (0, 0)), mode="edge")
    out = np.stack([np.convolve(X[:, c], g, mode="valid") for c in range(4)], 1)
    return out / np.linalg.norm(out, axis=1, keepdims=True)


def mat_to_quat(R):
    """(...,3,3) -> (...,4) quaternions (w,x,y,z), signe continu dans le temps (axe 0)."""
    m = R
    t = m[..., 0, 0] + m[..., 1, 1] + m[..., 2, 2]
    q = np.zeros(m.shape[:-2] + (4,))
    c0 = t > 0
    s = np.sqrt(np.maximum(1 + t, 1e-12)) * 2
    q0 = np.stack([0.25 * s, (m[..., 2, 1] - m[..., 1, 2]) / s, (m[..., 0, 2] - m[..., 2, 0]) / s, (m[..., 1, 0] - m[..., 0, 1]) / s], -1)
    qs = [q0]
    for i, (a, b) in enumerate(((0, 0), (1, 1), (2, 2))):
        j, k = (i + 1) % 3, (i + 2) % 3
        s = np.sqrt(np.maximum(1 + m[..., i, i] - m[..., j, j] - m[..., k, k], 1e-12)) * 2
        v = np.zeros(m.shape[:-2] + (4,))
        v[..., 0] = (m[..., k, j] - m[..., j, k]) / s
        v[..., 1 + i], v[..., 1 + j], v[..., 1 + k] = 0.25 * s, (m[..., j, i] + m[..., i, j]) / s, (m[..., k, i] + m[..., i, k]) / s
        qs.append(v)
    diag = np.stack([m[..., 0, 0], m[..., 1, 1], m[..., 2, 2]], -1)
    pick = np.where(c0, 0, 1 + np.argmax(diag, -1))
    q = np.take_along_axis(np.stack(qs, -2), pick[..., None, None], -2)[..., 0, :]
    q /= np.linalg.norm(q, axis=-1, keepdims=True)
    if q.ndim >= 2 and q.shape[0] > 1:                  # continuité du signe
        for i in range(1, q.shape[0]):
            flip = np.sum(q[i] * q[i - 1], -1) < 0
            q[i] = np.where(flip[..., None], -q[i], q[i])
    return q


def eff_parent(n, have):
    """Parent le plus proche présent dans `have` (ex. Spine2 -> Spine si le modèle n'a pas de Spine1)."""
    p = PARENT[n]
    while p is not None and p not in have:
        p = PARENT[p]
    return p


# ----------------------------------------------------------------------------- pose
def compute_pose(J, rest_rot=None, ankle_h=0.08):
    """
    J : (T,33,3) monde, déjà complété (ffill). rest_rot : dict os -> matrice de repos 3x3 (matrix_local de Blender),
    sinon émulation. Renvoie dict : rest (points), quats {os: (T,4)}, loc (T,3) location de la racine (espace de l'os),
    targets {os: (têtes (T,3), queues (T,3))}, lengths.
    """
    good = np.ones(len(J), bool)
    P = skeleton_points(J)
    L = measure_lengths(P, good)
    R0 = rest_points(L, ankle_h)
    F0 = bone_frames(R0)
    F = bone_frames(P)
    rh = {n: R0[h][0] for n, _, h, _ in BONES}
    rt = {n: R0[t][0] for n, _, _, t in BONES}
    if rest_rot is None:
        rest_rot = {n: rest_rot_default(rh[n], rt[n]) for n in NAMES}
    D = {n: F[n] @ F0[n][0].T for n in NAMES}            # rotation monde du repère de repos au repère cible
    quats = {}
    for n in NAMES:
        Rb = rest_rot[n]
        rel = D[n] if PARENT[n] is None else np.swapaxes(D[PARENT[n]], -1, -2) @ D[n]
        quats[n] = mat_to_quat(Rb.T @ rel @ Rb)
    root = NAMES[0]
    loc = (P["pelvis"] - rh[root]) @ rest_rot[root]      # = Rrest^T (cible - repos), en lignes
    return dict(rest=R0, rest_heads=rh, rest_tails=rt, rest_rot=rest_rot, quats=quats, loc=loc, lengths=L,
                targets={n: (P[h], P[t]) for n, _, h, t in BONES})


def quat_to_mat(q):
    w, x, y, z = q[..., 0], q[..., 1], q[..., 2], q[..., 3]
    return np.stack([np.stack([1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)], -1),
                     np.stack([2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)], -1),
                     np.stack([2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)], -1)], -2)


def forward_kinematics(pose):
    """Rejoue la pose comme Blender (matrix_basis -> positions des têtes/queues) : sert au contrôle d'erreur.
    Les os absents de pose['rest_rot'] (modèle sans Spine1, par ex.) sont ignorés."""
    rh, rt, Rr = pose["rest_heads"], pose["rest_tails"], pose["rest_rot"]
    have = set(Rr)
    Pr, head, tail = {}, {}, {}
    for n in NAMES:
        if n not in have:
            continue
        Q = quat_to_mat(pose["quats"][n])
        par = eff_parent(n, have)
        if par is None:
            Pr[n] = Rr[n] @ Q
            head[n] = rh[n] + pose["loc"] @ Rr[n].T
        else:
            Pr[n] = Pr[par] @ (Rr[par].T @ Rr[n]) @ Q
            head[n] = head[par] + np.einsum("tij,j->ti", Pr[par], Rr[par].T @ (rh[n] - rh[par]))
        tail[n] = head[n] + np.einsum("tij,j->ti", Pr[n], Rr[n].T @ (rt[n] - rh[n]))
    return head, tail


def pose_error(pose):
    """Écart (cm) entre positions rejouées et positions cibles, par os (RMS des têtes et queues)."""
    head, tail = forward_kinematics(pose)
    out = {}
    for n, (h, t) in pose["targets"].items():
        e = np.concatenate([np.linalg.norm(head[n] - h, axis=1), np.linalg.norm(tail[n] - t, axis=1)])
        out[n] = 100 * float(np.sqrt(np.mean(e ** 2)))
    return out


EXTREMITIES = (7, 8, 17, 18, 19, 20, 29, 30, 31, 32)     # oreilles, doigts, talons, orteils : points bruités, sans longueur d'os imposée


def smooth_extremities(J, fps, median=5, sigma_s=0.06):
    """Médiane glissante (retire les glitchs d'une trame) puis lissage gaussien des points d'extrémité (T,33,3)."""
    from numpy.lib.stride_tricks import sliding_window_view as swv
    J = J.copy()
    T = len(J)
    if T < median + 2:
        return J
    h = median // 2
    sig = max(sigma_s * fps, 0.5)
    k = np.arange(-int(3 * sig), int(3 * sig) + 1)
    g = np.exp(-0.5 * (k / sig) ** 2); g /= g.sum()
    for j in EXTREMITIES:
        X = np.pad(J[:, j], ((h, h), (0, 0)), mode="edge")
        X = np.median(swv(X, median, axis=0), axis=-1)
        Xp = np.pad(X, ((len(k) // 2, len(k) // 2), (0, 0)), mode="edge")
        J[:, j] = np.stack([np.convolve(Xp[:, c], g, mode="valid") for c in range(3)], 1)
    return J


UPPER = list(range(23))                       # tête, bras, mains
LEGS = [25, 26, 27, 28, 29, 30, 31, 32]       # genoux, chevilles, talons, orteils


def lean_deg(J, which):
    """Inclinaison avant-arrière (deg) autour de l'axe X du monde, par trame : + = haut du segment vers l'avant (-Y)."""
    pel = 0.5 * (J[:, 23] + J[:, 24])
    u = 0.5 * (J[:, 11] + J[:, 12]) - pel if which == "trunk" else pel - 0.5 * (J[:, 25] + J[:, 26])
    return np.degrees(np.arctan2(-u[:, 1], u[:, 2]))


def level_pose(J, good, trunk=None, legs=None):
    """Redresse la capture autour de l'axe X du monde, par rapport au bassin : haut du corps (tronc, tête, bras) et jambes
    séparément. Valeur = degrés d'inclinaison avant à retirer, ou 'auto' = médiane sur les trames fiables (la posture moyenne
    est supposée verticale). Le bassin garde sa trajectoire ; les pieds sont ensuite reposés sur le sol."""
    J = J.copy()
    pel = 0.5 * (J[:, 23] + J[:, 24])
    applied = {}
    for name, idx, val in (("trunk", UPPER, trunk), ("legs", LEGS, legs)):
        if val is None:
            continue
        th = float(np.median(lean_deg(J, name)[good])) if val == "auto" else float(val)
        beta = np.radians(-th)
        R = np.array([[1, 0, 0], [0, np.cos(beta), -np.sin(beta)], [0, np.sin(beta), np.cos(beta)]])
        J[:, idx] = pel[:, None, :] + (J[:, idx] - pel[:, None, :]) @ R.T
        applied[name] = th
    if applied:
        J[..., 2] -= np.percentile(J[good][:, [29, 30, 31, 32], 2].min(1), 5)
    return J, applied


def _level_arg(v):
    """None / False / '' -> None (pas de correction) ; 'auto' ; sinon nombre (degrés)."""
    if v is None or v is False or str(v).strip() == "":
        return None
    v = str(v).strip().lower().replace(",", ".")
    return "auto" if v == "auto" else float(v)


def prepare(path, person=0, height=None, pitch=None, leg_pitch=None):
    """Fichier nettoyé -> (J monde complété (T,33,3), t, fps, trames valides, dict d'infos).
    pitch / leg_pitch : redressement avant-arrière du haut du corps / des jambes (degrés ou 'auto') ; si None, variables
    d'environnement ORBBEC_PITCH / ORBBEC_LEG_PITCH (positionnées par l'interface) ; False = aucune correction."""
    import os
    s = load_clean(path)
    d = float(s["plane"][3]) if height is None else float(height)
    Jw = camera_to_world(s["joints"][:, person], s["up"], d)
    Jf, good = ffill(Jw, s["present"][:, person])
    Jf = smooth_extremities(Jf, s["fps"])
    pt = _level_arg(os.environ.get("ORBBEC_PITCH") if pitch is None else pitch)
    lg = _level_arg(os.environ.get("ORBBEC_LEG_PITCH") if leg_pitch is None else leg_pitch)
    if pt is not None or lg is not None:
        before = {k: float(np.median(lean_deg(Jf, k)[good])) for k in ("trunk", "legs")}
        Jf, applied = level_pose(Jf, good, pt, lg)
        for k, lab in (("trunk", "haut du corps"), ("legs", "jambes")):
            if k in applied:
                print(f"Redressement {lab} : inclinaison avant {before[k]:+.1f}° -> {float(np.median(lean_deg(Jf, k)[good])):+.1f}° (correction {applied[k]:+.1f}°)")
    foot_low = float(np.percentile(Jf[good][:, [27, 28, 29, 30, 31, 32], 2].min(1), 5))
    return Jf, s["t"], s["fps"], good, dict(camera_height=d, person_id=int(s["person_ids"][person]), feet_p5=foot_low, source=s["source"])


# ----------------------------------------------------------------------------- transfert sur un modèle existant
TRUNK = ("Hips", "Spine", "Spine1", "Spine2", "Neck", "Head")      # posture naturelle du modèle conservée + écart du danseur
LIMB_CHECK = [n for n in NAMES if n not in TRUNK]


def retarget(J, model_ends, rest_rot, W=None, fps=30.0, smooth=0.05):
    # model_ends / rest_rot ne contiennent que les os que le modèle possède ; les autres (ex. Spine1) sont ignorés
    """
    Transfère le mouvement de J (T,33,3 monde) sur un modèle dont on connaît, par os, (tête, queue) au repos
    (model_ends, MONDE, mètres, tableaux (3,)) et la rotation de repos (rest_rot, espace de l'armature).
    W = rotation 3x3 de l'objet armature (espace armature -> monde), identité si l'armature n'est pas tournée.
      * membres : la direction de chaque os du modèle devient exactement celle de l'os du danseur ;
      * tronc, cou, tête : posture de repos du modèle (légères courbures) + écart de la capture par rapport à un tronc droit.
    Renvoie dict : quats {os: (T,4)}, lengths (danseur), dirs {os: (T,3) directions cibles}.
    """
    W = np.eye(3) if W is None else np.asarray(W, float)
    P = skeleton_points(J)
    L = measure_lengths(P, np.ones(len(J), bool))
    F0my = bone_frames(rest_points(L))
    R0my = rest_points(L)
    ends = {}
    for n, _, h, t in BONES:                                       # os absents du modèle : repère de repos du danseur (sans effet)
        ends[n] = tuple(np.asarray(x, float)[None] for x in model_ends[n]) if n in model_ends else (R0my[h], R0my[t])
    dummy = {"_sideH": np.array([[2.0, 0, 0]]), "_sideS": np.array([[2.0, 0, 0]]), "_sideHead": np.array([[2.0, 0, 0]])}
    F0m = bone_frames(dummy, ends=ends, override={n: F0my[n] for n in TRUNK})
    F = bone_frames(P)
    D = {n: F[n] @ F0m[n][0].T for n in NAMES}                      # monde : repère de repos du modèle -> repère cible
    have = set(rest_rot)
    quats = {}
    for n in NAMES:
        if n not in have:
            continue
        Rb = rest_rot[n]
        par = eff_parent(n, have)
        rel = D[n] if par is None else np.swapaxes(D[par], -1, -2) @ D[n]
        quats[n] = smooth_quats(mat_to_quat(Rb.T @ (W.T @ rel @ W) @ Rb), fps, smooth)
    dirs = {n: F[n][..., :, 1] for n in NAMES}                      # directions cibles (après limitation de flexion)
    return dict(quats=quats, lengths=L, dirs=dirs)


def model_fk_dirs(res, model_ends_arm, rest_rot):
    """Rejoue les quaternions dans l'espace armature et renvoie les directions des os (T,3) (tête -> queue du modèle)."""
    rh = {n: np.asarray(h, float) for n, (h, t) in model_ends_arm.items()}
    rt = {n: np.asarray(t, float) for n, (h, t) in model_ends_arm.items()}
    pose = dict(rest_heads=rh, rest_tails=rt, rest_rot=rest_rot, quats=res["quats"],
                loc=np.zeros((len(next(iter(res["quats"].values()))), 3)))
    head, tail = forward_kinematics(pose)
    return {n: _unit(tail[n] - head[n]) for n in NAMES if n in head}
