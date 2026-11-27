# -*- coding: utf-8 -*-
"""
bag_scan.py
-----------
Structure d'un .bag ROSBAG V2.0 pour l'export : connexions brutes (réécrites telles quelles), chunks avec
leur plage de temps (index CHUNK_INFO) et lecture d'un chunk à la demande. Rien n'est décompressé ici.

Types de flux Orbbec (comme orbbec_core.bag_reader) :  1 = IR,  2 = COLOR,  3 = DEPTH.
(L'ancien orbbec_trim_bag.py les classait dans l'ordre color / depth / ir : c'était faux.)
"""

import re
import struct
from dataclasses import dataclass
from pathlib import Path

from .bag_io import (OP_CHUNK, OP_CHUNK_INFO, OP_CONNECTION, decompress_chunk, parse_header_fields,
                     rostime_to_ns)

KIND_BY_TYPE = {1: "ir", 2: "color", 3: "depth"}
_RE_TYPE = re.compile(r"(?:frameType|streamProfileType)_(\d+)", re.I)


def classify_stream(topic: str, msg_type: str = "") -> str | None:
    """Flux Orbbec (color, depth, ir) d'un topic de trames ou de profil ; None pour le reste."""
    m = _RE_TYPE.search(topic)
    if m:
        return KIND_BY_TYPE.get(int(m.group(1)))
    t = topic.lower()
    if "depth" in t:
        return "depth"
    if "color" in t or "rgb" in t:
        return "color"
    if "infra" in t or t.endswith("/ir") or "/ir_" in t:
        return "ir"
    return None


def is_video_topic(topic: str, msg_type: str) -> bool:
    t = topic.lower()
    m = msg_type.lower()
    if any(k in t for k in ("deviceinfo", "streamprofile", "property", "camera_info", "extrinsic")):
        return False
    if "image" in m or any(k in t for k in ("color", "depth", "ir", "infra", "frame")):
        return True
    return False


@dataclass
class Chunk:
    offset: int                       # position de l'enregistrement CHUNK (clé de l'index)
    data_off: int
    dlen: int
    comp: str
    start_ns: int | None = None       # plage de temps issue de CHUNK_INFO (None si pas d'index)
    end_ns: int | None = None
    conns: dict[int, int] | None = None   # connexion -> nombre de messages


@dataclass
class BagScan:
    path: Path
    connections: dict      # cid -> (en-tête brut, données brutes, topic, type)
    chunks: list

    def read_chunk(self, ch: Chunk) -> bytes:
        with open(self.path, "rb") as f:
            f.seek(ch.data_off)
            return decompress_chunk(f.read(ch.dlen), ch.comp)

    def t_end_ns(self) -> int | None:
        ends = [c.end_ns for c in self.chunks if c.end_ns is not None]
        return max(ends) if ends else None

    @property
    def indexed(self) -> bool:
        return bool(self.chunks) and all(c.start_ns is not None for c in self.chunks)


def scan_bag(path) -> BagScan:
    p = Path(path)
    connections: dict = {}
    chunks: list[Chunk] = []
    infos: dict[int, tuple] = {}
    with open(p, "rb") as f:
        magic = f.readline()
        if not magic.startswith(b"#ROSBAG V2.0"):
            raise ValueError(f"Format non reconnu : {magic!r}")
        while True:
            rh = f.read(4)
            if len(rh) < 4:
                break
            hl = struct.unpack("<I", rh)[0]
            hdr_bytes = f.read(hl)
            rd = f.read(4)
            if len(hdr_bytes) < hl or len(rd) < 4:
                break
            dl = struct.unpack("<I", rd)[0]
            hdr = parse_header_fields(hdr_bytes)
            op = hdr.get(b"op", b"\x00")[0]
            data_off = f.tell()
            if op == OP_CHUNK:
                comp = hdr.get(b"compression", b"none").decode("utf-8", errors="ignore")
                chunks.append(Chunk(offset=data_off - 8 - hl, data_off=data_off, dlen=dl, comp=comp))
                f.seek(dl, 1)
            elif op == OP_CONNECTION:
                cid = struct.unpack("<I", hdr[b"conn"])[0]
                topic = hdr.get(b"topic", b"").decode("utf-8", errors="ignore")
                dbytes = f.read(dl)
                mtype = parse_header_fields(dbytes).get(b"type", b"").decode("utf-8", errors="ignore")
                connections[cid] = (hdr_bytes, dbytes, topic, mtype)
            elif op == OP_CHUNK_INFO and b"chunk_pos" in hdr:
                pos = struct.unpack("<Q", hdr[b"chunk_pos"])[0]
                body = f.read(dl)
                conns = {}
                for i in range(0, len(body) - 7, 8):
                    cid, cnt = struct.unpack_from("<II", body, i)
                    conns[cid] = conns.get(cid, 0) + cnt
                infos[pos] = (rostime_to_ns(hdr[b"start_time"]), rostime_to_ns(hdr[b"end_time"]), conns)
            else:
                f.seek(dl, 1)
    if not chunks:
        raise ValueError("Aucun chunk de données dans ce .bag")
    for ch in chunks:
        if ch.offset in infos:
            ch.start_ns, ch.end_ns, ch.conns = infos[ch.offset]
    return BagScan(path=p, connections=connections, chunks=chunks)
