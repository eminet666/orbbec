"""Lecture bas niveau des en-têtes ROSBAG v2 Orbbec (repris de l'ancien Studio)."""
import struct

try:
    import lz4.frame as _lz4_frame
    _HAS_LZ4 = True
except ImportError:
    _lz4_frame = None
    _HAS_LZ4 = False

import bz2 as _bz2
from collections import defaultdict as _defaultdict

_OP_MSG_DATA = 0x02
_OP_BAG_HEADER = 0x03
_OP_CHUNK = 0x05
_OP_CHUNK_INFO = 0x06
_OP_CONNECTION = 0x07


def _parse_rosbag_fields(buf: bytes) -> dict:
    fields = {}
    pos = 0
    n = len(buf)
    while pos + 4 <= n:
        flen = struct.unpack_from("<I", buf, pos)[0]
        pos += 4
        if pos + flen > n:
            break
        item = buf[pos : pos + flen]
        pos += flen
        eq = item.find(b"=")
        if eq > 0:
            fields[item[:eq]] = item[eq + 1 :]
    return fields


def _classify_bag_stream(topic: str, msg_type: str = "") -> str | None:
    t = topic.lower()
    m = msg_type.lower()
    if any(k in t for k in ("deviceinfo", "streamprofile", "property", "camera_info", "extrinsic")):
        return None
    if "depth" in t or "streamprofiletype_1" in t or "frametype_1" in t or "sensor_1" in t:
        return "depth"
    if "color" in t or "rgb" in t or "streamprofiletype_2" in t or "frametype_2" in t or "sensor_2" in t:
        return "color"
    if "ir" in t or "infra" in t or "streamprofiletype_3" in t or "frametype_3" in t or "sensor_3" in t:
        return "ir"
    if "image" in m and ("sensor_msgs" in m or "orbbec" in m):
        return "color"
    return None


def _extract_image_resolution(payload: bytes) -> tuple[int, int] | None:
    """Extrait (width, height) depuis la charge utile ROS sensor_msgs/Image."""
    if len(payload) < 28:
        return None
    try:
        fid_len = struct.unpack_from("<I", payload, 12)[0]
        off = 16 + fid_len
        if off + 8 > len(payload):
            return None
        height, width = struct.unpack_from("<II", payload, off)
        if 16 <= width <= 8192 and 16 <= height <= 8192:
            return int(width), int(height)
    except Exception:
        pass
    return None


def _scan_raw_chunk_resolutions(blob: bytes, resolutions: dict[str, tuple[int, int]]):
    """Recherche les signatures sensor_msgs/Image (height, width, encoding) même dans un flux roslz4."""
    enc_signatures = [
        (b"mjpeg", "color"),
        (b"rgb8", "color"),
        (b"yuyv", "color"),
        (b"bgr8", "color"),
        (b"16uc1", "depth"),
        (b"mono16", "depth"),
        (b"mono8", "ir"),
        (b"8uc1", "ir"),
    ]
    for enc_bytes, kind in enc_signatures:
        if kind in resolutions:
            continue
        pat = struct.pack("<I", len(enc_bytes)) + enc_bytes
        idx = blob.find(pat)
        while idx >= 8:
            h, w = struct.unpack_from("<II", blob, idx - 8)
            if 16 <= w <= 8192 and 16 <= h <= 8192:
                resolutions[kind] = (int(w), int(h))
                break
            idx = blob.find(pat, idx + 1)


