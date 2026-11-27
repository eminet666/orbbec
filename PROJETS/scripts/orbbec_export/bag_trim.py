# -*- coding: utf-8 -*-
"""
bag_trim.py
-----------
Découpe / filtre / rééchantillonne / redimensionne / compresse un .bag Orbbec.

Différences avec l'ancien trim_bag() (même signature, mêmes en-têtes écrits) :
  * seuls les chunks de la plage choisie sont lus (index CHUNK_INFO) et les messages sont écrits au fil de
    l'eau, dans l'ordre du temps : la mémoire ne dépend plus de la taille du .bag ;
  * le temps start/end est mesuré depuis la 1re trame DEPTH, comme orbbec_core.BagReader et le lecteur ;
  * flux identifiés correctement (1 = IR, 2 = COLOR, 3 = DEPTH) ;
  * profils de flux réellement mis à jour (résolution, FPS, intrinsèques) quand scale / fps changent ;
  * les messages Color/IR à moins d'une demi-période d'une borne sont conservés (la couleur est décalée de la
    profondeur) : la 1re et la dernière trame de l'extrait gardent leurs 3 flux ;
  * annulation et progression possibles ; le fichier partiel est supprimé en cas d'erreur.
"""

import heapq
from collections import defaultdict
from pathlib import Path

from .bag_io import iter_chunk_messages
from .bag_profile import scale_profile_payload
from .bag_resize import resize_image_payload
from .bag_scan import classify_stream, is_video_topic, scan_bag
from .bag_writer import BagWriter

EDGE_NS = 1_000_000          # tolérance de 1 ms aux bornes (arrondis flottants)
INF = 1 << 62


class ExportCancelled(Exception):
    pass


def reference_t0_ns(in_path, scan) -> int:
    """Origine du temps = 1re trame depth (base de orbbec_core.BagReader)."""
    try:
        from orbbec_core import BagReader
        return int(BagReader(in_path).t0_ns)
    except Exception as exc:  # noqa: BLE001
        print(f"[Info] BagReader indisponible ({exc}) -> origine = début du 1er chunk.")
        starts = [c.start_ns for c in scan.chunks if c.start_ns is not None]
        return min(starts) if starts else 0


def trim_bag(
    in_path,
    out_path,
    start_sec: float = 0.0,
    end_sec: float | None = None,
    keep_streams=None,
    compression: str = "lz4",
    target_fps: float | None = None,
    scale: float = 1.0,
    progress=None,            # progress(fraction 0..1, texte)
    cancel=None,              # cancel() -> True pour annuler
    t0_ns: int | None = None,
    slack_ms: float = 17.0,
) -> dict:
    in_p, out_p = Path(in_path), Path(out_path)
    if not in_p.is_file():
        raise FileNotFoundError(f"Fichier introuvable : {in_p}")
    if scale <= 0.05 or scale > 1.0:
        raise ValueError("Le paramètre scale doit être compris entre 0.1 et 1.0")
    if in_p.resolve() == out_p.resolve():
        raise ValueError("Le fichier de sortie doit être différent du fichier source.")

    scan = scan_bag(in_p)
    t0 = t0_ns if t0_ns is not None else reference_t0_ns(in_p, scan)
    max_end = scan.t_end_ns()
    if max_end is None:
        raise ValueError("Le fichier .bag source ne contient aucun message valide (pas d'index).")
    bag_dur_sec = max(0.0, (max_end - t0) / 1e9)
    t_start = t0 + int(round(max(0.0, start_sec) * 1e9))
    t_end = t0 + int(round(end_sec * 1e9)) if (end_sec is not None and end_sec > 0) else max_end
    if t_end <= t_start:
        raise ValueError(f"Intervalle invalide : début ({start_sec}s) >= fin ({end_sec}s).")

    keep_set = {s.strip().lower() for s in keep_streams} if keep_streams else None
    do_resize = scale < 0.999
    min_dt_ns = int((1e9 / target_fps) * 0.90) if (target_fps is not None and target_fps > 0) else 0
    slack_ns = int(slack_ms * 1e6)
    reach = EDGE_NS + slack_ns

    # connexions conservées : cid -> (en-tête, données, topic, type, flux, est_video)
    kept: dict[int, tuple] = {}
    for cid, (hdr, dat, topic, mtype) in scan.connections.items():
        kind = classify_stream(topic, mtype)
        if keep_set and kind is not None and kind not in keep_set:
            continue
        kept[cid] = (hdr, dat, topic, mtype, kind, is_video_topic(topic, mtype))
    meta_cids = {c for c, v in kept.items() if not v[5]}
    video_cids = {c for c, v in kept.items() if v[5]}
    if not video_cids:
        raise ValueError("Aucun flux vidéo sélectionné.")

    def check():
        if cancel is not None and cancel():
            raise ExportCancelled("Export annulé.")

    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.unlink(missing_ok=True)
    writer = BagWriter(out_p, compression)
    counts: dict[str, int] = defaultdict(int)
    skipped = 0
    last_kept: dict[str, int] = {}
    heap: list = []
    seq = 0

    def emit(ts: int, cid: int, payload: bytes) -> None:
        nonlocal skipped
        _, _, topic, _, kind, is_video = kept[cid]
        if is_video:
            if min_dt_ns > 0 and kind is not None:
                prev = last_kept.get(kind)
                if prev is not None and (ts - prev) < min_dt_ns:
                    skipped += 1
                    return
                last_kept[kind] = ts
            if do_resize:
                payload = resize_image_payload(payload, scale, kind or "color")
            counts[kind or "?"] += 1
        elif "streamprofile" in topic.lower():
            payload = scale_profile_payload(payload, scale, target_fps)
        writer.add(ts, cid, payload)

    def pop_until(bound: int) -> None:
        while heap and heap[0][0] < bound:
            ts, _, cid, payload = heapq.heappop(heap)
            emit(ts, cid, payload)

    try:
        # --- Phase A : messages de configuration (deviceInfo, streamProfile...), peu nombreux -------------
        early: list = []
        if meta_cids:
            for ch in scan.chunks:
                if ch.conns is not None and not (set(ch.conns) & meta_cids):
                    continue
                if ch.start_ns is not None and ch.start_ns > t_end:
                    continue
                check()
                for tns, cid, payload in iter_chunk_messages(scan.read_chunk(ch)):
                    if cid not in meta_cids:
                        continue
                    if tns > t_end:
                        skipped += 1
                    elif tns <= t_start:
                        early.append((tns, cid, payload))
                    else:
                        heapq.heappush(heap, (tns, seq, cid, payload))
                        seq += 1
            early.sort(key=lambda m: m[0])
            for tns, cid, payload in early:         # écrits en tête ; horodatés au début de l'extrait si on coupe
                emit(tns if start_sec <= 0 else t_start, cid, payload)

        # --- Phase B : trames des chunks qui recouvrent la plage, fusion ordonnée par le temps --------------
        sel = [ch for ch in scan.chunks
               if (ch.conns is None or set(ch.conns) & video_cids)
               and (ch.start_ns is None or (ch.end_ns >= t_start - reach and ch.start_ns <= t_end + reach))]
        indexed = all(ch.start_ns is not None for ch in sel)
        suffix_min = [INF] * (len(sel) + 1)         # plus petit temps de début parmi les chunks restants
        if indexed:
            for k in range(len(sel) - 1, -1, -1):
                suffix_min[k] = min(suffix_min[k + 1], sel[k].start_ns)
        for k, ch in enumerate(sel):
            check()
            for tns, cid, payload in iter_chunk_messages(scan.read_chunk(ch)):
                v = kept.get(cid)
                if v is None:
                    skipped += 1
                    continue
                if not v[5]:
                    continue                          # configuration : déjà traitée en phase A
                lag = 0 if v[4] == "depth" else slack_ns
                if not (t_start - EDGE_NS - lag <= tns <= t_end + EDGE_NS + lag):
                    skipped += 1
                    continue
                heapq.heappush(heap, (tns, seq, cid, payload))
                seq += 1
            if indexed:                                # tout ce qui précède les chunks restants est définitif
                pop_until(max(suffix_min[k + 1], t_start - reach))
            if progress:
                progress((k + 1) / max(1, len(sel)), f"Chunk {k + 1}/{len(sel)}")
        pop_until(INF)

        if not counts:
            raise ValueError("Aucun message conservé dans l'intervalle sélectionné.")
        writer.close({cid: (v[0], v[1]) for cid, v in kept.items()})
    except BaseException:
        writer.abort()
        raise

    in_mb = in_p.stat().st_size / (1024 * 1024)
    out_mb = out_p.stat().st_size / (1024 * 1024)
    print(f"Source      : {in_p.name} (durée : {bag_dur_sec:.2f} s)")
    print(f"Extraction  : {max(0.0, start_sec):.2f} s -> {(t_end - t0) / 1e9:.2f} s")
    print(f"Terminé     : {out_p} ({in_mb:.1f} Mo -> {out_mb:.1f} Mo, {writer.actual_comp.upper()}, "
          f"{len(writer.chunk_infos)} chunks)")
    return {
        "out_path": str(out_p),
        "in_mb": in_mb,
        "out_mb": out_mb,
        "compression": writer.actual_comp,
        "chunks": len(writer.chunk_infos),
        "kept_msgs": writer.n_msgs,
        "skipped_msgs": skipped,
        "frames": dict(counts),
        "start_sec": max(0.0, start_sec),
        "end_sec": (t_end - t0) / 1e9,
        "t0_ns": t0,
    }
