# -*- coding: utf-8 -*-
"""
bag_reader.py - Lecteur autonome de fichiers .bag Orbbec (ROS bag v2.0), SANS pyorbbecsdk.

Pourquoi :
  * lecture déterministe et plus rapide que le temps réel (aucune trame perdue) ;
  * vrais timestamps de capture ;
  * appariement couleur/profondeur par timestamp (la couleur de la Femto Bolt est décalée
    d'une trame par rapport à la profondeur) ;
  * intrinsèques, distorsion et extrinsèques lus directement dans le fichier.

Types de flux Orbbec (OBStreamType) :  1 = IR,  2 = COLOR,  3 = DEPTH.
(Attention : ce n'est PAS l'ordre « color, depth, ir » que supposaient les anciens scripts.)
"""
from __future__ import annotations

import bz2
import re
import struct
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterator

import cv2
import numpy as np

try:  # lz4 est requis pour les .bag compressés (le cas par défaut d'Orbbec Viewer)
    import lz4.frame as _lz4
except ImportError:  # pragma: no cover
    _lz4 = None

OP_MSG_DATA, OP_BAG_HEADER, OP_INDEX_DATA = 0x02, 0x03, 0x04
OP_CHUNK, OP_CHUNK_INFO, OP_CONNECTION = 0x05, 0x06, 0x07

KIND_BY_TYPE = {1: "ir", 2: "color", 3: "depth"}
INVALID_DEPTH_ABOVE = 60000          # 65535 = valeur « invalide » du capteur
_RE_FRAME = re.compile(r"frameType_(\d+)")
_RE_PROFILE = re.compile(r"streamProfileType_(\d+)")


# ----------------------------------------------------------------------------
# Structures de données
# ----------------------------------------------------------------------------
@dataclass
class StreamInfo:
    kind: str                    # "color" | "depth" | "ir"
    stream_type: int
    width: int
    height: int
    fps: float
    count: int                   # nombre de trames dans le fichier
    encoding: str = ""           # ex. mjpg, mono16
    fx: float = 0.0
    fy: float = 0.0
    cx: float = 0.0
    cy: float = 0.0
    dist: np.ndarray = field(default_factory=lambda: np.zeros(8, np.float32))  # k1..k6,p1,p2
    rotation: np.ndarray = field(default_factory=lambda: np.zeros((3, 3), np.float32))
    translation_mm: np.ndarray = field(default_factory=lambda: np.zeros(3, np.float32))


@dataclass
class BagInfo:
    path: str
    size_mb: float
    compression: str
    duration: float
    streams: dict[str, StreamInfo]
    device_name: str = ""
    serial: str = ""
    firmware: str = ""
    indexed: bool = True
    has_calibration: bool = True
    topics: dict[str, int] = field(default_factory=dict)

    def summary(self) -> str:
        parts = [Path(self.path).name, f"{self.size_mb:.1f} Mo", f"{self.duration:.2f} s"]
        for k, label in (("color", "Color"), ("depth", "Depth"), ("ir", "IR")):
            s = self.streams.get(k)
            if s:
                parts.append(f"{label} {s.width}x{s.height}@{s.fps:.0f} ({s.count} tr.)")
        parts.append(f"LZ4" if self.compression == "lz4" else self.compression)
        return "  |  ".join(parts)


@dataclass
class Frame:
    index: int                           # numéro de la trame dans la plage demandée (0 = première)
    t: float                             # secondes depuis la 1re trame de référence
    depth_mm: np.ndarray | None = None   # uint16 (H, W), 0 = invalide
    color_bgr: np.ndarray | None = None  # uint8 (H, W, 3)
    ir: np.ndarray | None = None         # uint16 (H, W)
    t_color: float | None = None
    color_dt_ms: float | None = None     # écart de timestamp couleur - profondeur (ms)


@dataclass
class _Msg:
    t_ns: int
    payload: bytes


# ----------------------------------------------------------------------------
# Outils bas niveau
# ----------------------------------------------------------------------------
def _fields(buf: bytes) -> dict[bytes, bytes]:
    out: dict[bytes, bytes] = {}
    pos, n = 0, len(buf)
    while pos + 4 <= n:
        ln = struct.unpack_from("<I", buf, pos)[0]
        pos += 4
        if pos + ln > n:
            break
        item = buf[pos:pos + ln]
        pos += ln
        eq = item.find(b"=")
        if eq > 0:
            out[item[:eq]] = item[eq + 1:]
    return out


def _decompress(comp: str, data: bytes) -> bytes:
    if comp == "lz4":
        if _lz4 is None:
            raise RuntimeError("Le module 'lz4' est requis pour lire ce .bag :  pip install lz4")
        return _lz4.decompress(data)
    if comp == "bz2":
        return bz2.decompress(data)
    return data


def _iter_records(raw: bytes) -> Iterator[tuple[dict[bytes, bytes], bytes]]:
    pos, n = 0, len(raw)
    while pos + 8 <= n:
        hl = struct.unpack_from("<I", raw, pos)[0]
        pos += 4
        hdr = _fields(raw[pos:pos + hl])
        pos += hl
        dl = struct.unpack_from("<I", raw, pos)[0]
        pos += 4
        yield hdr, raw[pos:pos + dl]
        pos += dl


def _rd_str(buf: bytes, pos: int) -> tuple[str, int]:
    ln = struct.unpack_from("<I", buf, pos)[0]
    pos += 4
    return buf[pos:pos + ln].decode("utf-8", "replace"), pos + ln


def _parse_image(payload: bytes) -> tuple[int, int, str, bytes]:
    """sensor_msgs/Image -> (height, width, encoding, data)."""
    pos = 12                               # seq + stamp
    _, pos = _rd_str(payload, pos)         # frame_id
    h, w = struct.unpack_from("<II", payload, pos)
    pos += 8
    enc, pos = _rd_str(payload, pos)
    pos += 1 + 4                           # is_bigendian + step
    dl = struct.unpack_from("<I", payload, pos)[0]
    pos += 4
    return h, w, enc.lower(), payload[pos:pos + dl]


def _parse_profile(payload: bytes) -> dict:
    pos = 12
    _, pos = _rd_str(payload, pos)
    stype, fmt = payload[pos], payload[pos + 1]
    pos += 2
    rot = np.frombuffer(payload, "<f4", 9, pos).reshape(3, 3).copy()
    pos += 36
    trans = np.frombuffer(payload, "<f4", 3, pos).copy()
    pos += 12
    w, h, fps = struct.unpack_from("<HHH", payload, pos)
    pos += 6
    k = np.frombuffer(payload, "<f4", 4, pos)
    pos += 16
    dist = np.frombuffer(payload, "<f4", 8, pos).copy()
    return dict(stream_type=stype, fmt=fmt, width=w, height=h, fps=float(fps),
                fx=float(k[0]), fy=float(k[1]), cx=float(k[2]), cy=float(k[3]),
                dist=dist, rotation=rot, translation_mm=trans)


def _parse_device_info(payload: bytes) -> dict:
    pos = 12
    _, pos = _rd_str(payload, pos)
    name, pos = _rd_str(payload, pos)
    _, pos = _rd_str(payload, pos)       # fullName
    _, pos = _rd_str(payload, pos)       # asicName
    pos += 4                             # vid, pid
    _, pos = _rd_str(payload, pos)       # uid
    sn, pos = _rd_str(payload, pos)
    fw, pos = _rd_str(payload, pos)
    return dict(name=name, serial=sn, firmware=fw)


# ----------------------------------------------------------------------------
# Lecteur
# ----------------------------------------------------------------------------
class BagReader:
    """Lecture d'un .bag Orbbec : métadonnées + itération de trames synchronisées."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        if not self.path.is_file():
            raise FileNotFoundError(f"Fichier .bag introuvable : {self.path}")
        self._conn: dict[int, str] = {}                      # id connexion -> topic
        self._chunks: list[dict] = []                        # {offset, dlen, comp}
        self._chunk_infos: dict[int, tuple[int, int]] = {}   # offset chunk -> (t0_ns, t1_ns)
        self._conn_counts: dict[int, int] = {}
        self._chunk_conns: dict[int, dict[int, int]] = {}    # offset chunk -> {conn: nb msgs}
        self._dims: dict[str, tuple[int, int]] = {}
        self._profiles: dict[int, dict] = {}
        self._device: dict = {}
        self._enc: dict[str, str] = {}
        self._indexed = True
        self.t0_ns = 0
        self._scan()
        self.info = self._build_info()

    # -- balayage de la structure ------------------------------------------------
    def _scan(self) -> None:
        with open(self.path, "rb") as f:
            if not f.readline().startswith(b"#ROSBAG V2.0"):
                raise ValueError("Ce fichier n'est pas un ROSBAG V2.0")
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
                hdr = _fields(hdr_bytes)
                op = hdr.get(b"op", b"\x00")[0]
                data_off = f.tell()
                if op == OP_CHUNK:
                    self._chunks.append(dict(offset=data_off - 8 - hl, dlen=dl, data_off=data_off,
                                             comp=hdr.get(b"compression", b"none").decode()))
                    f.seek(dl, 1)
                elif op == OP_CONNECTION:
                    cid = struct.unpack("<I", hdr[b"conn"])[0]
                    self._conn[cid] = hdr.get(b"topic", b"").decode()
                    f.seek(dl, 1)
                elif op == OP_CHUNK_INFO:
                    s, ns = struct.unpack("<II", hdr[b"start_time"])
                    e, ne = struct.unpack("<II", hdr[b"end_time"])
                    pos = struct.unpack("<Q", hdr[b"chunk_pos"])[0] if b"chunk_pos" in hdr else -1
                    self._chunk_infos[pos] = (s * 10**9 + ns, e * 10**9 + ne)
                    body = f.read(dl)
                    per = self._chunk_conns.setdefault(pos, {})
                    for i in range(0, len(body) - 7, 8):
                        cid, cnt = struct.unpack_from("<II", body, i)
                        self._conn_counts[cid] = self._conn_counts.get(cid, 0) + cnt
                        per[cid] = per.get(cid, 0) + cnt
                else:
                    f.seek(dl, 1)
        if not self._chunks:
            raise ValueError("Aucun chunk de données dans ce .bag")
        self._indexed = bool(self._chunk_infos) and bool(self._conn_counts)

        # Métadonnées (profils, infos caméra) : leur position dans le fichier varie selon
        # l'outil qui a écrit le .bag -> on les cherche via l'index, sinon chunk par chunk.
        self._find_metadata()
        # Mode dégradé : pas d'index (enregistrement interrompu) -> comptage complet
        if not self._indexed:
            self._count_all()
        self._first_frame_times()

    def _chunk_raw(self, ch: dict) -> bytes:
        with open(self.path, "rb") as f:
            f.seek(ch["data_off"])
            return _decompress(ch["comp"], f.read(ch["dlen"]))

    def _find_metadata(self) -> None:
        meta = {cid for cid, t in self._conn.items() if _RE_PROFILE.search(t) or t.endswith("deviceInfo")}
        n_expected = len({int(m.group(1)) for t in self._conn.values() for m in [_RE_FRAME.search(t)] if m})
        candidates = self._chunks
        if meta and self._chunk_conns:
            sel = [ch for ch in self._chunks if meta & set(self._chunk_conns.get(ch["offset"], {}))]
            if sel:
                candidates = sel
        for ch in candidates:
            self._read_chunk_meta(ch)
            if len(self._profiles) >= max(1, n_expected) and self._device:
                break

    def _read_chunk_meta(self, ch: dict) -> None:
        for hdr, data in _iter_records(self._chunk_raw(ch)):
            op = hdr.get(b"op", b"\x00")[0]
            if op == OP_CONNECTION:
                cid = struct.unpack("<I", hdr[b"conn"])[0]
                self._conn.setdefault(cid, hdr.get(b"topic", b"").decode())
            elif op == OP_MSG_DATA:
                cid = struct.unpack("<I", hdr[b"conn"])[0]
                topic = self._conn.get(cid, "")
                m = _RE_PROFILE.search(topic)
                if m:
                    self._profiles[int(m.group(1))] = _parse_profile(data)
                elif topic.endswith("deviceInfo"):
                    try:
                        self._device = _parse_device_info(data)
                    except Exception:
                        self._device = {}

    def _count_all(self) -> None:
        counts: dict[int, int] = {}
        tmin = tmax = None
        for ch in self._chunks:
            for hdr, _ in _iter_records(self._chunk_raw(ch)):
                if hdr.get(b"op", b"\x00")[0] == OP_MSG_DATA:
                    cid = struct.unpack("<I", hdr[b"conn"])[0]
                    counts[cid] = counts.get(cid, 0) + 1
                    s, ns = struct.unpack("<II", hdr[b"time"])
                    t = s * 10**9 + ns
                    tmin = t if tmin is None else min(tmin, t)
                    tmax = t if tmax is None else max(tmax, t)
        self._conn_counts = counts
        self._chunk_infos = {-1: (tmin or 0, tmax or 0)}

    def _kind_of_topic(self, cid: int) -> str | None:
        m = _RE_FRAME.search(self._conn.get(cid, ""))
        return KIND_BY_TYPE.get(int(m.group(1))) if m else None

    def _first_frame_times(self) -> None:
        """t0 = timestamp de la 1re trame de référence (depth, sinon color)."""
        first: dict[str, int] = {}
        for ch in self._chunks:
            for hdr, data in _iter_records(self._chunk_raw(ch)):
                if hdr.get(b"op", b"\x00")[0] != OP_MSG_DATA:
                    continue
                cid = struct.unpack("<I", hdr[b"conn"])[0]
                kind = self._kind_of_topic(cid)
                if kind and kind not in first:
                    s, ns = struct.unpack("<II", hdr[b"time"])
                    first[kind] = s * 10**9 + ns
                    try:
                        h_, w_, enc_, _ = _parse_image(data)
                        self._enc[kind] = enc_
                        self._dims[kind] = (w_, h_)
                    except Exception:
                        pass
            if "depth" in first or ("color" in first and "depth" not in self._kind_present()):
                break
        ref = first.get("depth", first.get("color", first.get("ir", 0)))
        self.t0_ns = ref

    def _kind_present(self) -> set[str]:
        return {k for cid in self._conn for k in [self._kind_of_topic(cid)] if k}

    # -- informations --------------------------------------------------------------
    def _build_info(self) -> BagInfo:
        streams: dict[str, StreamInfo] = {}
        for cid, topic in self._conn.items():
            kind = self._kind_of_topic(cid)
            if not kind:
                continue
            stype = int(_RE_FRAME.search(topic).group(1))
            p = self._profiles.get(stype, {})
            dw, dh = self._dims.get(kind, (0, 0))
            cnt = self._conn_counts.get(cid, 0)
            fps = p.get("fps", 0.0)
            if not fps and cnt > 1 and self._chunk_infos:
                span = (max(e for _, e in self._chunk_infos.values()) - self.t0_ns) / 1e9
                fps = round((cnt - 1) / span, 1) if span > 0 else 0.0
            streams[kind] = StreamInfo(
                kind=kind, stream_type=stype,
                width=p.get("width", dw), height=p.get("height", dh), fps=fps,
                count=cnt, encoding=self._enc.get(kind, ""),
                fx=p.get("fx", 0.0), fy=p.get("fy", 0.0), cx=p.get("cx", 0.0), cy=p.get("cy", 0.0),
                dist=p.get("dist", np.zeros(8, np.float32)),
                rotation=p.get("rotation", np.zeros((3, 3), np.float32)),
                translation_mm=p.get("translation_mm", np.zeros(3, np.float32)),
            )
        t_all = list(self._chunk_infos.values())
        dur = 0.0
        if t_all:
            dur = (max(e for _, e in t_all) - self.t0_ns) / 1e9
        comp = self._chunks[0]["comp"] if self._chunks else "none"
        return BagInfo(path=str(self.path), size_mb=self.path.stat().st_size / 1048576.0,
                       compression=comp, duration=max(0.0, dur), streams=streams,
                       device_name=self._device.get("name", ""), serial=self._device.get("serial", ""),
                       firmware=self._device.get("firmware", ""), indexed=self._indexed,
                       has_calibration=bool(streams.get("depth") and streams["depth"].fx > 0),
                       topics={t: self._conn_counts.get(c, 0) for c, t in self._conn.items()})

    # -- lecture des messages -------------------------------------------------------
    def _iter_messages(self, t_min_ns: int, t_max_ns: int | None) -> Iterator[tuple[str, _Msg]]:
        for ch in self._chunks:
            ci = self._chunk_infos.get(ch["offset"])
            if ci and self._indexed:
                if ci[1] < t_min_ns - 200_000_000:
                    continue
                if t_max_ns is not None and ci[0] > t_max_ns + 200_000_000:
                    break
            for hdr, data in _iter_records(self._chunk_raw(ch)):
                if hdr.get(b"op", b"\x00")[0] != OP_MSG_DATA:
                    continue
                cid = struct.unpack("<I", hdr[b"conn"])[0]
                kind = self._kind_of_topic(cid)
                if not kind:
                    continue
                s, ns = struct.unpack("<II", hdr[b"time"])
                yield kind, _Msg(s * 10**9 + ns, data)

    @staticmethod
    def _decode_depth(msg: _Msg) -> np.ndarray:
        h, w, _, raw = _parse_image(msg.payload)
        d = np.frombuffer(raw, "<u2", h * w).reshape(h, w)
        return np.where(d >= INVALID_DEPTH_ABOVE, 0, d).astype(np.uint16)

    @staticmethod
    def _decode_ir(msg: _Msg) -> np.ndarray:
        h, w, _, raw = _parse_image(msg.payload)
        return np.frombuffer(raw, "<u2", h * w).reshape(h, w).copy()

    @staticmethod
    def _decode_color(msg: _Msg) -> np.ndarray | None:
        h, w, enc, raw = _parse_image(msg.payload)
        buf = np.frombuffer(raw, np.uint8)
        if enc in ("mjpg", "mjpeg", "jpeg", "jpg"):
            return cv2.imdecode(buf, cv2.IMREAD_COLOR)
        if enc == "rgb8":
            return cv2.cvtColor(buf.reshape(h, w, 3), cv2.COLOR_RGB2BGR)
        if enc == "bgr8":
            return buf.reshape(h, w, 3).copy()
        if enc == "bgra8":
            return cv2.cvtColor(buf.reshape(h, w, 4), cv2.COLOR_BGRA2BGR)
        if enc == "yuyv":
            return cv2.cvtColor(buf.reshape(h, w, 2), cv2.COLOR_YUV2BGR_YUY2)
        return cv2.imdecode(buf, cv2.IMREAD_COLOR)

    # -- itération principale ----------------------------------------------------
    def iter_frames(self, start: float = 0.0, end: float | None = None, step: int = 1,
                    color: bool = True, depth: bool = True, ir: bool = False,
                    sync_tol_ms: float | None = None) -> Iterator[Frame]:
        """
        Itère sur les trames, couleur appariée à la profondeur par timestamp.

        start/end : bornes en secondes depuis la 1re trame ; step : 1 trame sur N.
        sync_tol_ms : tolérance d'appariement (défaut : une demi-période de trame).
        """
        has = self.info.streams
        ref = "depth" if "depth" in has else ("color" if "color" in has else "ir")
        fps = has[ref].fps or 30.0
        tol_ns = int((sync_tol_ms if sync_tol_ms is not None else 500.0 / fps) * 1e6)
        t_min = self.t0_ns + int(max(0.0, start) * 1e9)
        t_max = self.t0_ns + int(end * 1e9) if end is not None else None

        want = {ref}
        if color and "color" in has:
            want.add("color")
        if ir and "ir" in has:
            want.add("ir")
        q: dict[str, deque[_Msg]] = {k: deque() for k in want}
        n_ref = 0

        def take(side: deque, t: int, final: bool):
            """Renvoie (decided, msg|None)."""
            while len(side) >= 2 and abs(side[1].t_ns - t) <= abs(side[0].t_ns - t):
                side.popleft()
            if not side:
                return (final, None)
            head = side[0]
            if len(side) == 1 and not final and head.t_ns < t + tol_ns:
                return (False, None)           # un meilleur candidat peut encore arriver
            return (True, head if abs(head.t_ns - t) <= tol_ns else None)

        def make(refmsg: _Msg, idx: int, matches: dict[str, _Msg | None]) -> Frame:
            fr = Frame(index=idx, t=(refmsg.t_ns - self.t0_ns) / 1e9)
            if ref == "depth" and depth:
                fr.depth_mm = self._decode_depth(refmsg)
            if ref == "ir":
                fr.ir = self._decode_ir(refmsg)
            if ref == "color":
                fr.color_bgr = self._decode_color(refmsg)
            for k, m in matches.items():
                if m is None:
                    continue
                if k == "color":
                    fr.color_bgr = self._decode_color(m)
                    fr.t_color = (m.t_ns - self.t0_ns) / 1e9
                    fr.color_dt_ms = (m.t_ns - refmsg.t_ns) / 1e6
                elif k == "ir":
                    fr.ir = self._decode_ir(m)
            return fr

        def drain(final: bool) -> Iterator[Frame]:
            nonlocal n_ref
            while q[ref]:
                head = q[ref][0]
                matches, ready = {}, True
                for k in want - {ref}:
                    ok, m = take(q[k], head.t_ns, final)
                    if not ok:
                        ready = False
                        break
                    matches[k] = m
                if not ready:
                    return
                q[ref].popleft()
                in_range = head.t_ns >= t_min and (t_max is None or head.t_ns <= t_max)
                if not in_range:
                    continue
                idx = n_ref            # numéro de trame DANS la plage demandée
                n_ref += 1
                if idx % max(1, step) == 0:
                    yield make(head, idx, matches)

        for kind, msg in self._iter_messages(t_min, t_max):
            if kind not in want:
                continue
            q[kind].append(msg)
            if kind == ref or len(want) > 1:
                yield from drain(final=False)
            if t_max is not None and q[ref] and q[ref][0].t_ns > t_max + 2 * tol_ns:
                break
        yield from drain(final=True)

    def frame_count(self) -> int:
        k = "depth" if "depth" in self.info.streams else next(iter(self.info.streams), None)
        return self.info.streams[k].count if k else 0