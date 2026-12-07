# -*- coding: utf-8 -*-
"""
export_bvh.py - Squelette nettoyé (*_clean.npz) -> animation .bvh (sans Blender).

    python export_bvh.py ..\\captures\\npx\\skeleton_3d_NOM_mediapipe_clean.npz
    python export_bvh.py fichier_clean.npz --units m --axes zup --lift 0.05 -o mon_clip.bvh

Squelette écrit : celui de rigmotion (Hips, Spine, Spine1, Spine2, Neck, Head, Left/RightShoulder, Arm, ForeArm, Hand,
UpLeg, Leg, Foot, ToeBase ; noms Mixamo sans préfixe), construit avec les LONGUEURS D'OS MESURÉES sur le danseur, en T-pose
(bras le long de X, de face). Chaque articulation a 3 rotations (ordre Zrotation Xrotation Yrotation) ; la racine (Hips) a
en plus 3 translations. Fréquence = celle du .npz.

Options : --person N | --units cm|m (défaut cm, comme Mixamo) | --axes yup|zup (défaut yup : Y haut, le personnage regarde +Z,
sa gauche est +X, comme Mixamo/Unity) | --lift M (relève le personnage) | --smooth S (lissage des rotations, secondes ; 0 = aucun)
| --pitch DEG|auto, --leg-pitch DEG|auto (redresse l'inclinaison avant-arrière du haut du corps / des jambes)
| --no-trim (garde les trames de début/fin sans danseur fiable ; sinon elles sont retirées)
| -o fichier.bvh (défaut : exports\\bvh\\<nom>.bvh).
"""
import argparse, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "modeles3d"))
sys.path.insert(0, HERE)
import numpy as np
import rigmotion as rm

# Z haut, Y devant (repère de rigmotion, le personnage regarde -Y) -> Y haut, Z devant (le personnage regarde +Z, gauche = +X)
C_YUP = np.array([[1.0, 0, 0], [0, 0, 1.0], [0, -1.0, 0]])


def euler_zxy(R):
    """Matrices (T,3,3) -> angles (T,3) en degrés (rz, rx, ry) tels que R = Rz(rz) @ Rx(rx) @ Ry(ry) ; angles continus dans le temps."""
    sb = np.clip(R[:, 2, 1], -1.0, 1.0)
    b = np.arcsin(sb)
    a = np.arctan2(-R[:, 0, 1], R[:, 1, 1])
    c = np.arctan2(-R[:, 2, 0], R[:, 2, 2])
    gimbal = np.abs(np.cos(b)) < 1e-6                      # cas dégénéré : rx = ±90°
    a = np.where(gimbal, np.arctan2(R[:, 1, 0], R[:, 0, 0]), a)
    c = np.where(gimbal, 0.0, c)
    if len(R) > 1:
        a, c = np.unwrap(a), np.unwrap(c)
    return np.degrees(np.stack([a, b, c], axis=1))


def euler_to_mat(deg):
    """Inverse de euler_zxy (pour les contrôles) : (T,3) degrés -> (T,3,3)."""
    a, b, c = (np.radians(deg[:, i]) for i in range(3))
    ca, sa, cb, sb, cc, sc = np.cos(a), np.sin(a), np.cos(b), np.sin(b), np.cos(c), np.sin(c)
    R = np.zeros((len(deg), 3, 3))
    R[:, 0, 0], R[:, 0, 1], R[:, 0, 2] = ca * cc - sa * sb * sc, -sa * cb, ca * sc + sa * sb * cc
    R[:, 1, 0], R[:, 1, 1], R[:, 1, 2] = sa * cc + ca * sb * sc, ca * cb, sa * sc - ca * sb * cc
    R[:, 2, 0], R[:, 2, 1], R[:, 2, 2] = -cb * sc, sb, cb * cc
    return R


lean_deg, level_pose = rm.lean_deg, rm.level_pose      # redressement : voir rigmotion.py


def build(J, fps, smooth=0.05):
    """Calcule rotations locales (monde, T-pose de repos), points de repos et trajectoire du bassin."""
    P = rm.skeleton_points(J)
    L = rm.measure_lengths(P, np.ones(len(J), bool))
    R0 = rm.rest_points(L)
    F0, F = rm.bone_frames(R0), rm.bone_frames(P)
    D = {n: F[n] @ F0[n][0].T for n in rm.NAMES}                     # rotation monde : repère de repos -> repère cible
    rel = {}
    for n in rm.NAMES:
        par = rm.PARENT[n]
        r = D[n] if par is None else np.swapaxes(D[par], -1, -2) @ D[n]
        if smooth > 0:
            r = rm.quat_to_mat(rm.smooth_quats(rm.mat_to_quat(r), fps, smooth))
        rel[n] = r
    heads = {n: R0[h][0] for n, _, h, _ in rm.BONES}
    tails = {n: R0[t][0] for n, _, _, t in rm.BONES}
    return dict(rel=rel, heads=heads, tails=tails, pelvis=P["pelvis"], lengths=L, targets={n: (P[h], P[t]) for n, _, h, t in rm.BONES})


def write_bvh(path, data, fps, units="cm", axes="yup"):
    k = 100.0 if units == "cm" else 1.0
    C = C_YUP if axes == "yup" else np.eye(3)
    kids = {n: [m for m in rm.NAMES if rm.PARENT[m] == n] for n in rm.NAMES}
    root = rm.NAMES[0]
    heads, tails, rel = data["heads"], data["tails"], data["rel"]
    order = []
    lines = ["HIERARCHY"]

    def node(n, depth):
        pad = "\t" * depth
        order.append(n)
        off = np.zeros(3) if rm.PARENT[n] is None else C @ (heads[n] - heads[rm.PARENT[n]]) * k
        lines.append(f"{pad}{'ROOT' if depth == 0 else 'JOINT'} {n}")
        lines.append(pad + "{")
        lines.append(f"{pad}\tOFFSET {off[0]:.5f} {off[1]:.5f} {off[2]:.5f}")
        lines.append(f"{pad}\tCHANNELS {6 if depth == 0 else 3} " +
                     ("Xposition Yposition Zposition " if depth == 0 else "") + "Zrotation Xrotation Yrotation")
        for m in kids[n]:
            node(m, depth + 1)
        if not kids[n]:
            e = C @ (tails[n] - heads[n]) * k
            lines.extend([f"{pad}\tEnd Site", pad + "\t{", f"{pad}\t\tOFFSET {e[0]:.5f} {e[1]:.5f} {e[2]:.5f}", pad + "\t}"])
        lines.append(pad + "}")
    node(root, 0)

    T = len(data["pelvis"])
    cols = [(C @ data["pelvis"].T).T * k]                              # position de la racine : bassin du danseur
    for n in order:
        cols.append(euler_zxy(C @ rel[n] @ C.T))
    M = np.concatenate(cols, axis=1)
    lines += ["MOTION", f"Frames: {T}", f"Frame Time: {1.0 / fps:.6f}"]
    lines += [" ".join(f"{v:.5f}" for v in row) for row in M]
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    return order, M


def main() -> int:
    ap = argparse.ArgumentParser(description="Export BVH d'un squelette nettoyé")
    ap.add_argument("npz")
    ap.add_argument("-o", "--output")
    ap.add_argument("--person", type=int, default=0)
    ap.add_argument("--units", choices=["cm", "m"], default="cm")
    ap.add_argument("--axes", choices=["yup", "zup"], default="yup")
    ap.add_argument("--lift", type=float, default=0.0, help="Relève le personnage (m)")
    ap.add_argument("--smooth", type=float, default=0.05, help="Lissage des rotations (s), 0 = aucun")
    ap.add_argument("--pitch", default=None, help="Redresse le haut du corps : degrés d'inclinaison avant à retirer, ou 'auto' (médiane du clip)")
    ap.add_argument("--leg-pitch", default=None, help="Idem pour les jambes (degrés ou 'auto')")
    ap.add_argument("--no-trim", action="store_true", help="Garder aussi les trames de début/fin où le danseur est absent ou non fiable")
    a = ap.parse_args()
    if not os.path.isfile(a.npz):
        print(f"Erreur : fichier introuvable -> {a.npz}")
        return 1
    J, t, fps, good, info = rm.prepare(a.npz, a.person, pitch=False, leg_pitch=False)   # redressement fait ici, après recadrage
    J[..., 2] += a.lift
    if not a.no_trim:       # début/fin sans danseur fiable : la pose y est seulement recopiée, on les retire
        g = np.asarray(good, bool)
        i0, i1 = int(np.argmax(g)), len(g) - 1 - int(np.argmax(g[::-1]))
        J = J[i0:i1 + 1]
        print(f"Recadrage : trames {i0} à {i1} conservées ({i0} retirées au début, {len(g) - 1 - i1} à la fin : danseur absent ou non fiable)")
    g_all = np.asarray(good, bool)
    if not a.no_trim:
        g_all = g_all[i0:i1 + 1]
    if a.pitch is not None or a.leg_pitch is not None:
        conv = lambda v: None if v is None else ("auto" if v == "auto" else float(v.replace(",", ".")))
        before = {k: float(np.median(lean_deg(J, k)[g_all])) for k in ("trunk", "legs")}
        J, applied = level_pose(J, g_all, conv(a.pitch), conv(a.leg_pitch))
        after = {k: float(np.median(lean_deg(J, k)[g_all])) for k in ("trunk", "legs")}
        names = {"trunk": "haut du corps", "legs": "jambes"}
        for k in ("trunk", "legs"):
            if k in applied:
                print(f"Inclinaison avant {names[k]} : {before[k]:+.1f}° -> {after[k]:+.1f}° (correction {applied[k]:+.1f}°)")
    data = build(J, fps, a.smooth)
    stem = os.path.splitext(os.path.basename(a.npz))[0].replace("_clean", "")
    out = a.output or os.path.join(HERE, "..", "exports", "bvh", f"{stem}.bvh")
    out = os.path.abspath(out)
    order, M = write_bvh(out, data, fps, a.units, a.axes)
    L = data["lengths"]
    print(f"{len(M)} trames, {fps:.0f} fps, {len(order)} articulations, {M.shape[1]} canaux")
    print(f"Danseur : jambe {100 * (L['thigh'] + L['shin']):.0f} cm, bras {100 * (L['upper_arm'] + L['forearm']):.0f} cm, torse {100 * L['torso']:.0f} cm")
    print(f"Unités : {a.units} | axes : {'Y haut, personnage face à +Z' if a.axes == 'yup' else 'Z haut, personnage face à -Y'} | rotations ZXY")
    print(f"Fichier .bvh : {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
