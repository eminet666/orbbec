# -*- coding: utf-8 -*-
"""
bag_resize.py
-------------
Redimensionnement des messages sensor_msgs/Image Orbbec (champs étendus préservés) et mise à jour
des profils de flux (largeur, hauteur, FPS). Code repris à l'identique de l'ancien orbbec_trim_bag.py.
"""

import struct

import cv2
import numpy as np


def resize_image_payload(payload: bytes, scale: float, stream_kind: str) -> bytes:
    """Redimensionne un message sensor_msgs/Image en préservant les champs étendus Orbbec."""
    if abs(scale - 1.0) < 1e-4 or len(payload) < 36:
        return payload

    try:
        fid_len = struct.unpack_from("<I", payload, 12)[0]
        off = 16 + fid_len
        if off + 12 > len(payload):
            return payload

        height, width, enc_len = struct.unpack_from("<III", payload, off)
        off += 12
        encoding = payload[off : off + enc_len].decode("utf-8", errors="ignore").lower()
        off += enc_len

        if off + 9 > len(payload):
            return payload

        is_big = payload[off]
        step, data_len = struct.unpack_from("<II", payload, off + 1)
        data_start = off + 9
        data_end = data_start + data_len
        if data_end > len(payload) or width <= 0 or height <= 0:
            return payload

        raw_img = payload[data_start:data_end]
        trailer = payload[data_end:]
        new_w = max(16, int(round(width * scale)) & ~1)
        new_h = max(16, int(round(height * scale)) & ~1)

        if "mjpg" in encoding or "jpeg" in encoding or (0 < data_len < height * width):
            arr = np.frombuffer(raw_img, dtype=np.uint8)
            bgr = cv2.imdecode(arr, cv2.IMREAD_COLOR)
            if bgr is None:
                return payload
            resized = cv2.resize(bgr, (new_w, new_h), interpolation=cv2.INTER_AREA)
            ok, enc_buf = cv2.imencode(".jpg", resized, [int(cv2.IMWRITE_JPEG_QUALITY), 88])
            if not ok:
                return payload
            new_raw = enc_buf.tobytes()
            new_step = new_w * 3

        elif "16uc1" in encoding or "mono16" in encoding or stream_kind == "depth":
            expected = height * step
            if len(raw_img) < expected or step < width * 2:
                return payload
            mat = np.frombuffer(raw_img[:expected], dtype=np.uint16).reshape((height, step // 2))[:, :width]
            resized = cv2.resize(mat, (new_w, new_h), interpolation=cv2.INTER_NEAREST)
            new_raw = resized.tobytes()
            new_step = new_w * 2

        elif "rgb8" in encoding or "bgr8" in encoding:
            expected = height * step
            if len(raw_img) < expected or step < width * 3:
                return payload
            mat = (
                np.frombuffer(raw_img[:expected], dtype=np.uint8)
                .reshape((height, step))[:, : width * 3]
                .reshape((height, width, 3))
            )
            resized = cv2.resize(mat, (new_w, new_h), interpolation=cv2.INTER_AREA)
            new_raw = resized.tobytes()
            new_step = new_w * 3

        elif "rgba8" in encoding or "bgra8" in encoding:
            expected = height * step
            if len(raw_img) < expected or step < width * 4:
                return payload
            mat = (
                np.frombuffer(raw_img[:expected], dtype=np.uint8)
                .reshape((height, step))[:, : width * 4]
                .reshape((height, width, 4))
            )
            resized = cv2.resize(mat, (new_w, new_h), interpolation=cv2.INTER_AREA)
            new_raw = resized.tobytes()
            new_step = new_w * 4

        elif "mono8" in encoding or "8uc1" in encoding:
            expected = height * step
            if len(raw_img) < expected or step < width:
                return payload
            mat = np.frombuffer(raw_img[:expected], dtype=np.uint8).reshape((height, step))[:, :width]
            resized = cv2.resize(mat, (new_w, new_h), interpolation=cv2.INTER_AREA)
            new_raw = resized.tobytes()
            new_step = new_w

        else:
            return payload

        new_payload = bytearray()
        new_payload += payload[: 16 + fid_len]
        new_payload += struct.pack("<III", new_h, new_w, enc_len)
        new_payload += payload[16 + fid_len + 12 : 16 + fid_len + 12 + enc_len]
        new_payload += struct.pack("<BII", is_big, new_step, len(new_raw))
        new_payload += new_raw
        new_payload += trailer
        return bytes(new_payload)
    except Exception:
        return payload


def patch_stream_profile_payload(payload: bytes, scale: float, target_fps: float | None) -> bytes:
    """Met à jour largeur, hauteur et FPS dans les messages OBStreamProfileInfo d'Orbbec."""
    if abs(scale - 1.0) < 1e-4 and target_fps is None:
        return payload

    buf = bytearray(payload)
    known_res = {
        (3840, 2160),
        (2560, 1440),
        (1920, 1080),
        (1280, 960),
        (1280, 720),
        (1024, 1024),
        (848, 480),
        (640, 576),
        (640, 480),
        (512, 512),
        (320, 288),
        (320, 240),
    }
    for off in range(0, len(buf) - 12, 4):
        w, h, fps = struct.unpack_from("<III", buf, off)
        if (w, h) in known_res and 1 <= fps <= 120:
            nw = max(16, int(round(w * scale)) & ~1) if abs(scale - 1.0) >= 1e-4 else w
            nh = max(16, int(round(h * scale)) & ~1) if abs(scale - 1.0) >= 1e-4 else h
            nfps = int(round(target_fps)) if (target_fps and target_fps < fps) else fps
            struct.pack_into("<III", buf, off, nw, nh, nfps)
            break
    return bytes(buf)
