# -*- coding: utf-8 -*-
"""
bag_writer.py
-------------
Écriture d'un .bag ROSBAG V2.0 compatible OrbbecSDK : chunks <= 768 Ko, INDEX_DATA sans chunk_pos,
CONNECTION écrites verbatim, CHUNK_INFO, BAG_HEADER de 4096 octets mis à jour à la fin.
La logique est celle de l'ancien trim_bag(), simplement rangée dans une classe : on ajoute les messages
un par un (dans l'ordre du temps) au lieu de les avoir tous en mémoire.
"""

import io
import struct
from collections import defaultdict
from pathlib import Path

from .bag_io import (BAG_HEADER_PADDED_SIZE, MAX_CHUNK_UNCOMPRESSED, OP_BAG_HEADER, OP_CHUNK, OP_CHUNK_INFO,
                     OP_INDEX_DATA, OP_MSG_DATA, compress_chunk, ns_to_rostime, pack_header_fields,
                     write_record)


class BagWriter:
    def __init__(self, path, compression: str = "lz4"):
        self.path = Path(path)
        self.compression = compression
        self.actual_comp = compression.lower()
        self.n_msgs = 0
        self.chunk_infos: list[dict] = []
        self._f = open(self.path, "wb")
        self._f.write(b"#ROSBAG V2.0\n")
        self._bag_header_offset = self._f.tell()

        # Espace réservé de 4096 octets pour BAG_HEADER (op = 0x03)
        placeholder_hdr = pack_header_fields(
            {
                "op": bytes([OP_BAG_HEADER]),
                "index_pos": struct.pack("<Q", 0),
                "conn_count": struct.pack("<I", 0),
                "chunk_count": struct.pack("<I", 0),
            }
        )
        write_record(self._f, placeholder_hdr, b" " * BAG_HEADER_PADDED_SIZE)
        self._reset_chunk()

    def _reset_chunk(self):
        self._buf = io.BytesIO()
        self._index: dict[int, list] = defaultdict(list)   # cid -> [(tns, offset_in_chunk)]
        self._start_ns: int | None = None
        self._end_ns: int | None = None

    def add(self, tns: int, cid: int, payload: bytes) -> None:
        msg_hdr = pack_header_fields(
            {
                "op": bytes([OP_MSG_DATA]),
                "conn": struct.pack("<I", cid),
                "time": ns_to_rostime(tns),
            }
        )
        rec_size = 4 + len(msg_hdr) + 4 + len(payload)
        if self._buf.tell() > 0 and (self._buf.tell() + rec_size) > MAX_CHUNK_UNCOMPRESSED:
            self._flush()
        offset_in_chunk = self._buf.tell()
        self._buf.write(struct.pack("<I", len(msg_hdr)))
        self._buf.write(msg_hdr)
        self._buf.write(struct.pack("<I", len(payload)))
        self._buf.write(payload)
        self._index[cid].append((tns, offset_in_chunk))
        if self._start_ns is None or tns < self._start_ns:
            self._start_ns = tns
        if self._end_ns is None or tns > self._end_ns:
            self._end_ns = tns
        self.n_msgs += 1

    def _flush(self) -> None:
        raw_chunk = self._buf.getvalue()
        if not raw_chunk or self._start_ns is None or self._end_ns is None:
            return
        out_f = self._f
        comp_bytes, used_comp = compress_chunk(raw_chunk, self.compression)
        self.actual_comp = used_comp
        chunk_pos = out_f.tell()

        # 1) Enregistrement CHUNK (op = 0x05)
        chunk_hdr = pack_header_fields(
            {
                "op": bytes([OP_CHUNK]),
                "compression": used_comp,
                "size": struct.pack("<I", len(raw_chunk)),
            }
        )
        write_record(out_f, chunk_hdr, comp_bytes)

        # 2) Enregistrements INDEX_DATA (op = 0x04), sans chunk_pos
        conn_msg_counts: list[tuple[int, int]] = []
        for cid in sorted(self._index.keys()):
            entries = self._index[cid]
            idx_hdr = pack_header_fields(
                {
                    "op": bytes([OP_INDEX_DATA]),
                    "ver": struct.pack("<I", 1),
                    "conn": struct.pack("<I", cid),
                    "count": struct.pack("<I", len(entries)),
                }
            )
            idx_data = bytearray()
            for msg_tns, msg_off in entries:
                idx_data += ns_to_rostime(msg_tns)
                idx_data += struct.pack("<I", msg_off)
            write_record(out_f, idx_hdr, bytes(idx_data))
            conn_msg_counts.append((cid, len(entries)))

        self.chunk_infos.append(
            {
                "chunk_pos": chunk_pos,
                "start_ns": self._start_ns,
                "end_ns": self._end_ns,
                "counts": conn_msg_counts,
            }
        )
        self._reset_chunk()

    def close(self, connections: dict) -> None:
        """connections : cid -> (en-tête brut, données brutes), écrites à l'identique. Finalise le fichier."""
        self._flush()
        out_f = self._f
        # Section d'index globale : index_pos pointe sur le premier enregistrement après les chunks
        index_pos = out_f.tell()

        # 3) Enregistrements CONNECTION (op = 0x07) écrits à l'identique
        for cid in sorted(connections.keys()):
            ch, cd = connections[cid]
            write_record(out_f, ch, cd)

        # 4) Enregistrements CHUNK_INFO (op = 0x06)
        for ci in self.chunk_infos:
            counts = ci["counts"]
            ci_hdr = pack_header_fields(
                {
                    "op": bytes([OP_CHUNK_INFO]),
                    "ver": struct.pack("<I", 1),
                    "chunk_pos": struct.pack("<Q", ci["chunk_pos"]),
                    "start_time": ns_to_rostime(ci["start_ns"]),
                    "end_time": ns_to_rostime(ci["end_ns"]),
                    "count": struct.pack("<I", len(counts)),
                }
            )
            ci_data = bytearray()
            for cid, cnt in counts:
                ci_data += struct.pack("<II", cid, cnt)
            write_record(out_f, ci_hdr, bytes(ci_data))

        # Mise à jour finale du BAG_HEADER (op = 0x03)
        final_hdr = pack_header_fields(
            {
                "op": bytes([OP_BAG_HEADER]),
                "index_pos": struct.pack("<Q", index_pos),
                "conn_count": struct.pack("<I", len(connections)),
                "chunk_count": struct.pack("<I", len(self.chunk_infos)),
            }
        )
        out_f.seek(self._bag_header_offset)
        write_record(out_f, final_hdr, b" " * BAG_HEADER_PADDED_SIZE)
        out_f.close()

    def abort(self) -> None:
        """Ferme et supprime le fichier partiel (erreur ou annulation)."""
        try:
            self._f.close()
        finally:
            self.path.unlink(missing_ok=True)
