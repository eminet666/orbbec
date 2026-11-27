# -*- coding: utf-8 -*-
"""
bag_io.py
---------
Primitives ROSBAG V2.0 : champs d'en-tête, enregistrements, temps ROS, compression des chunks.
Code repris à l'identique de l'ancien orbbec_trim_bag.py (paramètres LZ4 calés sur OrbbecSDK.dll).
"""

import bz2
import struct

try:
    import lz4.frame as lz4_frame
    HAS_LZ4 = True
except ImportError:
    lz4_frame = None
    HAS_LZ4 = False


# Plafond standard ROS1 / OrbbecSDK.dll (768 Ko) pour éviter STATUS_HEAP_CORRUPTION (0xC0000374)
MAX_CHUNK_UNCOMPRESSED = 768 * 1024
BAG_HEADER_PADDED_SIZE = 4096

# OpCodes ROSBAG V2.0
OP_MSG_DATA = 0x02
OP_BAG_HEADER = 0x03
OP_INDEX_DATA = 0x04
OP_CHUNK = 0x05
OP_CHUNK_INFO = 0x06
OP_CONNECTION = 0x07



def parse_header_fields(buf: bytes) -> dict[bytes, bytes]:
    fields: dict[bytes, bytes] = {}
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


def pack_header_fields(fields: dict[str | bytes, str | bytes]) -> bytes:
    out = bytearray()
    for k, v in fields.items():
        kb = k.encode("utf-8") if isinstance(k, str) else k
        vb = v.encode("utf-8") if isinstance(v, str) else v
        entry = kb + b"=" + vb
        out += struct.pack("<I", len(entry)) + entry
    return bytes(out)


def write_record(f, header_bytes: bytes, data_bytes: bytes) -> None:
    f.write(struct.pack("<I", len(header_bytes)))
    f.write(header_bytes)
    f.write(struct.pack("<I", len(data_bytes)))
    f.write(data_bytes)


def ns_to_rostime(ns: int) -> bytes:
    sec = int(ns // 1_000_000_000)
    nsec = int(ns % 1_000_000_000)
    return struct.pack("<II", sec, nsec)


def rostime_to_ns(raw8: bytes) -> int:
    sec, nsec = struct.unpack("<II", raw8)
    return sec * 1_000_000_000 + nsec


def compress_chunk(raw_data: bytes, compression: str) -> tuple[bytes, str]:
    comp = (compression or "lz4").lower()
    if comp == "lz4":
        if HAS_LZ4:
            # Paramètres de trame LZ4 strictement compatibles avec OrbbecSDK.dll
            c = lz4_frame.compress(
                raw_data,
                block_size=lz4_frame.BLOCKSIZE_MAX64KB,
                block_linked=False,
                content_checksum=True,
                block_checksum=False,
                store_size=False,
            )
            return c, "lz4"
        print("[Info] Module 'lz4' absent (pip install lz4) -> repli sur compression bz2.")
        comp = "bz2"
    if comp == "bz2":
        return bz2.compress(raw_data, compresslevel=3), "bz2"
    return raw_data, "none"


def decompress_chunk(comp_data: bytes, comp_type: str) -> bytes:
    c = (comp_type or "none").lower()
    if c == "lz4":
        if not HAS_LZ4:
            raise RuntimeError("Le module Python 'lz4' est requis pour lire ce .bag (pip install lz4).")
        return lz4_frame.decompress(comp_data)
    if c == "bz2":
        return bz2.decompress(comp_data)
    return comp_data


def iter_chunk_messages(raw: bytes):
    """Itère (t_ns, conn_id, payload) sur les messages d'un chunk décompressé."""
    pos, n = 0, len(raw)
    while pos + 8 <= n:
        hl = struct.unpack_from("<I", raw, pos)[0]
        pos += 4
        ih = parse_header_fields(raw[pos:pos + hl])
        pos += hl
        dl = struct.unpack_from("<I", raw, pos)[0]
        pos += 4
        if ih.get(b"op", b"\x00")[0] == OP_MSG_DATA:
            yield rostime_to_ns(ih[b"time"]), struct.unpack("<I", ih[b"conn"])[0], raw[pos:pos + dl]
        pos += dl
