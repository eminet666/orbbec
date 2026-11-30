# -*- coding: utf-8 -*-
r"""cloud_builder.py - séquence de nuages de points (cloud_3d_*.npz, v2) -> animation 3D de petits objets (.glb / .fbx / .blend).

    python make_cloud.py ..\captures\npx\cloud_3d_test_vox10mm.npz
    python make_cloud.py X.npz --shape sphere --ratio 0.15 --color gray-depth --unlit
    python make_cloud.py X.npz --fbx --blend --target unity --ratio 0.05   # via Blender
    python make_cloud.py X.npz --dry-run            # estime la taille sans rien écrire

Chaque point devient un petit cube ou une petite sphère. Chaque trame est un nœud glTF ; l'animation rend
visible un seul nœud à la fois (échelle 0 / 1, interpolation STEP) : ça se lit dans Blender, Unity, TouchDesigner,
three.js, la Visionneuse 3D de Windows... Résultat : exports\glb\<nom>_<options>.glb

Repère de sortie = glTF 2.0 : mètres, Y vers le haut, la personne regarde vers +Z (face au spectateur placé en +Z).
Les logiciels convertissent eux-mêmes (Unity : Z inversé ; Unreal et Blender : Z vers le haut).
Depuis le repère caméra Orbbec (X droite, Y bas, Z devant) c'est une rotation de 180° autour de X : (x, -y, -z),
sans effet miroir.

Le .fbx et le .blend sont construits par Blender (cloud_scene_bpy.py) : une visibilité animée par échelle 0 / 1, échantillonnée
à --fps images par seconde. Options qui font varier la taille du fichier : --ratio (densité), --frame-step, --shape, --color.
"""
import argparse
import glob
import json
import os
import shutil
import struct
import subprocess
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from camera_height import find_camera_height           # hauteur caméra lue dans le squelette du même .bag

try:                                   # la console de l'interface lit de l'UTF-8
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

HERE = os.path.dirname(os.path.abspath(__file__))      # ...\scripts\modeles3d
ROOT = os.path.dirname(HERE)                           # ...\scripts
MIN_LUM = 0.15                                         # luminosité minimale des gris (reste lisible sur fond sombre)


# ---------------------------------------------------------------------------- chemins
def find_projets() -> str:
    env = os.environ.get("ORBBEC_PROJETS", "")
    if env and os.path.isdir(env):
        return os.path.abspath(env)
    cur = ROOT
    for _ in range(4):
        if os.path.isdir(os.path.join(cur, "captures", "bag")):
            return cur
        cur = os.path.dirname(cur)
    return os.path.dirname(ROOT)


# ---------------------------------------------------------------------------- chargement
def load_cloud(path: str):
    d = np.load(path, allow_pickle=False)
    kind = str(d["kind"]) if "kind" in d.files else ""
    if kind != "cloud_sequence":
        sys.exit("Erreur : ce n'est pas une séquence de nuages de points (cloud_3d_*.npz, kind = cloud_sequence).")
    points = d["points"].astype(np.float32)
    counts = d["counts"].astype(np.int64)
    if counts.sum() != len(points):
        sys.exit("Erreur : fichier incohérent (somme des 'counts' différente du nombre de points).")
    return {
        "points": points, "counts": counts, "ts": d["timestamps"].astype(np.float64),
        "voxel": float(d["voxel_m"]) if "voxel_m" in d.files else 0.0,
        "colors": d["colors"] if "colors" in d.files else None,      # (P, 3) uint8, si l'extraction l'enregistre un jour
    }


# ---------------------------------------------------------------------------- décimation
def coarsen(pts: np.ndarray, size: float, colors=None):
    """Un point par voxel de côté `size` (barycentre). Grille absolue : d'une trame à l'autre, pas de scintillement."""
    if len(pts) == 0 or size <= 0:
        return pts, colors
    q = np.floor(pts.astype(np.float64) / size).astype(np.int64)
    q -= q.min(axis=0)
    dims = q.max(axis=0) + 1
    key = (q[:, 0] * dims[1] + q[:, 1]) * dims[2] + q[:, 2]
    uniq, inv, cnt = np.unique(key, return_inverse=True, return_counts=True)
    inv = inv.reshape(-1)
    out = np.empty((len(uniq), 3), dtype=np.float64)
    for k in range(3):
        out[:, k] = np.bincount(inv, weights=pts[:, k], minlength=len(uniq)) / cnt
    col = None
    if colors is not None:
        col = np.empty((len(uniq), 3), dtype=np.uint8)
        for k in range(3):
            col[:, k] = np.clip(np.bincount(inv, weights=colors[:, k], minlength=len(uniq)) / cnt, 0, 255)
    return out.astype(np.float32), col


# ---------------------------------------------------------------------------- formes
def _orient_outward(v, f):
    """Oriente chaque triangle pour que sa normale (sens anti-horaire) pointe hors de la forme (centrée en 0)."""
    f = np.array(f, dtype=np.int64)
    p0, p1, p2 = v[f[:, 0]], v[f[:, 1]], v[f[:, 2]]
    flip = np.einsum("ij,ij->i", np.cross(p1 - p0, p2 - p0), (p0 + p1 + p2) / 3.0) < 0
    f[flip] = f[flip][:, [0, 2, 1]]
    return f


def make_cube():
    v = np.array([[(i & 1) - 0.5, ((i >> 1) & 1) - 0.5, ((i >> 2) & 1) - 0.5] for i in range(8)], dtype=np.float32)
    quads = [(0, 1, 3, 2), (4, 5, 7, 6), (0, 1, 5, 4), (2, 3, 7, 6), (0, 2, 6, 4), (1, 3, 7, 5)]
    f = [t for a, b, c, d in quads for t in ((a, b, c), (a, c, d))]
    return v, _orient_outward(v, f)


def make_sphere(detail: int = 0):
    """Icosphère de diamètre 1 : detail 0 = 12 sommets / 20 faces ; 1 = 42 / 80 ; 2 = 162 / 320."""
    t = (1.0 + 5 ** 0.5) / 2.0
    v = [(-1, t, 0), (1, t, 0), (-1, -t, 0), (1, -t, 0), (0, -1, t), (0, 1, t),
         (0, -1, -t), (0, 1, -t), (t, 0, -1), (t, 0, 1), (-t, 0, -1), (-t, 0, 1)]
    f = [(0, 11, 5), (0, 5, 1), (0, 1, 7), (0, 7, 10), (0, 10, 11), (1, 5, 9), (5, 11, 4), (11, 10, 2), (10, 7, 6),
         (7, 1, 8), (3, 9, 4), (3, 4, 2), (3, 2, 6), (3, 6, 8), (3, 8, 9), (4, 9, 5), (2, 4, 11), (6, 2, 10),
         (8, 6, 7), (9, 8, 1)]

    def unit(p):
        n = (p[0] ** 2 + p[1] ** 2 + p[2] ** 2) ** 0.5
        return (0.5 * p[0] / n, 0.5 * p[1] / n, 0.5 * p[2] / n)

    v = [unit(p) for p in v]
    for _ in range(detail):
        cache, nf = {}, []

        def mid(a, b):
            k = (min(a, b), max(a, b))
            if k not in cache:
                v.append(unit(tuple((v[a][i] + v[b][i]) / 2 for i in range(3))))
                cache[k] = len(v) - 1
            return cache[k]
        for a, b, c in f:
            ab, bc, ca = mid(a, b), mid(b, c), mid(c, a)
            nf += [(a, ab, ca), (b, bc, ab), (c, ca, bc), (ab, bc, ca)]
        f = nf
    v = np.array(v, dtype=np.float32)
    return v, _orient_outward(v, f)


# ---------------------------------------------------------------------------- écriture glTF binaire
class GlbWriter:
    """Écrit les données binaires dans un fichier temporaire (peu de mémoire), puis assemble le .glb."""

    def __init__(self, tmp_path: str):
        self.tmp, self.f, self.pos = tmp_path, open(tmp_path, "wb"), 0
        self.views, self.acc = [], []

    def _pad(self):
        if self.pos % 4:
            self.f.write(b"\0" * (4 - self.pos % 4))
            self.pos += 4 - self.pos % 4

    def view(self, raw: bytes, target=None) -> int:
        self._pad()
        bv = {"buffer": 0, "byteOffset": self.pos, "byteLength": len(raw)}
        if target:
            bv["target"] = target
        self.f.write(raw)
        self.pos += len(raw)
        self.views.append(bv)
        return len(self.views) - 1

    def accessor(self, raw: bytes, comp: int, count: int, typ: str, target=None, mn=None, mx=None, normalized=False):
        a = {"bufferView": self.view(raw, target), "componentType": comp, "count": int(count), "type": typ}
        if mn is not None:
            a["min"], a["max"] = [float(x) for x in mn], [float(x) for x in mx]
        if normalized:
            a["normalized"] = True
        self.acc.append(a)
        return len(self.acc) - 1

    def finish(self, gltf: dict, out_path: str):
        self._pad()
        self.f.close()
        gltf["buffers"] = [{"byteLength": self.pos}]
        gltf["bufferViews"], gltf["accessors"] = self.views, self.acc
        js = json.dumps(gltf, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        js += b" " * (-len(js) % 4)
        total = 12 + 8 + len(js) + 8 + self.pos
        if total >= 2 ** 32:
            os.remove(self.tmp)
            sys.exit("Erreur : fichier > 4 Go, impossible en .glb. Réduisez --ratio ou augmentez --frame-step.")
        with open(out_path, "wb") as out:
            out.write(struct.pack("<III", 0x46546C67, 2, total))
            out.write(struct.pack("<II", len(js), 0x4E4F534A))
            out.write(js)
            out.write(struct.pack("<II", self.pos, 0x004E4942))
            with open(self.tmp, "rb") as src:
                shutil.copyfileobj(src, out, 1 << 22)
        os.remove(self.tmp)
        return total


def srgb_to_linear(c):
    c = np.asarray(c, dtype=np.float64)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def parse_hex(txt: str):
    t = txt.strip().lstrip("#")
    if len(t) == 3:
        t = "".join(ch * 2 for ch in t)
    try:
        return [int(t[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
    except ValueError:
        sys.exit(f"Erreur : couleur invalide « {txt} » (attendu : #RRGGBB).")


# ---------------------------------------------------------------------------- préparation (commune à tous les formats)
class Prep:
    """Trames décimées, déjà dans le repère glTF (Y haut, sujet face à +Z), avec couleurs par point."""


def prepare(a) -> Prep:
    cloud = load_cloud(a.npz)
    counts, ts = cloud["counts"], cloud["ts"]
    offs = np.concatenate([[0], np.cumsum(counts)])
    nz = np.nonzero(counts > 0)[0]
    if len(nz) == 0:
        sys.exit("Erreur : aucun point dans ce fichier.")
    first, last = (0, len(counts) - 1) if a.keep_empty else (int(nz[0]), int(nz[-1]))
    idx = np.arange(first, last + 1, a.frame_step)
    t = ts[idx] - ts[idx[0]]
    med_dt = float(np.median(np.diff(t))) if len(t) > 1 else 1 / 30.0
    dur = np.append(np.diff(t), med_dt)
    dur[dur <= 0] = med_dt
    if a.color == "rgb" and cloud["colors"] is None:
        sys.exit("Erreur : ce .npz ne contient pas de couleur (l'extraction ne l'enregistre pas encore). "
                 "Utilisez --color mono, gray-depth ou gray-height.")

    # décimation par voxels plus gros (ratio) et taille des objets
    s0 = cloud["voxel"] if cloud["voxel"] > 0 else 0.005
    s1 = s0 / (a.ratio ** 0.5) if a.ratio < 1.0 else s0
    size = a.size / 1000.0 if a.size > 0 else (0.75 if a.shape == "cube" else 0.85) * s1
    tv, tf = make_cube() if a.shape == "cube" else make_sphere(a.detail)

    raw = [cloud["points"][offs[i]:offs[i + 1]] for i in idx]
    rawc = [cloud["colors"][offs[i]:offs[i + 1]] if cloud["colors"] is not None else None for i in idx]
    allp = np.concatenate([p for p in raw if len(p)])

    # repère monde (rotation 180° autour de X), sol et centrage calculés sur la séquence entière
    ground = a.ground
    if ground == "auto":
        ground = "camera" if a.camera_height is not None else "lowest"
    if ground == "camera" and a.camera_height is None:
        sys.exit("Erreur : --ground camera demande --camera-height.")
    mx = float(np.median(allp[:, 0])) if a.center == "xz" else 0.0
    mz = float(np.median(-allp[:, 2])) if a.center == "xz" else 0.0
    oy = float(a.camera_height) if ground == "camera" else (-float(np.percentile(-allp[:, 1], 1)) if ground == "lowest" else 0.0)
    z0, z1 = (float(v) for v in np.percentile(allp[:, 2], (2, 98)))
    h98 = max(float(np.percentile(-allp[:, 1] + oy, 98)), 0.1)

    def to_world(p):
        w = np.empty_like(p)
        w[:, 0], w[:, 1], w[:, 2] = p[:, 0] - mx, -p[:, 1] + oy, -p[:, 2] - mz
        return w

    def lum_to_rgba(lum):
        g = (np.clip(lum, 0.0, 1.0) * 255.0).astype(np.uint8)       # gris écrits tels quels (valeurs linéaires)
        return np.column_stack([g, g, g, np.full_like(g, 255)])

    def colors_of(p_cam, w, col):
        if a.color == "gray-depth":
            return lum_to_rgba(MIN_LUM + (1 - MIN_LUM) * (1.0 - np.clip((p_cam[:, 2] - z0) / max(z1 - z0, 1e-6), 0, 1)))
        if a.color == "gray-height":
            return lum_to_rgba(MIN_LUM + (1 - MIN_LUM) * np.clip(w[:, 1] / h98, 0, 1))
        if a.color == "rgb":
            return np.column_stack([col, np.full(len(col), 255, np.uint8)])
        return None

    P = Prep()
    P.frames = []                                                   # (indice dans idx, points monde, rgba ou None)
    for k, (p, c) in enumerate(zip(raw, rawc)):
        if len(p) == 0:
            continue
        p, c = coarsen(p, s1, c) if a.ratio < 1.0 else (p, c)
        pw = to_world(p).astype(np.float32)
        P.frames.append((k, pw, colors_of(p, pw, c)))
    P.t, P.dur, P.size, P.tv, P.tf = t, dur, size, tv, tf
    P.n_idx, P.n_raw = len(idx), int(counts[idx].sum())
    P.has_color = a.color != "mono"
    P.tint = [float(x) for x in srgb_to_linear(parse_hex(a.tint))]
    return P


def blender_schedule(P, fps: int):
    """Numéros de trames Blender (départ à 1) de chaque trame du nuage ; supprime les collisions (fps < cadence)."""
    nums, pos_keep, last = [], [], 0
    for pos, (k, _, _) in enumerate(P.frames):
        n = int(round(P.t[k] * fps)) + 1
        if n > last:
            nums.append(n)
            pos_keep.append(pos)
            last = n
    nums = np.array(nums, dtype=np.int64)
    ks = [P.frames[p][0] for p in pos_keep]
    own = np.array([max(1, int(round(P.dur[k] * fps))) for k in ks], dtype=np.int64)
    gap = np.diff(nums, append=nums[-1] + own[-1])
    # trames voisines (sans trame vide entre elles) : l'objet reste visible jusqu'à la suivante, sans trou d'une image
    adjacent = np.array([i + 1 < len(ks) and (ks[i + 1] - ks[i]) == (pos_keep[i + 1] - pos_keep[i]) for i in range(len(ks))])
    return nums, np.where(adjacent, gap, np.minimum(own, gap)), pos_keep


def estimate_mb(P, a, nums=None):
    n = np.array([len(f[1]) for f in P.frames])
    nv, nf = len(P.tv), len(P.tf)
    isz = np.where(n * nv <= 65535, 2, 4)
    glb = float((n * (nv * 12 + nf * 3 * isz + (nv * 4 if P.has_color else 0))).sum() + len(n) * 400) / 1e6
    # FBX : sommets en double, normales et couleurs écrites par sommet de face
    per = nv * 24 + nf * 3 * 4 + nf * 3 * 24 + (nf * 3 * 32 if P.has_color else 0)
    span = (nums[-1] - nums[0] + 1) if nums is not None else len(P.frames)
    fbx = float(n.sum() * per + len(n) * span * 36) / 1e6
    return glb, fbx


# ---------------------------------------------------------------------------- sortie .glb
def write_glb(P, a, out: str):
    w = GlbWriter(out + ".bin.tmp")
    f32, u8 = np.float32, np.uint8
    nv = len(P.tv)
    base = [1.0, 1.0, 1.0, 1.0] if P.has_color else P.tint + [1.0]
    material = {"name": "Cloud", "pbrMetallicRoughness": {"baseColorFactor": base, "metallicFactor": 0.0, "roughnessFactor": 0.9}}
    if a.unlit:
        material["extensions"] = {"KHR_materials_unlit": {}}
    meshes, nodes, samplers, channels = [], [{"name": "OrbbecCloud", "children": []}], [], []
    animate = len(P.frames) > 1
    if animate:
        out_first = w.accessor(np.array([[1, 1, 1], [0, 0, 0]], f32).tobytes(), 5126, 2, "VEC3")
        out_mid = w.accessor(np.array([[0, 0, 0], [1, 1, 1], [0, 0, 0]], f32).tobytes(), 5126, 3, "VEC3")
    for n, (k, pw, rgba) in enumerate(P.frames):
        pos = (pw[:, None, :] + P.tv[None, :, :] * f32(P.size)).reshape(-1, 3).astype(f32)
        ind = (P.tf[None, :, :] + (np.arange(len(pw)) * nv)[:, None, None]).reshape(-1)
        ind = ind.astype(np.uint16 if len(pos) <= 65535 else np.uint32)
        attrs = {"POSITION": w.accessor(pos.tobytes(), 5126, len(pos), "VEC3", 34962, pos.min(0), pos.max(0))}
        if rgba is not None:
            attrs["COLOR_0"] = w.accessor(np.repeat(rgba, nv, axis=0).astype(u8).tobytes(), 5121, len(pos), "VEC4",
                                          34962, normalized=True)
        prim = {"attributes": attrs, "indices": w.accessor(ind.tobytes(), 5123 if ind.dtype == np.uint16 else 5125,
                                                           len(ind), "SCALAR", 34963), "mode": 4, "material": 0}
        meshes.append({"name": f"Frame_{k:04d}", "primitives": [prim]})
        nodes.append({"name": f"Frame_{k:04d}", "mesh": len(meshes) - 1, "scale": [1.0, 1.0, 1.0] if n == 0 else [0.0, 0.0, 0.0]})
        nodes[0]["children"].append(len(nodes) - 1)
        if animate:                                                  # visible seulement pendant sa propre durée
            if k == 0:                                               # trame à t = 0 : visible dès le départ
                times, outp = [0.0, P.dur[k]], out_first
            else:
                times, outp = [0.0, P.t[k], P.t[k] + P.dur[k]], out_mid
            times = np.array(times, f32)
            tacc = w.accessor(times.tobytes(), 5126, len(times), "SCALAR", mn=[times.min()], mx=[times.max()])
            samplers.append({"input": tacc, "interpolation": "STEP", "output": outp})
            channels.append({"sampler": len(samplers) - 1, "target": {"node": len(nodes) - 1, "path": "scale"}})
        if n % 100 == 99:
            print(f"  trame {n + 1}/{len(P.frames)}", flush=True)
    gltf = {"asset": {"version": "2.0", "generator": "Orbbec Femto Bolt Studio",
                      "extras": {"source": os.path.basename(a.npz), "shape": a.shape, "ratio": a.ratio, "color": a.color,
                                 "frame_step": a.frame_step, "size_mm": round(P.size * 1000, 2)}},
            "scene": 0, "scenes": [{"nodes": [0]}], "nodes": nodes, "meshes": meshes, "materials": [material]}
    if animate:
        gltf["animations"] = [{"name": "OrbbecCloud", "samplers": samplers, "channels": channels}]
    if a.unlit:
        gltf["extensionsUsed"] = ["KHR_materials_unlit"]
    total = w.finish(gltf, out)
    print(f"Animation .glb sauvegardée ({total / 1e6:.1f} Mo, {len(P.frames)} trames) -> {out}")


# ---------------------------------------------------------------------------- sortie .fbx / .blend (via Blender)
def find_blender(custom):
    if custom:
        return custom if (os.path.isfile(custom) or shutil.which(custom)) else None
    found = sorted(glob.glob(r"C:\Program Files\Blender Foundation\Blender*\blender.exe"), reverse=True)
    return found[0] if found else shutil.which("blender")


def run_blender(P, a, out_fbx, out_blend):
    exe = find_blender(a.blender)
    if not exe:
        sys.exit("Erreur : Blender introuvable : utilisez --blender CHEMIN\\blender.exe")
    nums, dfr, keep = blender_schedule(P, a.fps)
    lost = len(P.frames) - len(keep)
    if lost:
        print(f"Avertissement : {lost} trame(s) ignorée(s), trop proche(s) d'une autre à {a.fps} images/s.")
    fr = [P.frames[p] for p in keep]
    tmp = (out_fbx or out_blend) + ".prep.npz"
    np.savez(tmp, pts=np.concatenate([f[1] for f in fr]).astype(np.float32),
             counts=np.array([len(f[1]) for f in fr], dtype=np.int64), frame_no=nums, dur_frames=dfr,
             rgba=np.concatenate([f[2] for f in fr]) if P.has_color else np.zeros((0, 4), np.uint8),
             tv=P.tv, tf=P.tf.astype(np.int64), size=np.float64(P.size), tint=np.array(P.tint, dtype=np.float64),
             fps=np.int32(a.fps), target=np.array(a.target))
    cmd = [exe, "--background", "--factory-startup", "--python-exit-code", "1", "--python",
           os.path.join(HERE, "cloud_scene_bpy.py"), "--", tmp]
    if out_fbx:
        cmd += ["--fbx", out_fbx]
    if out_blend:
        cmd += ["--blend", out_blend]
    print(" ".join(cmd), flush=True)
    try:
        rc = subprocess.call(cmd)
    finally:
        if os.path.isfile(tmp):
            os.remove(tmp)
    if rc != 0:
        sys.exit(f"Erreur : Blender a terminé avec le code {rc} (voir les messages ci-dessus).")


# ---------------------------------------------------------------------------- hauteur de caméra
def resolve_camera_height(a):
    """Priorité : --camera-height explicite > squelette du même .bag > point le plus bas (sol approximatif)."""
    if a.camera_height is not None:
        print(f"Hauteur de caméra : {a.camera_height:.3f} m (--camera-height)")
        return
    if a.ground in ("lowest", "none") or a.no_auto_height:
        return
    r = find_camera_height(a.npz, os.path.join(find_projets(), "captures", "npx"))
    if r is None:
        print("Hauteur de caméra : introuvable (aucun squelette du même .bag avec un sol détecté) -> sol = point le plus bas. "
              "Faux si les pieds sortent du cadre : passez --camera-height.")
        return
    a.camera_height = round(r.height_m, 3)
    print(f"Hauteur de caméra : {a.camera_height:.3f} m ({r.method}, {os.path.basename(r.source)})")
    if r.tilt_deg > 20:
        print(f"  Attention : caméra inclinée d'environ {r.tilt_deg:.0f}° ; le nuage est posé comme si elle était de niveau.")


# ---------------------------------------------------------------------------- programme
def main():
    ap = argparse.ArgumentParser(description="Nuage de points (.npz v2) -> animation 3D de cubes / sphères (.glb / .fbx / .blend)")
    ap.add_argument("npz")
    ap.add_argument("--glb", action="store_true", help="Écrire un .glb (défaut si aucun format n'est demandé)")
    ap.add_argument("--fbx", action="store_true", help="Écrire un .fbx (nécessite Blender)")
    ap.add_argument("--blend", action="store_true", help="Écrire un .blend (nécessite Blender)")
    ap.add_argument("--blender", default=None, help="Chemin de blender.exe (.fbx / .blend)")
    ap.add_argument("--fps", type=int, default=30, help=".fbx / .blend : images par seconde de la scène (30 = cadence de la caméra)")
    ap.add_argument("--target", choices=["generic", "unity", "unreal", "touchdesigner"], default="generic",
                    help=".fbx : préréglage d'échelle selon le logiciel cible")
    ap.add_argument("--shape", choices=["cube", "sphere"], default="cube")
    ap.add_argument("--size", type=float, default=0.0,
                    help="Côté du cube / diamètre de la sphère (mm) ; 0 = automatique selon la densité")
    ap.add_argument("--detail", type=int, choices=[0, 1, 2], default=0, help="Sphère : 0 = 12 sommets, 1 = 42, 2 = 162")
    ap.add_argument("--ratio", type=float, default=0.25,
                    help="Part des points conservée, 0 < r <= 1 (approximatif : décimation par voxels plus gros)")
    ap.add_argument("--frame-step", type=int, default=1, help="Garder 1 trame sur N")
    ap.add_argument("--color", choices=["mono", "gray-depth", "gray-height", "rgb"], default="mono",
                    help="mono = une couleur ; gris selon la profondeur ou la hauteur ; rgb = couleurs du .bag (si présentes)")
    ap.add_argument("--tint", default="#e6e6e6", help="Couleur du mode mono (#RRGGBB)")
    ap.add_argument("--unlit", action="store_true", help=".glb : matériau sans éclairage (KHR_materials_unlit)")
    ap.add_argument("--center", choices=["xz", "none"], default="xz", help="xz = recentre le sujet ; none = garde la caméra à l'origine")
    ap.add_argument("--ground", choices=["auto", "lowest", "camera", "none"], default="auto",
                    help="Sol à Y = 0 : lowest = point le plus bas de la séquence ; camera = hauteur de caméra connue ; "
                         "auto = camera si --camera-height donnée, sinon lowest")
    ap.add_argument("--camera-height", type=float, default=None, help="Hauteur de l'objectif au-dessus du sol (m)")
    ap.add_argument("--no-auto-height", action="store_true",
                    help="Ne pas chercher la hauteur de caméra dans le .npz squelette du même .bag")
    ap.add_argument("--keep-empty", action="store_true", help="Conserver le temps mort (trames vides) au début et à la fin")
    ap.add_argument("--max-mb", type=float, default=800.0, help="Refuse d'écrire un fichier estimé plus gros (Mo)")
    ap.add_argument("--dry-run", action="store_true", help="Estimer la taille sans écrire")
    a = ap.parse_args()

    if not os.path.isfile(a.npz):
        sys.exit(f"Erreur : fichier introuvable -> {a.npz}")
    if not 0.0 < a.ratio <= 1.0 or a.frame_step < 1 or a.fps < 1:
        sys.exit("Erreur : --ratio doit être dans ]0 ; 1], --frame-step >= 1 et --fps >= 1.")
    if not (a.glb or a.fbx or a.blend):
        a.glb = True

    resolve_camera_height(a)
    P = prepare(a)
    n_pts = np.array([len(f[1]) for f in P.frames])
    nums = blender_schedule(P, a.fps)[0] if (a.fbx or a.blend) else None
    est_glb, est_fbx = estimate_mb(P, a, nums)
    nv, nf = len(P.tv), len(P.tf)
    print(f"Trames : {len(P.frames)} avec points sur {P.n_idx} ({P.t[-1] + P.dur[-1]:.2f} s) | points/trame : moy {n_pts.mean():.0f}, "
          f"max {n_pts.max()} ({n_pts.sum() / max(P.n_raw, 1) * 100:.0f} % des points d'origine)")
    print(f"Objet : {a.shape} ({nv} sommets, {nf} triangles), taille {P.size * 1000:.1f} mm | triangles/trame moy "
          f"{n_pts.mean() * nf:.0f}, total {int(n_pts.sum() * nf)}")
    wanted = [(a.glb, ".glb", est_glb), (a.fbx, ".fbx", est_fbx)]
    print("Taille estimée : " + " | ".join(f"{n} ≈ {mb:.0f} Mo" for _, n, mb in [(0, ".glb", est_glb), (0, ".fbx", est_fbx)])
          + "  (le .fbx est plus lourd : normales et couleurs écrites par sommet de face)")
    worst = max([mb for on, _, mb in wanted if on] or [0.0])
    if worst > a.max_mb:
        sys.exit(f"Erreur : taille estimée {worst:.0f} Mo > {a.max_mb:.0f} Mo. Réduisez --ratio, augmentez --frame-step, "
                 f"ou choisissez un cube (moins de sommets que la sphère).")
    if a.dry_run:
        print("Estimation seulement : aucun fichier écrit.")
        return

    tag = {"mono": "mono", "gray-depth": "gris-prof", "gray-height": "gris-haut", "rgb": "rgb"}[a.color]
    name = (f"{os.path.splitext(os.path.basename(a.npz))[0]}_{a.shape}{P.size * 1000:.0f}mm_r{int(round(a.ratio * 100))}_{tag}"
            + ("_unlit" if (a.unlit and a.glb) else "") + (f"_s{a.frame_step}" if a.frame_step > 1 else ""))
    proj = find_projets()
    if a.glb:
        out = os.path.join(proj, "exports", "glb", name + ".glb")
        os.makedirs(os.path.dirname(out), exist_ok=True)
        write_glb(P, a, out)
    if a.fbx or a.blend:
        out_fbx = os.path.join(proj, "exports", "fbx", name + (f"_{a.target}" if a.target != "generic" else "") + ".fbx") if a.fbx else None
        out_blend = os.path.join(proj, "exports", "blend", name + ".blend") if a.blend else None
        for p in (out_fbx, out_blend):
            if p:
                os.makedirs(os.path.dirname(p), exist_ok=True)
        run_blender(P, a, out_fbx, out_blend)
        for p in (out_fbx, out_blend):
            if p and os.path.isfile(p):
                print(f"Export sauvegardé ({os.path.getsize(p) / 1e6:.1f} Mo) -> {p}")


if __name__ == "__main__":
    main()
