#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
diag_bag.py
-----------
Sonde le comportement réel de PlaybackDevice (durée, position, seek, pause, timestamps)
sur un petit .bag de test. Aucun fichier n'est modifié.

Usage (venv actif, dossier du script) :
    python diag_bag.py chemin\\vers\\test.bag
"""
# --- ajouté par reorganiser.py : la racine scripts\ (orbbec_core, sdk_loader...) doit être sur sys.path ---
import os as _os, sys as _sys
ROOT_DIR = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
if ROOT_DIR not in _sys.path:
    _sys.path.insert(0, ROOT_DIR)
# ---------------------------------------------------------------------------------------------

import sys
import time
import faulthandler
from pathlib import Path

faulthandler.enable()  # affiche la pile Python si le SDK natif plante
sys.stdout.reconfigure(line_buffering=True)

from sdk_loader import setup_sdk_paths

print("Résolution du SDK (comme l'ancien script) :")
setup_sdk_paths(_os.path.join(ROOT_DIR, "diag_bag.py"), verbose=True)

import pyorbbecsdk
from pyorbbecsdk import Pipeline, PlaybackDevice

TS_METHODS = ("get_timestamp", "get_timestamp_us", "get_system_timestamp", "get_global_timestamp_us")


def ts_info(frame) -> dict:
    out = {}
    for name in TS_METHODS:
        if hasattr(frame, name):
            try:
                out[name] = getattr(frame, name)()
            except Exception as exc:  # noqa: BLE001
                out[name] = f"err:{exc}"
    return out


def state(dev) -> str:
    parts = []
    for name in ("get_position", "get_duration", "get_playback_status"):
        try:
            parts.append(f"{name[4:]}={getattr(dev, name)()}")
        except Exception as exc:  # noqa: BLE001
            parts.append(f"{name[4:]}=err:{exc}")
    return " ".join(parts)


def grab(dev, pipe, label: str, n: int = 1, timeout: int = 600):
    for i in range(n):
        t0 = time.perf_counter()
        frames = pipe.wait_for_frames(timeout)
        ms = (time.perf_counter() - t0) * 1000.0
        if frames is None:
            print(f"  [{label} #{i}] AUCUNE trame après {ms:.0f} ms | {state(dev)}")
            return
        kinds = [k for k, g in (("depth", frames.get_depth_frame()), ("color", frames.get_color_frame()),
                                ("ir", frames.get_ir_frame())) if g is not None]
        ref = frames.get_depth_frame() or frames.get_color_frame() or frames.get_ir_frame()
        print(f"  [{label} #{i}] {ms:4.0f} ms | flux={kinds} | {ts_info(ref)} | {state(dev)}")


def step(title: str, fn):
    print(f"\n=== {title}")
    try:
        fn()
    except Exception as exc:  # noqa: BLE001
        print(f"  ERREUR : {type(exc).__name__}: {exc}")


def main():
    if len(sys.argv) < 2:
        sys.exit("Usage : python diag_bag.py fichier.bag")
    bag = Path(sys.argv[1]).resolve()

    step("Index rosbag (orbbec_trim_bag.inspect_bag_streams)", lambda: print(
        {k: v for k, v in __import__("orbbec_trim_bag").inspect_bag_streams(bag).items()
         if k in ("duration", "size_mb", "streams")}))

    print(f"\nSDK chargé depuis : {pyorbbecsdk.__file__}")
    print("-> PlaybackDevice(...)")
    dev = PlaybackDevice(str(bag))
    print("-> Pipeline(dev)")
    pipe = Pipeline(dev)
    print("-> pipe.start()")
    pipe.start()
    print("-> get_duration()")
    dur = dev.get_duration()
    print(f"\nÉtat initial : {state(dev)}")

    step("1. Lecture normale (5 trames)", lambda: grab(dev, pipe, "play", 5))
    step("2. pause() puis attente 1 s, 2 lectures", lambda: (dev.pause(), time.sleep(1.0), grab(dev, pipe, "pause", 2)))
    step(f"3. seek({dur // 2}) EN PAUSE, 3 lectures",
         lambda: (dev.seek(dur // 2), grab(dev, pipe, "seek-pause", 3)))
    step("4. resume() 0,5 s puis lecture", lambda: (dev.resume(), time.sleep(0.5), grab(dev, pipe, "resume", 3)))
    step("5. seek(0) en lecture", lambda: (dev.seek(0), grab(dev, pipe, "seek0", 3)))
    step(f"6. seek({max(0, dur - 200)}) près de la fin, 6 lectures",
         lambda: (dev.seek(max(0, dur - 200)), grab(dev, pipe, "fin", 6)))
    step("7. attente 2 s puis seek(0) (retour après fin de fichier)",
         lambda: (time.sleep(2.0), dev.seek(0), dev.resume(), grab(dev, pipe, "retour", 3)))

    pipe.stop()
    print("\nTerminé. Copie-colle toute la sortie.")


if __name__ == "__main__":
    main()
