# -*- coding: utf-8 -*-
"""
selftest.py - Tests automatiques d'orbbec_core, SANS caméra ni modèle (données synthétiques).
    python selftest.py                       # tests synthétiques
    python selftest.py chemin\vers\fichier.bag   # + test complet sur un vrai .bag (détecteur factice)
"""
# --- ajouté par reorganiser.py : la racine scripts\ (orbbec_core, sdk_loader...) doit être sur sys.path ---
import os as _os, sys as _sys
ROOT_DIR = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
if ROOT_DIR not in _sys.path:
    _sys.path.insert(0, ROOT_DIR)
_sys.path.insert(0, _os.path.join(ROOT_DIR, "modeles3d"))
# ---------------------------------------------------------------------------------------------
import os, sys, tempfile
# (chemin de la racine ajouté plus haut)
import numpy as np
from orbbec_core.floor import (estimate_floor_plane, estimate_ceiling_plane, plausible_floor, plausible_ceiling,
                               camera_to_world, level_plane)
from orbbec_core.lift3d import lift_person, OFFSET
from orbbec_core.tracks import build_fragments, consolidate
from orbbec_core.npzv2 import SkeletonSequence
from orbbec_core.clean import clean_sequence, PARTNER

OK = FAIL = 0
def check(name, cond, detail=""):
    global OK, FAIL
    OK += bool(cond); FAIL += (not cond)
    print(("[ OK ] " if cond else "[FAIL] ") + name + (f"  ({detail})" if detail else ""))

# ---- 1. sol : plan incliné + bruit + objets ----------------------------------------------------
rng = np.random.default_rng(1)
def synth_floor(h, pitch_deg):
    th = np.radians(pitch_deg)
    ex, ey, ez = np.array([1, 0, 0.]), np.array([0, -np.sin(th), -np.cos(th)]), np.array([0, np.cos(th), -np.sin(th)])
    X = rng.uniform(-2, 2, 30000); Yf = rng.uniform(1.0, 5.0, 30000)
    w = np.stack([X, Yf, np.zeros_like(X)], 1) + rng.normal(0, 0.004, (30000, 3)) * [0, 0, 1]   # monde (z=0)
    d = w - np.array([0, 0, h])
    cam = np.stack([d @ ex, d @ ey, d @ ez], 1)
    wall = np.stack([rng.uniform(-2, 2, 15000), rng.uniform(-1.5, 0.5, 15000), np.full(15000, 5.2)], 1)
    return np.concatenate([cam, wall])
for h, pitch in ((1.1, 0), (1.4, 12), (0.8, -6)):
    pts = synth_floor(h, pitch)
    pl, frac = estimate_floor_plane(pts)
    check(f"sol estimé (h={h} m, pitch={pitch}°)", pl is not None and abs(pl[3] - h) < 0.03 and plausible_floor(pl, frac),
          f"h={pl[3]:.3f}" if pl is not None else "aucun plan")
    if pl is not None:
        w = camera_to_world(pts[:30000][:2000], pl)
        check("  points du sol à Z≈0 en repère monde", abs(np.median(w[:, 2])) < 0.01, f"médiane Z={np.median(w[:,2]):.4f}")
lp = level_plane(1.4, 12); th = np.radians(12)
p_cam = np.array([0, -2 * np.sin(th) + 1.4 * np.cos(th), 2 * np.cos(th) + 1.4 * np.sin(th)])
check("level_plane cohérent avec la géométrie", abs(lp[:3] @ p_cam + lp[3]) < 1e-9)
check("nuage sans sol : pas de plan plausible", not plausible_floor(*estimate_floor_plane(rng.uniform(-1, 1, (3000, 3)) * [1, 1, 1] + [0, 0.0, 2.0])))

# ---- 2. passage 2D -> 3D ------------------------------------------------------------------------
fx = fy = 1125.0; cx, cy = 960.0, 540.0; scale = 0.5
true_z = 2.8                                   # centre du corps à 2,8 m
world = rng.normal(0, 0.30, (33, 3)).astype(np.float32); world[:, 2] = rng.normal(0, 0.06, 33)
cam3d = np.stack([0.3 + world[:, 0], -0.2 + world[:, 1], true_z + world[:, 2]], 1)
u = fx * cam3d[:, 0] / cam3d[:, 2] + cx; v = fy * cam3d[:, 1] / cam3d[:, 2] + cy
lm = np.stack([u, v], 1).astype(np.float32); vis = np.full(33, 0.9, np.float32)
zmap = np.zeros((540, 960), np.float32)
surf = cam3d[:, 2] - OFFSET                      # profondeur de surface idéale
for i in range(33):
    x, y = int(round(u[i] * scale)), int(round(v[i] * scale))
    zmap[max(0, y - 6):y + 7, max(0, x - 6):x + 7] = surf[i]
j, cf, mode, meas = lift_person(lm, vis, world, zmap, scale, (fx, fy, cx, cy))
check("profondeur mesurée : mode 0", mode == 0)
# (le test peint un carré de profondeur par articulation : on ne juge que les articulations isolées,
#  dont le carré n'est pas écrasé par celui d'une voisine à moins de 10 px)
dpx = np.hypot((u * scale)[:, None] - (u * scale)[None], (v * scale)[:, None] - (v * scale)[None]); np.fill_diagonal(dpx, 1e9)
iso = dpx.min(1) > 10
err = np.abs(j - cam3d).max(1)
check("profondeur mesurée : erreur < 1 cm (articulations isolées)", iso.sum() >= 20 and err[iso].max() < 0.01,
      f"{iso.sum()} articulations, max {err[iso].max()*100:.2f} cm")
k = int(np.where(iso & (np.arange(33) >= 11))[0][0]); zbad = zmap.copy()                         # un poignet devant avec une mesure absurde (reflet)
x, y = int(round(u[k] * scale)), int(round(v[k] * scale)); zbad[max(0, y - 6):y + 7, max(0, x - 6):x + 7] = 1.0
j2, cf2, _, meas2 = lift_person(lm, vis, world, zbad, scale, (fx, fy, cx, cy))
check("mesure aberrante rejetée (poignet) et signalée non mesurée", abs(j2[k, 2] - cam3d[k, 2]) < 0.05 and cf2[k] < cf[k] and meas[k] and not meas2[k],
      f"écart {abs(j2[k,2]-cam3d[k,2])*100:.1f} cm")
j3, cf3, mode3, meas3 = lift_person(lm, vis, world, np.zeros_like(zmap), scale, (fx, fy, cx, cy))
check("sans profondeur : estimation par la taille (mode 1), rien de mesuré", mode3 == 1 and not meas3.any())
check("  distance estimée à moins de 10 %", abs(np.nanmedian(j3[:, 2]) - true_z) / true_z < 0.10,
      f"{np.nanmedian(j3[:,2]):.2f} m pour {true_z} m")

# ---- 3. identités : 2 danseurs qui se croisent, le traqueur change d'ID ---------------------------
fps = 30; T = 300; obs = []
for t in range(T):
    a = np.array([-1 + t * 0.01, 0, 3.0]); b = np.array([1 - t * 0.01, 0, 3.2])      # se croisent vers t=200
    o = {}
    if t < 100: o[1] = (a, 0.9); o[2] = (b, 0.9)
    elif t < 130: pass                                                                     # occlusion : plus personne
    elif t < 220: o[3] = (a, 0.8); o[4] = (b, 0.8)                                       # nouveaux IDs
    else: o[5] = (a, 0.8); o[6] = (b, 0.8)
    if t == 50: o[99] = (np.array([0, 0, 2.0]), 0.2)                                       # fausse détection (chaise)
    obs.append(o)
fr = build_fragments(obs); mp, rep = consolidate(fr, fps=fps, max_persons=4)
check("4 danseurs-fragments -> 2 identités", rep["n_persons"] == 2 and len({mp[k] for k in (1, 3, 5)}) == 1
      and len({mp[k] for k in (2, 4, 6)}) == 1 and mp[1] != mp[2], str(mp))
check("fausse détection écartée", 99 not in mp)

# ---- 4. format npz v2 ---------------------------------------------------------------------------
T_, P_ = 10, 2
seq = SkeletonSequence(t=np.arange(T_) / 30., joints=rng.normal(size=(T_, P_, 33, 3)).astype(np.float32),
                       confidence=rng.uniform(size=(T_, P_, 33)).astype(np.float32), present=np.ones((T_, P_), bool),
                       depth_mode=np.zeros((T_, P_), np.uint8), person_ids=np.array([1, 2], np.int32),
                       floor_plane=np.array([0, -1, 0, 1.2]), floor_method="depth_ransac", params={"a": 1},
                       measured=rng.uniform(size=(T_, P_, 33)) > 0.5)
with tempfile.TemporaryDirectory() as d:
    p = seq.save(os.path.join(d, "x.npz")); r = SkeletonSequence.load(p)
    check("npz v2 : aller-retour identique", np.array_equal(r.joints, seq.joints) and r.has_floor() and r.params == {"a": 1})
    check("npz v2 : champ 'measured' bien écrit et relu", r.measured is not None and np.array_equal(r.measured, seq.measured))
    np.savez(os.path.join(d, "old.npz"), joints=seq.joints)
    try: SkeletonSequence.load(os.path.join(d, "old.npz")); check("ancien format refusé proprement", False)
    except ValueError: check("ancien format refusé proprement", True)


# ---- 6. nettoyage : squelette articulé synthétique + bruit, inversions G/D, aberrations, T-pose -------------------
def make_truth(T=600, fps=30, seed=5, yaw_extra=None):
    r = np.random.default_rng(seed)
    L = dict(hw=.19, sw=.38, torso=.50, neck=.22, ua=.29, fa=.27, th=.45, sh=.45)
    J = np.zeros((T, 33, 3))
    for t in range(T):
        x = -3.4 if t < 25 else 0.5 * np.sin(0.02 * t)
        hc = np.array([x, 0.0, 3.0 + 0.3 * np.cos(0.015 * t)])
        yaw = 0.5 * np.sin(0.03 * t) + (0.0 if yaw_extra is None else yaw_extra[t])
        lr = np.array([np.cos(yaw), 0, np.sin(yaw)]); up = np.array([0, -1.0, 0]); fw = np.cross(lr, up)
        sc = hc + up * L["torso"]
        head = sc + up * L["neck"]
        J[t, 23], J[t, 24] = hc + lr * L["hw"] / 2, hc - lr * L["hw"] / 2
        J[t, 11], J[t, 12] = sc + lr * L["sw"] / 2, sc - lr * L["sw"] / 2
        tp = 60 <= t < 130                                             # T-pose
        for sgn, sh, el, wr, hands in ((1, 11, 13, 15, (17, 19, 21)), (-1, 12, 14, 16, (18, 20, 22))):
            if tp: d1 = d2 = sgn * lr
            else:
                d1 = _u(sgn * lr * 0.6 - up * (0.7 + 0.3 * np.sin(0.09 * t + sgn)) + fw * 0.4 * np.sin(0.11 * t))
                d2 = _u(d1 + fw * 0.7 * np.sin(0.13 * t + sgn) - up * 0.3)
            J[t, el] = J[t, sh] + L["ua"] * d1; J[t, wr] = J[t, el] + L["fa"] * d2
            for k, h in enumerate(hands): J[t, h] = J[t, wr] + 0.05 * d2 + 0.02 * lr * (k - 1)
        for sgn, hp, kn, an, foot in ((1, 23, 25, 27, (29, 31)), (-1, 24, 26, 28, (30, 32))):
            if tp:
                d1 = d2 = _u(-up * 1.0 + lr * sgn * 0.12)                  # debout, jambes presque verticales
            else:
                d1 = _u(-up * 1.0 + lr * sgn * 0.12 + fw * 0.35 * np.sin(0.1 * t + (0 if sgn > 0 else 2)))
                d2 = _u(d1 - fw * 0.2 * np.sin(0.1 * t + 1))
            J[t, kn] = J[t, hp] + L["th"] * d1; J[t, an] = J[t, kn] + L["sh"] * d2
            J[t, foot[0]] = J[t, an] - up * 0.08 - fw * 0.03; J[t, foot[1]] = J[t, an] + fw * 0.15 - up * 0.05
        J[t, 0] = head + fw * 0.09
        for f, off in zip(range(1, 11), r.normal(0, 0.03, (10, 3))): J[t, f] = head + off * 0 + np.array([0.02 * (f % 3 - 1), 0.0, 0.0]) + fw * 0.07
        J[t, 7], J[t, 8] = head + lr * 0.08, head - lr * 0.08
    return J, L
def _u(v): return v / np.linalg.norm(v)

Jt, Lt = make_truth(); T6 = len(Jt); r6 = np.random.default_rng(9)
sig = np.full(33, 0.02); sig[25:33] = 0.04
raw = Jt + r6.normal(size=Jt.shape) * sig[None, :, None]
conf = r6.uniform(0.6, 1.0, (T6, 33))
out_mask = r6.uniform(size=(T6, 33)) < 0.015
for j in (15, 16, 27, 28):                                              # aberrations : poignets et chevilles
    m = out_mask[:, j]; raw[m, j] += r6.normal(size=(m.sum(), 3)) * 0.5; conf[m, j] = 0.3
for t in range(40, T6):                                                   # inversions G/D
    if r6.uniform() < 0.03: raw[t, 11:23] = raw[t, PARTNER[11:23]]
    if r6.uniform() < 0.015: raw[t, 23:33] = raw[t, PARTNER[23:33]]
raw[300:320] = raw[300:320][:, PARTNER]                                    # une inversion persistante de 20 trames
absent = np.zeros(T6, bool); absent[400:440] = True
raw[absent] = np.nan; conf[absent] = 0
seq6 = SkeletonSequence(t=np.arange(T6) / 30., joints=raw[:, None].astype(np.float32), confidence=conf[:, None].astype(np.float32),
                        present=(~absent)[:, None], depth_mode=np.zeros((T6, 1), np.uint8), person_ids=np.array([1], np.int32),
                        fps=30., intrinsics=np.array([1125., 1125., 960., 540.]), image_size=np.array([1920., 1080.]))
cl, rep = clean_sequence(seq6)
rp = rep["persons"][0]
Jc = cl.joints[:, 0].astype(np.float64); okf = cl.present[:, 0] & (np.arange(T6) >= 40) & ~absent
e_raw = np.linalg.norm(np.nan_to_num(raw) - Jt, axis=2)[okf].mean() * 100
e_cln = np.linalg.norm(Jc - Jt, axis=2)[okf].mean() * 100
check("nettoyage : erreur moyenne divisée par 2 au moins", e_cln < 0.5 * e_raw and e_cln < 3.0, f"{e_raw:.1f} cm -> {e_cln:.1f} cm")
side_raw = np.mean(((raw[:, 11, 0] - raw[:, 12, 0]) * (Jt[:, 11, 0] - Jt[:, 12, 0]) < 0)[okf])
side_cln = np.mean(((Jc[:, 11, 0] - Jc[:, 12, 0]) * (Jt[:, 11, 0] - Jt[:, 12, 0]) < 0)[okf])
check("inversions gauche/droite corrigées (épaules)", side_cln < 0.01 and side_raw > 0.02, f"{100*side_raw:.1f} % -> {100*side_cln:.1f} % des trames")
check("trames d'entrée de champ écartées", rp["frames_partial"] >= 20, f"{rp['frames_partial']} trames")
check("aucune trame saine écartée à tort", rp["frames_implausible"] <= 12, f"{rp['frames_implausible']} trames jugées déformées")
check("T-pose détectée et utilisée pour la calibration", len(rp["tpose_segments"]) >= 1 and "T-pose" in rp["calibration"], rp["calibration"])
Lc = rp["bone_lengths_cm"]
check("longueurs d'os retrouvées à 5 % près", all(abs(Lc[k] / (100 * v) - 1) < 0.05 for k, v in
      (("upper_arm", Lt["ua"]), ("forearm", Lt["fa"]), ("thigh", Lt["th"]), ("shin", Lt["sh"]), ("shoulder_width", Lt["sw"]))), str(Lc))
lens = np.linalg.norm(Jc[okf, 11] - Jc[okf, 13], axis=1)
check("longueur d'os constante après contrainte (CV < 0,5 %)", lens.std() / lens.mean() < 0.005, f"CV {100*lens.std()/lens.mean():.3f} %")
check("trames absentes (1,3 s) restent absentes", not cl.present[400:440, 0].any())

# ---- 7. régression : jambes SANS profondeur mesurée, estimée avec un biais (cas réel : pantalon noir) -------------------
raw7 = raw.copy(); conf7 = conf.copy(); meas7 = np.ones((T6, 33), bool)
leg = np.arange(25, 33)
bias = np.where(np.isin(leg, (25, 26)), 0.18, 0.35)                    # genoux +18 cm, chevilles/pieds +35 cm (profondeur)
zz = raw7[:, leg, 2]
raw7[:, leg] = raw7[:, leg] * ((zz + bias) / zz)[..., None]              # même rayon de visée, profondeur biaisée
conf7[:, leg] = 0.45; meas7[:, leg] = False
seq7 = SkeletonSequence(t=np.arange(T6) / 30., joints=raw7[:, None].astype(np.float32), confidence=conf7[:, None].astype(np.float32),
                        present=(~absent)[:, None], depth_mode=np.zeros((T6, 1), np.uint8), person_ids=np.array([1], np.int32),
                        fps=30., intrinsics=np.array([1125., 1125., 960., 540.]), image_size=np.array([1920., 1080.]),
                        measured=meas7[:, None, :])
cl7, rep7 = clean_sequence(seq7)
J7 = cl7.joints[:, 0].astype(np.float64); ok7 = cl7.present[:, 0] & (np.arange(T6) >= 40)
dz_truth = np.median((Jt[:, 27, 2] - 0.5 * (Jt[:, 23, 2] + Jt[:, 24, 2]))[ok7])
dz_raw = np.median((raw7[:, 27, 2] - 0.5 * (raw7[:, 23, 2] + raw7[:, 24, 2]))[ok7])
dz_cln = np.median((J7[:, 27, 2] - 0.5 * (J7[:, 23, 2] + J7[:, 24, 2]))[ok7])
check("jambes sans profondeur : biais de 35 cm sur les chevilles supprimé", abs(dz_cln - dz_truth) < 0.10 and abs(dz_raw - dz_truth) > 0.25,
      f"écart cheville-bassin en profondeur : brut {dz_raw:+.2f} m, nettoyé {dz_cln:+.2f} m, vrai {dz_truth:+.2f} m")
e7 = np.linalg.norm(J7[ok7][:, 25:29] - Jt[ok7][:, 25:29], axis=2).mean() * 100
e7_raw = np.linalg.norm(raw7[ok7][:, 25:29] - Jt[ok7][:, 25:29], axis=2).mean() * 100
check("jambes sans profondeur : erreur 3D genoux/chevilles divisée par 3 au moins", e7 < e7_raw / 3 and e7 < 12, f"{e7_raw:.0f} cm -> {e7:.0f} cm")
check("articulations de jambe reconnues comme non fiables en profondeur", not any(j in rep7["persons"][0]["depth_reliable_joints"] for j in (25, 26, 27, 28)))

# ---- 8. pièce avec sol invisible et plafond mesuré (cas réel : sol sombre et brillant) ---------------------------------
r8 = np.random.default_rng(4)
def room(floor_pts):
    h, hc = 0.8, 2.6                                           # caméra à 0,8 m, plafond à 2,6 m du sol (donc 1,8 m au-dessus)
    ceil = np.stack([r8.uniform(-2.5, 2.5, 20000), np.full(20000, -(hc - h)) + r8.normal(0, .004, 20000), r8.uniform(1.5, 6, 20000)], 1)
    wall = np.stack([r8.uniform(-2.5, 2.5, 15000), r8.uniform(-(hc - h), h, 15000), np.full(15000, 6.0)], 1)
    fl = np.stack([r8.uniform(-2.5, 2.5, floor_pts), np.full(floor_pts, h) + r8.normal(0, .004, floor_pts), r8.uniform(1.5, 6, floor_pts)], 1)
    return np.concatenate([ceil, wall, fl])
P8 = room(300)                                                  # sol presque invisible
pf, ff = estimate_floor_plane(P8); pc, fc = estimate_ceiling_plane(P8)
check("sol invisible : le plafond n'est PAS pris pour le sol", not plausible_floor(pf, ff), "sol rejeté" if pf is None else f"plan à {pf[3]:+.2f} m")
check("plafond détecté au-dessus de la caméra (1,8 m)", plausible_ceiling(pc, fc) and abs(-pc[3] - 1.8) < 0.03, f"{-pc[3]:.2f} m" if pc is not None else "aucun")
P9 = room(20000); pf9, ff9 = estimate_floor_plane(P9)
check("sol visible : trouvé sous la caméra (0,8 m), pas confondu avec le plafond", plausible_floor(pf9, ff9) and abs(pf9[3] - 0.8) < 0.03, f"{pf9[3]:.2f} m" if pf9 is not None else "aucun")

# ---- 9. corps tourné : l'épaule/la hanche cachée est mesurée trop près (cas réel de `mouv2`) ----------------------------
yx = np.zeros(600); yx[150:260] = 1.1; yx[140:150] = np.linspace(0, 1.1, 10); yx[260:270] = np.linspace(1.1, 0, 10)
Jt9, Lt9 = make_truth(yaw_extra=yx); r9 = np.random.default_rng(12)
raw9 = Jt9 + r9.normal(size=Jt9.shape) * 0.02
hc9 = 0.5 * (Jt9[:, 23] + Jt9[:, 24])
for tt in range(600):
    if yx[tt] > 0.3:
        for a, b in ((11, 12), (23, 24)):
            far, near = (a, b) if Jt9[tt, a, 2] > Jt9[tt, b, 2] else (b, a)
            zt = Jt9[tt, near, 2] + 0.3 * (Jt9[tt, far, 2] - Jt9[tt, near, 2])      # sous-estime l'écart de profondeur de 70 %
            raw9[tt, far] = raw9[tt, far] * (zt / raw9[tt, far, 2])                   # même rayon de visée, profondeur biaisée
conf9 = np.full((600, 33), 0.9)
def seq9(world, with_world=True, only=None):
    pres = np.ones((600, 1), bool) if only is None else only[:, None]
    return SkeletonSequence(t=np.arange(600) / 30., joints=raw9[:, None].astype(np.float32), confidence=conf9[:, None].astype(np.float32),
                            present=pres, depth_mode=np.zeros((600, 1), np.uint8), person_ids=np.array([1], np.int32),
                            fps=30., intrinsics=np.array([1125., 1125., 960., 540.]), image_size=np.array([1920., 1080.]),
                            measured=np.ones((600, 1, 33), bool), mp_world=(world[:, None].astype(np.float32) if with_world else None))
def yaw_deg(J): return np.degrees(np.arctan2(J[:, 11, 2] - J[:, 12, 2], J[:, 11, 0] - J[:, 12, 0]))
def yerr(Jc, sel): d = yaw_deg(Jc) - yaw_deg(Jt9); d = (d + 180) % 360 - 180; return np.abs(d[sel]).mean()
W9 = (Jt9 - hc9[:, None, :]) + r9.normal(size=Jt9.shape) * 0.015
sel9 = np.zeros(600, bool); sel9[165:250] = True
cl_old, _ = clean_sequence(seq9(W9, with_world=False)); e_old = yerr(cl_old.joints[:, 0].astype(float), sel9)
cl_new, rep9 = clean_sequence(seq9(W9)); e_new = yerr(cl_new.joints[:, 0].astype(float), sel9)
check("corps tourné : erreur d'orientation des épaules divisée par 3 avec le modèle MediaPipe", e_new < e_old / 3 and e_new < 15, f"{e_old:.0f}° -> {e_new:.0f}°")
cl_f, rep_f = clean_sequence(seq9(W9 * np.array([1, 1, -1])))                       # repère MediaPipe orienté autrement (z inversé)
check("repère MediaPipe de signe inversé : détecté et corrigé", rep_f["persons"][0]["mediapipe_axis_signs"][2] == -1 and yerr(cl_f.joints[:, 0].astype(float), sel9) < 15,
      f"signes {rep_f['persons'][0]['mediapipe_axis_signs']}, erreur {yerr(cl_f.joints[:, 0].astype(float), sel9):.0f}°")
only_turned = np.zeros(600, bool); only_turned[165:250] = True                       # clip entièrement « tourné », sans T-pose
cl_n, rep_n = clean_sequence(seq9(W9, only=only_turned), use_tpose=False)
Ln = rep_n["persons"][0]["bone_lengths_cm"]
Ln0 = clean_sequence(seq9(W9, with_world=False, only=only_turned), use_tpose=False)[1]["persons"][0]["bone_lengths_cm"]
check("clip tourné sans T-pose : largeur d'épaules juste à 15 % près grâce au modèle MediaPipe", abs(Ln["shoulder_width"] / 38.0 - 1) < 0.15,
      f"{Ln['shoulder_width']:.1f} cm pour 38 cm")
check("  (sans MediaPipe, la même calibration est fausse de plus de 30 %)", abs(Ln0["shoulder_width"] / 38.0 - 1) > 0.30, f"{Ln0['shoulder_width']:.1f} cm")

# ---- 4b. hauteur de caméra déduite des pieds (v0.7) -----------------------------------------------
from orbbec_core.floor import camera_height_from_feet, DEFAULT_CAMERA_HEIGHT
_T = 120
_J = np.zeros((_T, 1, 33, 3), np.float32); _C = np.ones((_T, 1, 33), np.float32); _P = np.ones((_T, 1), bool)
_J[:, 0, :, 1] = 0.5
_J[:, 0, 27:33, 1] = 0.80 - 0.15 * (np.arange(_T) % 4 == 0)[:, None]        # pieds au sol 3 trames sur 4, levés de 15 cm sinon
_h, _n = camera_height_from_feet(_J, _C, _P)
check("hauteur caméra déduite des pieds (sol à 0,80 m, pieds levés 25 % du temps)", _h is not None and abs(_h - 0.80) < 0.03, f"{_h}")
_h2, _ = camera_height_from_feet(_J[:5], _C[:5], _P[:5])
check("hauteur caméra : trop peu de trames -> None (retombe sur la valeur par défaut)", _h2 is None and DEFAULT_CAMERA_HEIGHT == 1.0)

# ---- 4c. squelette -> rotations d'os (rigmotion, v0.7) -------------------------------------------
import rigmotion as rm
_L = dict(hipW=.24, shW=.36, torso=.55, neck=.09, head=.23, upper_arm=.28, forearm=.26, hand=.08, thigh=.43, shin=.42, foot=.17, toe=.05)
_R0 = rm.rest_points(_L)
_Tn = 60
_J = np.zeros((_Tn, 33, 3))
_pt = {k: v[0] for k, v in _R0.items()}
for _S, _j in (("L", 0), ("R", 1)):
    for _k, _a in (("sh", 11), ("el", 13), ("wr", 15), ("hip", 23), ("knee", 25), ("ank", 27), ("ball", 31)):
        _J[:, _a + _j] = _pt[_S + _k]
    _J[:, 17 + _j] = _J[:, 19 + _j] = _pt[_S + "hand"]
    _J[:, 29 + _j] = _pt[_S + "ball"] + np.array([0, .15, 0])
    _J[:, 7 + _j] = _pt["neckTop"] + np.array([.08 if _j == 0 else -.08, 0, .08])
_yaw = np.radians(np.linspace(0, 180, _Tn))                                    # demi-tour complet sur 60 trames
_c, _s = np.cos(_yaw), np.sin(_yaw)
_Rz = np.zeros((_Tn, 3, 3)); _Rz[:, 0, 0], _Rz[:, 0, 1], _Rz[:, 1, 0], _Rz[:, 1, 1], _Rz[:, 2, 2] = _c, -_s, _s, _c, 1
_J = np.einsum("tij,tkj->tki", _Rz, _J - _pt["pelvis"]) + _pt["pelvis"] + np.linspace(0, 1, _Tn)[:, None, None] * np.array([.5, 0, 0])
_J[:, 15] += np.linspace(0, .15, _Tn)[:, None] * np.array([0, -1, 1])           # le poignet gauche bouge (coude plié)
_pose = rm.compute_pose(_J)
_e = rm.pose_error(_pose)
check("rig : positions rejouées = positions cibles pendant un demi-tour (tronc, bras, jambes < 0,5 cm)",
      max(v for k, v in _e.items() if not k.endswith(("Hand", "Foot", "ToeBase", "ForeArm"))) < 0.5, f"max {max(_e.values()):.2f} cm")
_rr = {n: _pose["rest_rot"][n] @ np.array([[np.cos(1.1), 0, np.sin(1.1)], [0, 1, 0], [-np.sin(1.1), 0, np.cos(1.1)]]) for n in rm.NAMES}
_e2 = rm.pose_error(rm.compute_pose(_J, rest_rot=_rr))
check("rig : résultat indépendant du roulis des os de l'armature", abs(max(_e2.values()) - max(_e.values())) < 0.05)
_q = _pose["quats"]["Spine2"]
check("rig : quaternions continus (pas de saut de signe)", np.abs(np.diff(_q, axis=0)).max() < 0.2)

# ---- 4d. transfert sur un modèle (retarget) --------------------------------------------------------
_Lm = dict(_L, thigh=.40, shin=.39, upper_arm=.30, forearm=.27)                   # un modèle un peu différent du danseur
_Rm = rm.rest_points(_Lm)
_ends = {n: (_Rm[h][0], _Rm[t][0]) for n, _, h, t in rm.BONES}
_rrm = {n: rm.rest_rot_default(*_ends[n]) for n in rm.NAMES}
_res = rm.retarget(_J, _ends, _rrm, fps=30.0, smooth=0.0)
_fk = rm.model_fk_dirs(_res, _ends, _rrm)
_err = max(np.degrees(np.arccos(np.clip(np.sum(_fk[n] * _res["dirs"][n], -1), -1, 1))).max() for n in rm.LIMB_CHECK)
check("transfert : directions des membres du modèle = celles du danseur (demi-tour inclus, < 0,5°)", _err < 0.5, f"{_err:.3f}°")
_rest_pose = rm.retarget(np.repeat(_J[:1] * 0 + np.stack([_pt[k] for k in sorted(_pt) if False] or [_J[0]]), 3, 0), _ends, _rrm, smooth=0.0)
check("transfert : tronc de dos droit -> quaternions du tronc proches de l'identité à plus de 20° près",
      all(abs(_rest_pose["quats"][n][0][0]) > 0.98 for n in ("Hips", "Spine", "LeftArm")), "pose de repos du danseur = repos du modèle")

# ---- 4e. modèle sans Spine1 (Rigify : hips, spine, chest) ------------------------------------------
_ends2 = {n: v for n, v in _ends.items() if n != "Spine1"}
_rr2 = {n: v for n, v in _rrm.items() if n != "Spine1"}
_res2 = rm.retarget(_J, _ends2, _rr2, fps=30.0, smooth=0.0)
_fk2 = rm.model_fk_dirs(_res2, _ends2, _rr2)
_err2 = max(np.degrees(np.arccos(np.clip(np.sum(_fk2[n] * _res2["dirs"][n], -1), -1, 1))).max() for n in rm.LIMB_CHECK)
check("transfert sans Spine1 : os absents ignorés, membres < 0,5°", "Spine1" not in _res2["quats"] and _err2 < 0.5, f"{_err2:.3f}°")

# ---- 5. test complet sur un vrai .bag avec un détecteur factice ------------------------------------
if len(sys.argv) > 1:
    from orbbec_core.extract import extract_skeleton
    from orbbec_core.detect import Detection
    class Fake:
        name = "factice"
        def detect(self, bgr, t):
            h, w = bgr.shape[:2]
            lmx = np.stack([np.full(33, 0.15 * w) + rng.normal(0, 5, 33), np.linspace(0.15 * h, 0.95 * h, 33)], 1).astype(np.float32)
            wl = np.stack([rng.normal(0, 0.1, 33), np.linspace(-0.6, 0.9, 33), rng.normal(0, 0.05, 33)], 1).astype(np.float32)
            return [Detection(7, lmx, np.full(33, 0.9, np.float32), wl, (0, 0, w, h))]
    with tempfile.TemporaryDirectory() as d:
        out = extract_skeleton(sys.argv[1], os.path.join(d, "t.npz"), detector_obj=Fake(), max_persons=2,
                               progress=lambda i, n, m: None)
        s = SkeletonSequence.load(out)
        check("extraction complète (détecteur factice)", s.n_frames > 0 and s.n_persons == 1 and s.present.any(),
              f"{s.n_frames} trames, floor={s.floor_method}")
print(f"\n{OK} test(s) réussi(s), {FAIL} échec(s)")
sys.exit(1 if FAIL else 0)
