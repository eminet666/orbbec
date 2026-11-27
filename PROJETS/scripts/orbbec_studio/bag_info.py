"""Résumé d'un .bag : taille, durée, compression, flux, résolutions, fps."""
import os
import struct

from .bag_rosbag import (_HAS_LZ4, _OP_BAG_HEADER, _OP_CHUNK, _OP_CHUNK_INFO, _OP_CONNECTION, _OP_MSG_DATA,
                         _bz2, _classify_bag_stream, _defaultdict, _extract_image_resolution, _lz4_frame,
                         _parse_rosbag_fields, _scan_raw_chunk_resolutions)


def inspect_bag_metadata(bag_path: str) -> dict:
    """
    Inspecte un fichier .bag ROSBAG V2.0 Orbbec :
    - Taille (Mo), durée (s), compression (LZ4 / BZ2 / Non compressé)
    - Flux RVB, Depth (et IR) avec résolution (LxH) et cadence (fps)
    """
    info = {
        "exists": False,
        "size_mb": 0.0,
        "duration": 0.0,
        "streams": {},
        "compression": "Inconnue",
        "summary": "Aucun fichier .bag sélectionné",
    }
    if not bag_path or not os.path.isfile(bag_path):
        return info

    info["exists"] = True
    info["size_mb"] = os.path.getsize(bag_path) / (1024.0 * 1024.0)
    fname = os.path.basename(bag_path)

    try:
        connections: dict[int, dict] = {}
        msg_counts: dict[int, int] = _defaultdict(int)
        resolutions: dict[str, tuple[int, int]] = {}
        min_ns: int | None = None
        max_ns: int | None = None
        comp_label = "Non compressé"

        with open(bag_path, "rb") as f:
            magic = f.readline(64)
            if not magic.startswith(b"#ROSBAG V2.0"):
                info["summary"] = f"{fname}  |  {info['size_mb']:.1f} Mo  |  Format non ROSBAG V2.0"
                return info

            index_pos = 0
            hlen_raw = f.read(4)
            if len(hlen_raw) == 4:
                hlen = struct.unpack("<I", hlen_raw)[0]
                hfields = _parse_rosbag_fields(f.read(hlen))
                dlen = struct.unpack("<I", f.read(4))[0]
                f.seek(dlen, os.SEEK_CUR)
                if hfields.get(b"op") == bytes([_OP_BAG_HEADER]) and b"index_pos" in hfields:
                    index_pos = struct.unpack("<Q", hfields[b"index_pos"])[0]

            first_chunk_offset = f.tell()
            indexed_ok = False

            # 1. Lecture rapide de l'index en fin de fichier (CONNECTION + CHUNK_INFO)
            if index_pos > first_chunk_offset:
                f.seek(index_pos)
                while True:
                    rh = f.read(4)
                    if len(rh) < 4:
                        break
                    hl = struct.unpack("<I", rh)[0]
                    hb = f.read(hl)
                    rd = f.read(4)
                    if len(rd) < 4:
                        break
                    dl = struct.unpack("<I", rd)[0]
                    hf = _parse_rosbag_fields(hb)
                    op = hf.get(b"op", b"\x00")[0]

                    if op == _OP_CONNECTION:
                        cid = struct.unpack("<I", hf[b"conn"])[0]
                        topic = hf.get(b"topic", b"").decode("utf-8", errors="ignore")
                        df = _parse_rosbag_fields(f.read(dl))
                        mtype = df.get(b"type", b"").decode("utf-8", errors="ignore")
                        connections[cid] = {"topic": topic, "type": mtype}
                    elif op == _OP_CHUNK_INFO:
                        s_sec, s_nsec = struct.unpack("<II", hf[b"start_time"])
                        e_sec, e_nsec = struct.unpack("<II", hf[b"end_time"])
                        t0 = s_sec * 1_000_000_000 + s_nsec
                        t1 = e_sec * 1_000_000_000 + e_nsec
                        if min_ns is None or t0 < min_ns:
                            min_ns = t0
                        if max_ns is None or t1 > max_ns:
                            max_ns = t1
                        db = f.read(dl)
                        cnt = struct.unpack("<I", hf[b"count"])[0]
                        for idx_i in range(cnt):
                            off_i = idx_i * 8
                            if off_i + 8 <= len(db):
                                cid, mcnt = struct.unpack_from("<II", db, off_i)
                                msg_counts[cid] += mcnt
                        indexed_ok = True
                    else:
                        f.seek(dl, os.SEEK_CUR)

            # 2. Scan des chunks pour extraire les résolutions (width x height) des flux vidéo
            target_kinds = set()
            if indexed_ok:
                for cid, cinfo in connections.items():
                    k = _classify_bag_stream(cinfo["topic"], cinfo["type"])
                    if k and msg_counts.get(cid, 0) > 0:
                        target_kinds.add(k)

            f.seek(first_chunk_offset)
            chunks_scanned = 0
            while True:
                if indexed_ok and target_kinds and target_kinds.issubset(resolutions.keys()):
                    break
                if indexed_ok and chunks_scanned >= 16:
                    break

                rh = f.read(4)
                if len(rh) < 4:
                    break
                hl = struct.unpack("<I", rh)[0]
                hb = f.read(hl)
                rd = f.read(4)
                if len(rd) < 4:
                    break
                dl = struct.unpack("<I", rd)[0]
                hf = _parse_rosbag_fields(hb)
                op = hf.get(b"op", b"\x00")[0]

                if op == _OP_CONNECTION and not indexed_ok:
                    cid = struct.unpack("<I", hf[b"conn"])[0]
                    topic = hf.get(b"topic", b"").decode("utf-8", errors="ignore")
                    df = _parse_rosbag_fields(f.read(dl))
                    mtype = df.get(b"type", b"").decode("utf-8", errors="ignore")
                    connections[cid] = {"topic": topic, "type": mtype}
                elif op == _OP_CHUNK:
                    chunks_scanned += 1
                    comp = hf.get(b"compression", b"none").decode("utf-8", errors="ignore").lower()
                    if comp == "lz4":
                        comp_label = "LZ4"
                    elif comp == "bz2":
                        comp_label = "BZ2"

                    comp_bytes = f.read(dl)
                    raw_chunk = None
                    if comp == "none":
                        raw_chunk = comp_bytes
                    elif comp == "lz4" and _HAS_LZ4:
                        try:
                            raw_chunk = _lz4_frame.decompress(comp_bytes)
                        except Exception:
                            raw_chunk = None
                    elif comp == "bz2":
                        try:
                            raw_chunk = _bz2.decompress(comp_bytes)
                        except Exception:
                            raw_chunk = None

                    if raw_chunk:
                        pos = 0
                        n_raw = len(raw_chunk)
                        while pos + 8 <= n_raw:
                            ih_len = struct.unpack_from("<I", raw_chunk, pos)[0]
                            pos += 4
                            ih = _parse_rosbag_fields(raw_chunk[pos : pos + ih_len])
                            pos += ih_len
                            id_len = struct.unpack_from("<I", raw_chunk, pos)[0]
                            pos += 4
                            id_bytes = raw_chunk[pos : pos + id_len]
                            pos += id_len
                            iop = ih.get(b"op", b"\x00")[0]

                            if iop == _OP_CONNECTION:
                                cid = struct.unpack("<I", ih[b"conn"])[0]
                                if cid not in connections:
                                    topic = ih.get(b"topic", b"").decode("utf-8", errors="ignore")
                                    df = _parse_rosbag_fields(id_bytes)
                                    mtype = df.get(b"type", b"").decode("utf-8", errors="ignore")
                                    connections[cid] = {"topic": topic, "type": mtype}
                            elif iop == _OP_MSG_DATA:
                                cid = struct.unpack("<I", ih[b"conn"])[0]
                                if not indexed_ok:
                                    msg_counts[cid] += 1
                                    s_sec, s_nsec = struct.unpack("<II", ih[b"time"])
                                    tns = s_sec * 1_000_000_000 + s_nsec
                                    if min_ns is None or tns < min_ns:
                                        min_ns = tns
                                    if max_ns is None or tns > max_ns:
                                        max_ns = tns
                                cinfo = connections.get(cid)
                                if cinfo:
                                    kind = _classify_bag_stream(cinfo["topic"], cinfo["type"])
                                    if kind and kind not in resolutions:
                                        res = _extract_image_resolution(id_bytes)
                                        if res:
                                            resolutions[kind] = res
                    else:
                        _scan_raw_chunk_resolutions(comp_bytes, resolutions)
                elif op == _OP_MSG_DATA and not indexed_ok:
                    cid = struct.unpack("<I", hf[b"conn"])[0]
                    msg_counts[cid] += 1
                    s_sec, s_nsec = struct.unpack("<II", hf[b"time"])
                    tns = s_sec * 1_000_000_000 + s_nsec
                    if min_ns is None or tns < min_ns:
                        min_ns = tns
                    if max_ns is None or tns > max_ns:
                        max_ns = tns
                    cinfo = connections.get(cid)
                    if cinfo:
                        kind = _classify_bag_stream(cinfo["topic"], cinfo["type"])
                        if kind and kind not in resolutions:
                            res = _extract_image_resolution(f.read(dl))
                            if res:
                                resolutions[kind] = res
                        else:
                            f.seek(dl, os.SEEK_CUR)
                    else:
                        f.seek(dl, os.SEEK_CUR)
                else:
                    f.seek(dl, os.SEEK_CUR)

        duration = ((max_ns - min_ns) / 1e9) if (min_ns is not None and max_ns is not None and max_ns > min_ns) else 0.0
        info["duration"] = duration
        info["compression"] = comp_label

        counts_by_kind: dict[str, int] = _defaultdict(int)
        for cid, cinfo in connections.items():
            kind = _classify_bag_stream(cinfo["topic"], cinfo["type"])
            if kind:
                counts_by_kind[kind] += msg_counts.get(cid, 0)

        stream_parts = []
        for kind, label in (("color", "RVB"), ("depth", "Depth"), ("ir", "IR")):
            cnt = counts_by_kind.get(kind, 0)
            if cnt > 0 or kind in resolutions:
                fps = (cnt / duration) if (duration > 0 and cnt > 0) else 0.0
                res_tuple = resolutions.get(kind)
                info["streams"][kind] = {"count": cnt, "fps": fps, "resolution": res_tuple}

                details = []
                if res_tuple:
                    details.append(f"{res_tuple[0]}x{res_tuple[1]}")
                if fps > 0:
                    details.append(f"{fps:.0f} fps" if abs(fps - round(fps)) < 0.35 else f"{fps:.1f} fps")
                elif cnt > 0:
                    details.append(f"{cnt} trames")

                if details:
                    stream_parts.append(f"{label} : {' @ '.join(details)}")
                else:
                    stream_parts.append(label)

        parts = [fname, f"{info['size_mb']:.1f} Mo"]
        if duration > 0:
            parts.append(f"Durée : {duration:.1f} s")
        if stream_parts:
            parts.extend(stream_parts)
        else:
            parts.append("Flux Orbbec")
        parts.append(f"Compression : {comp_label}")

        info["summary"] = "  |  ".join(parts)
    except Exception as exc:
        info["summary"] = f"{fname}  |  {info['size_mb']:.1f} Mo  (lecture partielle : {exc})"

    return info
