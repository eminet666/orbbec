# -*- coding: utf-8 -*-
"""
bag_profile.py
--------------
Mise à jour des profils de flux (/cam/streamProfileType_N) quand l'export change l'échelle ou le FPS.

Le profil stocke largeur / hauteur / FPS en uint16 (<HHH), suivis des intrinsèques fx, fy, cx, cy (float32) :
c'est le format lu par orbbec_core.bag_reader. L'ancien patch cherchait des uint32 : il ne trouvait jamais rien,
et un .bag réduit gardait donc l'ancienne résolution et les anciennes intrinsèques dans son profil.
Ici : largeur/hauteur/FPS sont corrigés et fx, fy, cx, cy suivent le rapport d'échelle réellement appliqué aux
images (mêmes dimensions paires que resize_image_payload). Si le format n'est pas reconnu : repli sur l'ancien patch.
"""

import struct

from .bag_resize import patch_stream_profile_payload


def scale_profile_payload(payload: bytes, scale: float, target_fps: float | None) -> bytes:
    if abs(scale - 1.0) < 1e-4 and target_fps is None:
        return payload
    try:
        pos = 12                                              # seq + stamp
        pos += 4 + struct.unpack_from("<I", payload, pos)[0]  # frame_id
        stype = payload[pos]
        pos += 2 + 36 + 12                                    # type, format, rotation (9 f4), translation (3 f4)
        w, h, fps = struct.unpack_from("<HHH", payload, pos)
        k_pos = pos + 6
        k = struct.unpack_from("<4f", payload, k_pos)
        ok = stype < 16 and 16 <= w <= 8192 and 16 <= h <= 8192 and 1 <= fps <= 240 and len(payload) >= k_pos + 48
    except (struct.error, IndexError):
        ok = False
    if not ok:
        return patch_stream_profile_payload(payload, scale, target_fps)

    nw, nh = w, h
    if abs(scale - 1.0) >= 1e-4:
        nw = max(16, int(round(w * scale)) & ~1)
        nh = max(16, int(round(h * scale)) & ~1)
    nfps = int(round(target_fps)) if (target_fps and target_fps < fps) else fps
    rx, ry = nw / w, nh / h
    buf = bytearray(payload)
    struct.pack_into("<HHH", buf, pos, nw, nh, nfps)
    struct.pack_into("<4f", buf, k_pos, k[0] * rx, k[1] * ry, k[2] * rx, k[3] * ry)
    return bytes(buf)
