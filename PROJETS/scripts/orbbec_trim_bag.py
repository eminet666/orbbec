#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
orbbec_trim_bag.py
------------------
Façade d'export : mêmes noms qu'avant (trim_bag, inspect_bag_streams, format_streams_summary) + ligne de commande.
Le travail est fait par le package orbbec_export (modules de moins de 300 lignes).

ATTENTION : --start / --end sont mesurés depuis la 1re trame DEPTH (comme le lecteur et orbbec_core.BagReader),
et non plus depuis le 1er message du fichier.

Usage :
    python orbbec_trim_bag.py ..\\captures\\bag\\test.bag --start 2 --end 5 --streams color depth --fps 15 --scale 0.5
"""

import argparse
from pathlib import Path

from orbbec_export.bag_scan import classify_stream, scan_bag
from orbbec_export.bag_trim import ExportCancelled, trim_bag  # noqa: F401  (ré-exportés)


def inspect_bag_streams(bag_path) -> dict:
    """Résumé rapide d'un .bag (via orbbec_core.BagReader : index, sans décompresser tout le fichier)."""
    p = Path(bag_path)
    empty = {"path": str(p), "size_mb": 0.0, "duration": 0.0, "duration_sec": 0.0,
             "compression": "none", "streams": {}, "connections": {}}
    if not p.is_file():
        return empty
    from orbbec_core import BagReader
    info = BagReader(p).info
    connections = {cid: {"topic": t, "type": m} for cid, (_, _, t, m) in scan_bag(p).connections.items()}
    topic_of = {}
    for c in connections.values():
        kind = classify_stream(c["topic"], c["type"])
        if kind and "frametype" in c["topic"].lower():
            topic_of[kind] = c
    streams = {}
    for kind, st in info.streams.items():
        c = topic_of.get(kind, {})
        streams[kind] = {"topic": c.get("topic", ""), "type": c.get("type", ""), "count": st.count,
                         "frames": st.count, "fps": st.fps, "width": st.width, "height": st.height}
    return {**empty, "size_mb": info.size_mb, "duration": info.duration, "duration_sec": info.duration,
            "compression": info.compression, "streams": streams, "connections": connections}


def format_streams_summary(info: dict, scale: float = 1.0, target_fps: float | None = None) -> str:
    """Chaîne lisible : définition et FPS de chaque flux (après échelle / FPS cible éventuels)."""
    streams = info.get("streams", {})
    if not streams:
        return "Aucun flux vidéo détecté"
    parts = []
    for key, label in (("color", "Color"), ("depth", "Depth"), ("ir", "IR")):
        if key in streams:
            st = streams[key]
            w, h, fps = st.get("width", 0), st.get("height", 0), st.get("fps", 0.0)
            if scale < 0.999 and w > 0 and h > 0:
                w = max(16, int(round(w * scale)) & ~1)
                h = max(16, int(round(h * scale)) & ~1)
            eff_fps = min(fps, target_fps) if (target_fps and fps > 0) else (target_fps or fps)
            res_txt = f"{w}x{h}" if (w > 0 and h > 0) else "?x?"
            fps_txt = f" @ {eff_fps:.1f} fps" if eff_fps > 0 else ""
            parts.append(f"{label} {res_txt}{fps_txt}")
    return "  |  ".join(parts)


def main() -> None:
    parser = argparse.ArgumentParser(description="Découpe, filtrage et compression d'un fichier .bag Orbbec")
    parser.add_argument("input_bag", type=str, help="Chemin du fichier .bag source")
    parser.add_argument("-o", "--output", type=str, default=None, help="Chemin du fichier .bag de sortie")
    parser.add_argument("--start", type=float, default=0.0, help="Début en secondes depuis la 1re trame depth")
    parser.add_argument("--end", type=float, default=None, help="Fin en secondes (défaut : fin du fichier)")
    parser.add_argument("--streams", nargs="+", default=None,
                        help="Flux à conserver (ex: --streams color,depth ou --streams color depth)")
    parser.add_argument("--fps", type=float, default=None, help="Cadence cible en FPS (ex: 30 ou 15)")
    parser.add_argument("--scale", type=float, default=1.0, help="Facteur d'échelle spatiale (ex: 0.5)")
    parser.add_argument("--compression", type=str, default="lz4", choices=["lz4", "bz2", "none"],
                        help="Compression des chunks ROSBAG (défaut: lz4)")
    args = parser.parse_args()

    in_p = Path(args.input_bag).resolve()
    if args.output:
        out_p = Path(args.output).resolve()
    else:
        end_tag = f"{args.end:.1f}s" if args.end is not None else "fin"
        fps_tag = f"_{int(args.fps)}fps" if args.fps else ""
        scale_tag = f"_x{args.scale:g}" if args.scale < 0.999 else ""
        out_p = in_p.with_name(f"{in_p.stem}_trim_{args.start:.1f}s_{end_tag}{fps_tag}{scale_tag}.bag")

    streams = None
    if args.streams:
        streams = [s.strip() for token in args.streams for s in token.split(",") if s.strip()]

    last = [-1]

    def show(frac, text):
        pct = int(frac * 100)
        if pct != last[0] and pct % 10 == 0:
            last[0] = pct
            print(f"  {pct:3d} %  {text}")

    res = trim_bag(in_p, out_p, start_sec=args.start, end_sec=args.end, keep_streams=streams,
                   compression=args.compression, target_fps=args.fps, scale=args.scale, progress=show)
    print(f"Export terminé : {res['out_path']} ({res['out_mb']:.1f} Mo, {res['compression']}, "
          f"{res['chunks']} chunks, trames par flux : {res['frames']})")


if __name__ == "__main__":
    main()
